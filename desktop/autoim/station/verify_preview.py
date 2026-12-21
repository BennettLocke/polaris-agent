"""Run synthetic RapidOCR on any station. Optional authorized chat crops on A only."""
import sys,os,hashlib,io,contextlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from integrated import w,content
from advice import mention
from senders import attach_senders
from rehearsal import Catalog,plan

CAT=Catalog([['SJ1111','【星禾】半斤','黄色'],['SJ1110','【星禾】半斤','红色']])
REAL=[
 ('d8511e7f-dc41-46ec-a700-b13967c9b8cf','1a39e497aa4b9d2865c3b7dd9242fb47d6efe82af25539801bac4376846d72a7',(1582,73,2391,1184),8),
 ('298a4025-6ce5-4cb7-bec9-e6139f5d39f1','0dd670171cecd89c54052cc3d98a8a956b0a0277781234a86e79b74ce50d59c5',(1026,80,1835,1191),9)]
def sample():
    img=Image.new('RGB',(660,430),(245,247,250))
    d=ImageDraw.Draw(img)
    def text(x,y,t,size=15):
        font=ImageFont.truetype(str(Path(os.environ['WINDIR'])/'Fonts/msyh.ttc'),size)
        d.text((x,y),t,font=font,anchor='lt',fill='black')
    for i,t in enumerate(('请问星禾半斤黄色还有现货吗？','那红色呢？','SJ1111 还有现货吗？')):
        y=70+i*100
        text(16,y-23,'测试顾客',12)
        d.rounded_rectangle((16,y,16+[304,172,240][i],y+34),6,fill='#e4e7eb')
        d.rounded_rectangle((26,y+6,95,y+27),3,fill='#c3d5e7')
        text(30,y+10,'@北极星')
        text(101,y+10,t)
    return img

def read(img,reader,count):
    px=np.asarray(img.convert('RGB'))[:,:,::-1].copy()
    region=w.Box(0,0,img.width,img.height)
    items,away,_,diag=w.read_chat(px,reader,region)
    rows=attach_senders(px,region,items,reader)
    print('bubbles',len(rows),'expanded',diag.get('atExpanded',0),'codes',diag.get('skuChecked',0),
          'holds',diag.get('ocrHold',0),flush=True)
    assert len(rows)==count and not away
    return rows

def check(row,key,prior=()):
    assert mention(row.message)
    data=plan([content(x) for x in (*prior,row)],CAT)
    assert data and data['intent']=='stock' and data['sku']==key, 'stock or product mismatch'
    if prior:assert data['context']=='previous'
    assert row.source=='label'
def quantity_flow(reader):
    from integrated import content
    img=Image.new('RGB',(660,530),(245,247,250))
    d=ImageDraw.Draw(img)
    def txt(x,y,t,size=15):
     f=ImageFont.truetype(str(Path(os.environ['WINDIR'])/'Fonts/msyh.ttc'),size)
     d.text((x,y),t,font=f,anchor='lt',fill='black')
    for i,t in enumerate(('请问星禾半斤黄色还有现货吗？','300套','那红色呢？','那二三两的呢？')):
     y=70+i*100
     txt(16,y-23,'测试顾客',12)
     d.rounded_rectangle((16,y,16+[304,75,172,202][i],y+34),6,fill='#e4e7eb')
     if i!=1:
      d.rounded_rectangle((26,y+6,95,y+27),3,fill='#c3d5e7')
      txt(30,y+10,'@北极星')
     txt(101 if i!=1 else 26,y+10,t)
    rows=[content(x) for x in read(img,reader,4)]
    cat=Catalog([['SJ1111','【星禾】半斤','黄色'],['SJ1110','【星禾】半斤','红色'],['SJ1188','【星禾】二三两','红色']])
    for i in range(4):
     data=plan(rows[:i+1],cat)

     assert data['sku']==['SJ1111','SJ1111','SJ1110','SJ1188'][i]
     if i:assert data.get('qty')==300
    print("OCR quantity, shade and size OK")

def main():
    with contextlib.redirect_stderr(io.StringIO()):reader=w.LocalTextRecognizer()
    if '--local-fixtures' in sys.argv:
        for key,digest,bounds,n in REAL:
            data=(Path(os.environ['TEMP'])/('codex-clipboard-'+key+'.png')).read_bytes()
            assert hashlib.sha256(data).hexdigest()==digest
            with Image.open(io.BytesIO(data)) as image:
                rows=read(image.crop(bounds),reader,n)
            check(rows[7],'SJ1111')
            if n==9:
                check(rows[8],'SJ1111')
                assert w.clean(rows[8].message.text)=='@北极星请问星禾半斤黄色还有现货吗?'
        print('two local replays OK')
    rows=read(sample(),reader,3)
    check(rows[0],'SJ1111')
    check(rows[1],'SJ1110',[rows[0]])
    check(rows[2],'SJ1111')
    print('synthetic highlight, variant and code OK')
    quantity_flow(reader)
if __name__=='__main__':main()
