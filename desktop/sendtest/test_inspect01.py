"""Run from build/AutoIM/Reader15. No real desktop, account or network."""
import io
import os
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import inspect01 as target
from PIL import Image,ImageDraw,ImageFont
from test_adaptive import fake,encode
import numpy as np


def sample(group=1,body='',button='发送(S)',font=15,width=1280,height=1400):
    px=fake(width,height,group=group)
    im=Image.fromarray(px[:,:,::-1].copy())
    d=ImageDraw.Draw(im)
    x,y=337,height-164
    face=str(Path(os.environ['WINDIR'])/'Fonts/msyh.ttc')
    d.rectangle((x-4,y-8,x+230,y+57),fill='white')
    for j,line in enumerate(body.splitlines()):
        d.text((x,y+22*j),line,fill='black',anchor='lt',font=ImageFont.truetype(face,font))
    d.text((width-230,height-42),button,fill='#455663',anchor='lt',font=ImageFont.truetype(face,13))
    return target.adaptive.receive(io.BytesIO(encode(np.asarray(im)[:,:,::-1].copy(),96)))


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reader=target.w.LocalTextRecognizer()

    def test_empty(self):
        self.assertEqual(target.inspect(sample(),self.reader)['state'],'empty')

    def test_wrong_group(self):
        self.assertEqual(target.inspect(sample(2,target.MARKER),self.reader)['state'],'title')

    def test_draft(self):
        for text in ('正在输入',target.MARKER+'1',target.MARKER+'\n测试'):
            self.assertEqual(target.inspect(sample(body=text),self.reader)['state'],'draft')

    def test_button(self):
        self.assertEqual(target.inspect(sample(body=target.MARKER,button=''),self.reader)['state'],'button')

    def test_exact(self):
        for font,width,height in ((15,1280,1400),(16,1080,760)):
            ans=target.inspect(sample(body=target.MARKER,font=font,width=width,height=height),self.reader)
            self.assertEqual(ans['state'],'ready')
            self.assertTrue(width-246<ans['x']<width-170 and height-58<ans['y']<height-12)


if __name__=='__main__':
    unittest.main()
