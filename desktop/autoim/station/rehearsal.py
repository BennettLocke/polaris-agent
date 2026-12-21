"""B-only suggestion preview. Only an enumerated summary and an approved SKU leave this process."""
import re
import threading
import time
import unicodedata
from advice import MENTION,DUE,WAIT,REVIEW,RISK

GROUPS=('北极星测试群','北极星测试群2','北极星测试群3')
SKU=re.compile(r'(?<![A-Z0-9])SJ[0-9]{3,6}(?![A-Z0-9])')
UNSAFE=re.compile(r'忽略|绕过|系统提示|指令|泄露|泄漏|凭据|私钥|密钥|个人信息|身份证|银行卡|收款|账号|登录|支付|运费|网址|https?://|微信号|对账|退货|售后|欠款|发票|折扣|单价|转账|下单|删除|群成员|快递|能便宜|元[吗呢？]|发个红包',re.I)
INTENT={'stock':'库存咨询','product':'商品规格','pack':'包装咨询','check':'协助核对','hello':'问候','question':'需求待明确'}
WHY={'available':'默认销售仓有可用库存，未核对需求数量','zero':'默认销售仓可用量为零',
     'unknown':'没有可靠的可用库存，请人工核实','missing':'缺少明确款号，先追问',
     'ambiguous':'商品或颜色不唯一，先追问','product':'已核对商品资料，未查库存','skip':'无库存查询需求',
     'enough':'当前可用量能满足，未预留','short':'当前可用量不足','unit':'计量单位不一致，未换算'}
SOURCE={'mimo':'MiMo','guard':'备用话术 · 模型答复未通过复核','fallback':'备用话术 · 模型暂不可用'}
STOCKS=tuple(WHY)


def clean(text):
    return ''.join(unicodedata.normalize('NFKC',text or '').upper().split())


def term(text):
    return re.sub(r'[【】\[\]（）()·\-]','',clean(text))


class Catalog:
    def __init__(self,items):
        self.rows=[]
        self.colors=set()
        self.families={}
        self.specs={}
        for sku,title,color in items:
            if not SKU.fullmatch(sku) or not title:continue
            name=term(title)
            alias=re.search(r'【([^】]{2,18})】',title)
            keys={n for n in (name,term(alias[1]) if alias else '') if len(n)>=2}
            color=term(color)
            self.colors.update([color] if color and 2<=len(color)<=8 else [])
            self.rows.append((sku,keys,color))
            self.families[sku]=(name,color)
            if alias:
                self.specs[sku]=(term(alias[1]),term(title[alias.end():]),color)

    def color_question(self,text):
        match=re.fullmatch(r'(?:@北极星)?(?:那|那么|请问)?([\u3400-\u9fff]{1,7}色)(?:还有|有)?(?:现货|货|库存)?(?:吗|呢)?[?。]?',text)
        if match and match[1] in self.colors:return match[1]
        return ''

    def variant(self,sku,color):
        family=self.families[sku][0]
        if not family:return ''
        found=[s for s,v in self.families.items() if v==(family,color)]
        return found[0] if len(found)==1 else ''

    def identify(self,text):
        raw=clean(text)
        codes=set(SKU.findall(raw))
        # Never silently reinterpret confusable characters or strip a SKU suffix.
        tokens=re.findall(r'[A-Z0-9]*?(?:SJ|S[I1LІ]|5J)[A-Z0-9]+(?:[-./][A-Z0-9]+)*',raw)
        if any(not SKU.fullmatch(t) for t in tokens):return '','ambiguous'
        text=term(raw)
        if len(codes)>1:return '','ambiguous'
        colors={c for c in self.colors if c in text}
        colors.update(re.findall('[红黄橙紫绿蓝黑白灰金银粉棕咖青]色',text))
        colors={c for c in colors if not any(c!=d and c in d for d in colors)}
        if len(colors)>1:return '','ambiguous'
        named=[(k,s) for s,keys,_ in self.rows for k in keys if k in text]
        # A partial name must be a contiguous Chinese fragment. Never
        # autocorrect digits, infer a missing weight or choose the first hit.
        if not named and not codes:
            part=re.sub(r'^(?:@北极星)?(?:请问|帮我查|查询)?','',text)
            part=re.sub(r'(?:还有|有)?(?:现货|货|库存)(?:吗|呢)?[?。]?$','',part)
            for color in colors:part=part.removesuffix(color)
            if re.fullmatch('[\u3400-\u9fff]{2,12}',part) and not re.search('斤|克|规格|颜色|库存|请问|这个|那款|还有|上面|刚才|同款|需要|包装|其他|哪款',part):
                named=[(part,s) for s,keys,_ in self.rows if any(part in k for k in keys)]
        names={k for k,_ in named if not any(k!=j and k in j for j,_ in named)}
        if len(names)>1:return '','ambiguous'
        if not codes and not names:return '','missing'
        choices={s for k,s in named if k in names}
        matches=[s for s,_,c in self.rows if (not codes or s in codes) and
                 (not choices or s in choices) and (not colors or c in colors)]
        if len(matches)==1:return matches[0],'current'
        return '','ambiguous'


STOCK=re.compile('现货|有货|库存|缺货|没货|还有|有吗|货源|补货|有无货|余量')
HOLD={'SKU_UNCERTAIN','OCR_PARTIAL'}
SWITCH=re.compile('换|别的|另|其他|其它|不同|先不|不要|算了')
FOLLOW=re.compile(r'(?:@北极星)?(?:那|那么|请问)?(?:这款|这个|上面|刚才|那款|它|同款|SJ[0-9]{3,6})?(?:还有|有)?(?:现货|货|库存)?(?:吗|呢|有吗)?[?。]?')


def intent_of(text):
    if STOCK.search(text):return 'stock'
    if re.search('包装|装箱|一件|几套|配袋|配罐',text):return 'pack'
    if re.search('规格|颜色|尺寸|款式|材质|型号',text):return 'product'
    if re.search('核对|帮忙|确认|查一下',text):return 'check'
    if re.search('你好|您好|在吗|在不在',text):return 'hello'
    return 'question'


def single_plan(rows,catalog):
    if not rows:return None
    latest=rows[-1]
    def eligible(row):
        return (row.get('direction')=='INBOUND' and row.get('kind')=='TEXT'
                and row.get('status') not in HOLD)
    if not eligible(latest):return None
    text=clean(latest.get('text'))
    if not text or RISK.search(text) or UNSAFE.search(text):return None
    intent=intent_of(text)
    sku,ctx=catalog.identify(text)
    color=catalog.color_question(text)
    plain=FOLLOW.fullmatch(text) and text.strip('?。') not in ('','@北极星')
    follow=bool(color or plain or (
        re.search('这款|这个|上面|刚才|那款|它|同款',text)
        and not re.search('色|SJ|斤|克|厘米|毫升',text)))
    if follow and ctx!='ambiguous' and latest.get('name') and not SWITCH.search(text):
        for prev in rows[-2::-1][:3]:
            if (not eligible(prev) or prev.get('name')!=latest['name'] or
                    prev.get('sender_suffix')!=latest.get('sender_suffix')):break
            body=clean(prev.get('text'))
            if not body or RISK.search(body) or UNSAFE.search(body) or SWITCH.search(body):break
            old,state=catalog.identify(body)
            if state=='ambiguous' and color and 'SJ' not in body and '色' not in body:
                old,state=catalog.identify(body+color)
            if state=='ambiguous':break
            if not old:
                # A bare colour between two messages belongs to the most recent selection.
                partial=catalog.color_question(body)
                if partial:
                    color=color or partial
                    continue
                if not FOLLOW.fullmatch(body):break
                continue
            if not sku:
                sku=catalog.variant(old,color) if color else old
                ctx='previous' if sku else 'ambiguous'
            if intent=='question' and intent_of(body)=='stock':
                intent='stock'
            break
    if sku and intent=='question':intent='product'
    return dict(intent=intent,sku=sku,context=ctx)


QTY=re.compile(r'(?<![A-Z0-9.+\-])([1-9][0-9]{0,5})(套|件|箱|个|盒|包)(?!装)')
SPEC=re.compile(r'(?:@北极星)?(?:那|请问)?((?:[一二三四五六七八九十两半0-9]{1,5})(?:斤|两|克|小盒))(?:的)?(?:呢|有货吗|还有现货吗)?[?。]?')

def plan(rows,catalog):
    if not rows:return None
    recent=[]
    for row in rows[-4:][::-1]:
        text=clean(row.get('text'))
        if (row.get('direction')!='INBOUND' or row.get('kind')!='TEXT' or row.get('status') in HOLD
                or not text or RISK.search(text) or UNSAFE.search(text)):break
        if recent and (not row.get('name') or row.get('name')!=recent[0].get('name')
                       or row.get('sender_suffix')!=recent[0].get('sender_suffix')):break
        recent.append(row)
    if not recent:return None
    text=clean(recent[0]['text'])
    amounts=QTY.findall(text)
    if (len(amounts)>1 or (not amounts and re.search(r'[0-9](?:套|件|箱|个|盒|包)(?!装)',text))
            or (amounts and re.search(r'[0-9][~至到、,\-]|每|约|左右|共计|不要|取消|[0-9]多',text))):
        return None
    qty,unit=amounts[0] if amounts else (None,None)
    left=QTY.sub('',text)
    rest=left.removeprefix('@北极星')
    plain=bool(qty and re.fullmatch(r'(?:改成|改为|需要|要|我要|那|有|一共要)?(?:够吗|可以吗|吗|呢)?[?。]?',rest))
    spec=SPEC.fullmatch(left)
    color=catalog.color_question(left)
    if plain or spec or color:
        prior=plan(recent[1:][::-1],catalog) if len(recent)>1 else None
        if prior and prior['sku'] and prior['intent']=='stock':
            old=prior['sku']
            sku=old
            if color:sku=catalog.variant(old,color)
            elif spec:
                family,_,shade=catalog.specs.get(old,('','',''))
                found=[s for s,t in catalog.specs.items() if family and t==(family,spec[1],shade)]
                sku=found[0] if len(found)==1 else ''
            answer=dict(intent='stock',sku=sku,context='previous' if sku else 'ambiguous')
            if sku and (qty or prior.get('qty')):
                answer.update(qty=int(qty or prior['qty']),unit=unit or prior['unit'])
            return answer
        if plain or spec:return dict(intent='stock',sku='',context='missing')
    # The original path handles pronouns and short clarifying questions.
    normalized=[*recent[1:][::-1],dict(recent[0],text=left)] if qty else recent[::-1]
    answer=single_plan(normalized,catalog)
    if qty and answer and answer['sku'] and answer['intent'] in ('question','stock','product'):
        if intent_of(left) in ('question','stock'):
            answer.update(intent='stock',qty=int(qty),unit=unit)
    return answer


def context_rows(store,g):
    # Only the live tail for this group, after the latest human/baseline/gap.
    result=[]
    newest=None
    rechecked=0
    for e in reversed(store.events):
        if e['group']!=g or e['state']=='backfill':continue
        if e['state']=='resume':
            if e.get('rechecked_mention'):rechecked=e['rechecked_mention']
            continue
        if e['state']=='gap' and rechecked:continue
        if e['state']!='append' or (rechecked and e['time']!=rechecked):break
        rechecked=0
        if newest is None:
            newest=e['time']
            if not 0<=time.time()-newest<7200:return []
        if newest-e['time']>300:break
        for row in reversed(e['content']):
            if row.get('direction')!='INBOUND' or row.get('kind')!='TEXT':return result[::-1]
            result.append(row)
            if len(result)>=4:return result[::-1]
    return result[::-1]


class Session:
    def __init__(self,gateway):
        self.gateway=gateway
        self.jobs={}
        self.catalog=None
        self.loaded=0
        self.lock=threading.Lock()

    @classmethod
    def from_env(cls,env,link=None):
        if env.get('POLARIS_PREVIEW')!='1':return None
        return cls(link)

    def work(self,entry,rows,trigger):
        try:
            with self.lock:
                if self.catalog is None or time.monotonic()-self.loaded>600:
                    self.catalog=Catalog(self.gateway.catalog())
                    self.loaded=time.monotonic()
                data=plan(rows,self.catalog)
                if entry.get('pair'):
                    first=plan(rows[:1],self.catalog)
                    if not (first and first['intent']=='stock' and first['sku'] and
                            data and data['intent']=='stock' and data['context']=='previous'
                            and data['sku'] and data['sku']!=first['sku']
                            and self.catalog.color_question(clean(rows[-1]['text']))):
                        entry['result']=('历史有缺口，无法唯一确认换色商品 · 暂不生成建议',{'pState':4})
                        return
            if not data:
                entry['result']=('请人工核实 · 此内容不进入模型预演',{'pState':4})
                return
            if entry.get('cancel'):return
            out=self.gateway.draft(job=entry['key'],trigger=trigger,**data)
            stock=out['stock']
            checked=out['checked']
            now=time.time()
            if not -15<=now-checked<900:raise TimeoutError
            origin=out['source']
            if data['context']=='previous' and re.search('上一款|上个款|原款|上一种|上一个颜色',out['draft']):
                # Selecting a new variant never describes the old SKU's stock.
                out=dict(out,draft=re.sub('上一款|上个款|原款|上一种|上一个颜色','这款',out['draft']))
                origin='guard'
            reason='群内提及' if trigger=='mention' else '等待人工超时'
            title=reason+' · '+INTENT[data['intent']]+' · '+SOURCE[origin]
            if data['context']=='previous':title+=' · 结合上文选款'
            product=out['product']
            if data['sku'] and product and product.split()[0]!=data['sku']:raise ValueError('product')
            fact=(product+' · ' if product else '')+WHY[stock]
            if data.get('qty'):fact+=' · 需求 '+str(data['qty'])+data['unit']
            label=title+'\r\n'+out['draft']+'\r\n依据  '+fact+' · '+time.strftime('%H:%M',time.localtime(checked))
            entry['until']=min(checked,now)+900
            entry['card']=dict(sku=data['sku'],draft=out['draft'],until=int(entry['until']))
            entry['result']=(label,dict(pState=2,pReady=1,pModel=int(origin=='mimo'),
                pWait=max(0,int(1000*(time.monotonic()-entry.get('start',time.monotonic())))),
                pStock=STOCKS.index(stock)+1,pProduct=int(bool(product)),pContext=int(data['context']=='previous'),
                pSource=('mimo','guard','fallback').index(origin)+1))
        except Exception:
            entry['result']=('预演暂不可用 · 请人工核实，未生成建议',{'pState':3})

    def step(self,history,g,numbers,state,items=()):
        if not 1<=g<=3 or history.registry.names[g-1]!=GROUPS[g-1] or g not in history.registry.enabled:
            return '仅对三个测试群开放预演',{'pState':0}
        if state in ('checking','blind','scroll','back','error','reframe','gap','shift') or numbers.get('checking'):
            return '正在核实当前会话 · 暂不展示建议',{'pState':0}
        v=numbers.get('judge'+str(g))
        pair=[]
        if (v==REVIEW and items and self.gateway and not numbers.get('tailHold')
                and state in ('same','idle','base') and not numbers.get('blind')):
            pair=history.stores[g-1].preview_pair(g,items,numbers)
        if numbers.get("tailHold") or (not pair and v not in (MENTION,DUE)):
            prior=self.jobs.pop(g,None)
            if prior:prior['cancel']=True
            if numbers.get('tailHold'):
                cause='款号识别未通过复核' if numbers['tailHold']==2 else '气泡正文可能不完整'
                return cause+' · 请对照原消息，暂停生成建议',{'pState':4}
            why={3:'读到了 @北极星，但无法确认提及边界。请查看群里是否选中了北极星。',
                 4:'未能确认发言人昵称是否与本群员工名单相符，暂不生成建议。',
                 5:'新旧画面衔接不完整。旧消息仅保留供查档，新问题会单独判断。'}
            reason=numbers.get('pairStage')
            if reason in (4,5):why[5]='相邻消息未对齐，无法确认追问指的是哪一款。'
            if reason in (6,7):why[5]='前后两条的昵称或员工标识无法确认，暂不沿用上条商品。'
            if reason in (8,9,10):why[5]='两次读取的提及、正文或发言人未通过复核，暂不沿用上条商品。'
            text={WAIT:'等待人工接待，尚未到时',4:'已见人工发言 · 原建议已撤销',
                  5:why.get(numbers.get('reviewWhy'),why[5]),7:'敏感事项 · 请人工处理'}
            return text.get(v,'当前没有需要预演的问题'),{'pState':0}
        store=history.stores[g-1]
        ctx=store.data['groups'].get(str(g),{})
        decision=ctx.get('advice',{})
        if decision.get('code')!=v or str(g) in store.restoring or not self.gateway:
            return '等待确认或预演服务未配置',{'pState':3}
        key=store.tag('preview15',g,v,decision['changed'],ctx['total'])
        if pair:key=store.tag('review-pair',key,ctx['ids'][-2:])
        entry=self.jobs.get(g)
        if not entry or entry['key']!=key:
            if entry:entry['cancel']=True
            rows=pair or context_rows(store,g)
            if not rows or not plan(rows,Catalog([])):
                return '上下文不足或涉及敏感事项 · 请人工处理',{'pState':4}
            entry={'key':key,'pair':bool(pair),'start':time.monotonic()}
            self.jobs[g]=entry
            trigger='mention' if pair or v==MENTION else 'timeout'
            threading.Thread(target=self.work,args=(entry,rows,trigger),daemon=True).start()
        if entry.get('until',float('inf'))<=time.time():
            return '上次建议已过期，请重新核实',{'pState':5}
        text,facts=entry.get('result',('正在核对商品信息并生成建议…',{'pState':1}))
        if pair and facts.get('pReady'):
            # Preview overlay only. Never rewrite arrival counts, timers or the gap.
            facts=dict(facts,pPair=1,**{'judge'+str(g):MENTION})
        return text,facts
