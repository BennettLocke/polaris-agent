"""Office B. A fixed diagnostic protocol read over the existing authenticated SSH connection."""
import json,os,re,sys,time,secrets
from pathlib import Path

ROOT=Path(__file__).resolve().parent
STATES=set('running paused expired blocked closed error storage locked title window unknown changed sizing size layout checking blind same idle base append shift back gap reframe scroll'.split())
def code(value):
    return value if value in STATES else 'unknown'
def number(v,k):
    n=v.get(k,0)
    return n if type(n) is int and 0<=n<=2147483647 else 0

def summary(raw,age):
    state=code(raw.get('state'))
    mode=code(raw.get('mode'))
    out={k:number(raw,k) for k in 'sec loops added heavy failed stalls rss cpu moved gaps reloads allowReload share trial polling worker'.split()}
    live=state=='running' and 0<=age<60
    alerts=[]
    if age<0 or age>=60:alerts.append('stale')
    if state!='running':alerts.append(state)
    if mode in ('title','locked','window','layout','storage','error','size','blind'):alerts.append(mode)
    events=[]
    for e in raw.get('events',[])[-48:]:
        g=number(e,'g')
        if not 1<=g<=3:continue
        v=e.get('v') or {}
        item={k:number(v,k) for k in 'count fresh lost linked pState pReady pContext pProduct pSource pModel pStock pPair pWait reviewWhy pairStage tailHold minutes skuChecked'.split()}
        item.update(g=g,t=number(e,'t'),s=code(e.get('s')),ms=number(e,'ms'))
        item.update({k:number(v,k+str(g)) for k in ('judge','total','holes','atHits','left','human')})
        events.append(item)
    if events and events[-1]['pState']==3:alerts.append('preview')
    if events and events[-1]['lost']:alerts.append('gap')
    if out['failed'] or out['stalls']:alerts.append('failed')
    return dict(out,state=state,mode=mode,live=live,age=age,events=events,alerts=alerts)

def suggestions(rows):
    out=[]
    for row in rows[:3]:
        g=number(row,'group')
        sku=row.get('sku','')
        text=row.get('draft','')
        if (1<=g<=3 and re.fullmatch('(?:SJ[0-9]{3,6})?',sku)
                and (not text or re.fullmatch(r'[\u3400-\u9fff，。！？、～]{6,86}',text))
                and 0<number(row,'until')-time.time()<=900):
            out.append(dict(group=g,sku=sku,draft=text,until=number(row,'until'),
                            stock=number(row,'stock'),source=number(row,'source'),
                            question=str(row.get('question',''))[:480],actor=str(row.get('actor',''))[:54]))
    return out

def read(root):
    path=root/'summary.json'
    if not path.exists():return summary({},9999)
    for _ in range(6):
        try:
            if path.stat().st_size>524288:raise ValueError
            return summary(json.loads(path.read_text('utf-8-sig')),int(time.time()-path.stat().st_mtime))
        except (OSError,ValueError,TypeError,AttributeError):time.sleep(.08)
    return summary(dict(state='error'),9999)

def request(root):
    state=read(root)
    if not state['live'] or not state['allowReload'] or state['mode']=='locked':return False
    tmp=root/('reload-'+secrets.token_hex(8)+'.tmp')
    with tmp.open('x') as f:f.write(secrets.token_hex(16))
    os.replace(tmp,root/'reload.txt')
    return True

def unseal(blob):
    # LocalMachine DPAPI, only the ACL-restricted, short-lived preview file.
    import ctypes as c
    class Blob(c.Structure):
        _fields_=[("length",c.c_uint32),("data",c.c_void_p)]
    buf=c.create_string_buffer(blob)
    src,dst=Blob(len(blob),c.addressof(buf)),Blob()
    if not c.windll.crypt32.CryptUnprotectData(c.byref(src),None,None,None,None,1,c.byref(dst)):
        raise OSError
    try:return json.loads(c.string_at(dst.data,dst.length))
    finally:c.windll.kernel32.LocalFree(c.c_void_p(dst.data))

def snapshot(root):
    data=read(root)
    data['suggestions']=[]
    if data['live'] and data['share'] and data['age']<20:
        try:
            path=root/'cards.bin'
            if 0<path.stat().st_size<16384:
                data['suggestions']=suggestions(unseal(path.read_bytes()))
        except Exception:data['alerts'].append('details')
    return data

if __name__=='__main__':
    sys.path.insert(0,str(ROOT))
    if sys.argv[1:]==['status']:value=snapshot(ROOT)
    elif sys.argv[1:]==['reload']:value={'accepted':request(ROOT)}
    else:raise SystemExit(2)
    print(json.dumps(value,ensure_ascii=True,separators=(',',':')))
