import numpy as np
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import watch as w
from autoim.wecom.visual_ocr import TextSpan

def check():
    pixels = np.full((760,1080,3),250,np.uint8)
    card = w.Box(327,120,577,217)
    quote = w.Box(327,252,519,294)
    picture = w.Box(327,330,490,468)
    card.crop(pixels)[:]=254
    quote.crop(pixels)[:]=218
    # Deterministic high-texture test tile and synthetic file metadata. No file opened.
    picture.crop(pixels)[:]=np.random.default_rng(5).integers(20,218,(138,163,3),dtype=np.uint8)
    spans = (
        TextSpan("测试文档.pdf",w.Box(341,130,457,146),.99),
        TextSpan("6.6K",w.Box(341,149,383,165),.99),
        TextSpan("PDF",w.Box(531,142,557,158),.99),
        TextSpan("引用测试",w.Box(341,263,428,279),.99),
    )
    class FixedSpans:
        def read(self,*args,**kw):
            return spans
    items,_,skip,_=w.read_chat(pixels,FixedSpans())
    assert [i.message.kind for i in items]==["FILE","COMPLEX_CANDIDATE","IMAGE"], [i.message.kind for i in items]
    assert not items[0].message.file.content_read
    assert w.metrics(items)['quoteText']==1 and skip==0
    print("synthetic file, complex card and image OK")

if __name__=="__main__":
    check()
