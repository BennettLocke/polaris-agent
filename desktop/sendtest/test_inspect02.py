"""Only synthetic frames, run using the bundled Reader15 OCR engine."""
import io
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inspect02 as t
from verify_groups import image
from test_adaptive import encode
from PIL import Image, ImageDraw, ImageFont


def sample(op, step, *, wrong=None, body=None, choices=None, alert=False,
           results=None, heading='群聊', query=None, out=None, with_button=True):
    current = wrong or t.ROUTE[step-1 if op in 'LSFQ' else step]
    name = t.NAMES[t.ROUTE[step]-1]
    marker = t.MARKERS[step]
    options = choices if choices is not None else [g for g in (1,2,3) if g != current]
    frame = image(current, options)
    im = Image.fromarray(frame.pixels[:, :, ::-1].copy())
    d = ImageDraw.Draw(im)
    face = Path(os.environ['WINDIR'])/'Fonts/msyh.ttc'
    def label(x, y, text, size=15, color='black'):
        d.text((x,y), text, fill=color, font=ImageFont.truetype(str(face), size), anchor='lt')
    d.rectangle((330,690,590,755), fill='white')
    if body is None:
        body = marker if op == 'D' else ''
    for j, line in enumerate(body.splitlines()):
        label(337,696+22*j,line)
    if with_button:
        label(850,818,'发送(S)',13,'#455663')
    if op == 'V' or out:
        d.rounded_rectangle((757,586,902,621),6,fill='#c6e7ff')
        label(767,596,marker if out is None else out)
        if alert:
            d.ellipse((733,595,749,611),fill='red')
    if op in 'SFQ':
        d.rounded_rectangle((76,22,253,54),6,fill='white' if op != 'S' else '#e4e7eb')
        if op == 'S':
            label(114,31,'搜索',14,'#646d78')
        else:
            d.rectangle((60,64,306,850),fill='white')
            if op == 'Q':
                label(110,31,query or name,14)
                options = [name] if results is None else results
                d.rectangle((76,54,475,248+64*(len(options)-1)),fill='white')
                label(90,70,heading,14)
                label(142,191+64*(len(options)-1),'进入全局搜索 (Ctrl+Alt+F)',14)
                for j, value in enumerate(options):
                    label(142,116+64*j,value,14,'#2573ed')
                    label(142+int(d.textlength(value,font=ImageFont.truetype(str(face),14)))+9,116+64*j,'(3)',14)
    return t.adaptive.receive(io.BytesIO(encode(t.np.asarray(im)[:,:,::-1].copy(),96)))


def split_search(step, **opts):
    overlay = sample('Q',step,**opts)
    main = sample('F',step,wrong=opts.get('wrong'),body=opts.get('body'))
    main.pixels[20:56,80:300] = overlay.pixels[20:56,80:300]
    panel = t.np.zeros((405,390,3), dtype=t.np.uint8)
    panel[63:,81:367] = overlay.pixels[63:405,81:367]
    return main, t.adaptive.Frame(panel,390,405,96)


def packet(op, step):
    head = bytes([ord(op),step])
    if op == 'Q':
        main, panel = split_search(step)
        return head+encode(main.pixels,96)+encode(panel.pixels,96)
    return head+encode(sample(op, step).pixels,96)


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reader = t.w.LocalTextRecognizer()

    def check(self, op, step, kind, **opts):
        if op == 'Q':
            main, panel = split_search(step,**opts)
            anchor = t.adaptive.locate(sample('F',step).pixels)[0]
            session = dict(focus=((step,main.width,main.height,96,False),anchor))
            got = t.inspect(main,self.reader,op,step,session,panel)
        else:
            got = t.inspect(sample(op,step,**opts), self.reader, op, step)
        self.assertEqual(got['state'], kind, (op,step,got))
        return got

    def test_list(self):
        for step in range(3):
            self.check('L', step, 'label')
        self.check('L', 0, 'list', choices=[2,2])
        self.check('L', 0, 'list', choices=[3])

    def test_search(self):
        for step in range(3,6):
            self.check('S', step, 'search_box')
            self.check('F', step, 'search_focus')
            self.check('Q', step, 'result')

    def test_obscured_divider_still_checks_title_and_composer(self):
        session = {}
        start = sample('F',4)
        self.assertEqual(t.inspect(start,self.reader,'F',4,session)['state'],'search_focus')
        main, panel = split_search(4)
        main.pixels[54:107,309:918] = 249
        self.assertIsNone(t.adaptive.locate(main.pixels)[0])
        self.assertEqual(t.inspect(main,self.reader,'Q',4,session,panel)['state'],'result')
        self.assertEqual(t.inspect(main,self.reader,'Q',4,session,panel)['state'],'anchor')
        self.check('Q',4,'title',wrong=1)
        self.check('Q',4,'draft',body='已有草稿')
        different = dict(focus=((3,1080,860,96),t.adaptive.locate(start.pixels)[0]))
        self.assertEqual(t.inspect(main,self.reader,'Q',4,different,panel)['state'],'anchor')

    def test_popup_name_and_count_are_independent(self):
        for name in t.NAMES:
            _, panel = split_search(5,results=[name])
            self.assertEqual(t.popup_group(panel.pixels,self.reader,121), name)
        for other in ('北极星测试群12','北极星测试群1','北极星测试群…'):
            _, panel = split_search(5,results=[other])
            self.assertIsNone(t.popup_group(panel.pixels,self.reader,121))
        _, panel = split_search(5,results=[t.NAMES[2]])
        panel.pixels[108:138,241:361] = 255
        self.assertIsNone(t.popup_group(panel.pixels,self.reader,121))

    def test_caret_is_not_an_extra_digit(self):
        main, panel = split_search(4)
        main.pixels[28:48,205] = 0
        anchor = t.adaptive.locate(sample('F',4).pixels)[0]
        session = dict(focus=((4,1080,860,96,False),anchor))
        self.assertEqual(t.inspect(main,self.reader,'Q',4,session,panel)['state'],'result')

    def test_query_is_only_a_hint(self):
        self.check('Q',3,'result',query=t.NAMES[0])
        self.check('Q',3,'no_match',query=t.NAMES[1],results=[t.NAMES[0]])

    def test_search_excludes_contact_and_duplicate(self):
        self.check('Q',3,'no_section',heading='联系人')
        self.check('Q',3,'multiple',results=[t.NAMES[1]]*2)
        self.check('Q',5,'no_match',results=[t.NAMES[1],t.NAMES[2]])
        result = self.check('Q',5,'result',results=[t.NAMES[1],t.NAMES[2],t.NAMES[0]])
        self.assertEqual(result['y'],249)
        self.check('Q',5,'name_count',results=['北极星测试群12'])

    def test_title_and_draft(self):
        self.check('L',0,'title',wrong=3)
        self.check('D',0,'title',wrong=1)
        self.check('E',0,'draft',body='保留草稿')
        self.check('E',0,'not_empty',body=t.MARKERS[0])
        self.check('D',0,'draft',body=t.MARKERS[1])
        self.check('D',0,'draft',body=t.MARKERS[0]+'\n其他内容')
        self.check('D',0,'button',with_button=False)

    def test_verify(self):
        self.check('E',0,'existing',out=t.MARKERS[0])
        self.check('V',0,'other_bubble',out=t.MARKERS[1])
        self.check('V',0,'failed',alert=True)
        self.check('V',0,'not_empty',body=t.MARKERS[0])
        self.check('V',0,'title',wrong=1)

    def test_fixed_route(self):
        self.assertEqual(t.ROUTE,(2,3,1,2,3,1))
        for i in range(6):
            self.assertEqual(t.MARKERS[i],'北极星发送测试%02d' % (i+2))
            self.check('E',i,'blank')
            self.check('D',i,'ready')
            self.check('V',i,'bubble')
        for op, num in [('L',4),('Q',0),('D',6),('V',-1),('X',0)]:
            self.assertEqual(t.inspect(None,self.reader,op,num)['state'],'route')


if __name__ == '__main__':
    unittest.main(verbosity=2)
