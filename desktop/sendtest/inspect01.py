"""Offline preflight for the standalone, operator-confirmed single message test."""
import contextlib
import io
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path.cwd()))
import adaptive
import watch as w
import numpy as np

GROUP = '北极星测试群'
MARKER = '北极星发送测试01'


def exactly(reader, px, rect, expected, score):
    words = reader.read(px, rect)
    return (len(words)==1 and words[0].score>=score and words[0].text.strip()==expected)


def inspect(frame, reader):
    px = frame.pixels
    geo,mask = adaptive.locate(px)
    if geo is None or mask!=15:
        return dict(state='layout')
    if not exactly(reader,px,geo.title,GROUP,.93):
        return dict(state='title')
    h=px.shape[0]
    left=geo.chat.left-2
    right=geo.chat.right+1
    top=geo.chat.bottom+1
    if h-top<133 or right-left<390:
        return dict(state='size')
    entry=w.Box(left+21,top+35,right-21,h-49)
    body=entry.crop(px)
    if body.size==0 or np.mean(body.min(2)>248)<.94:
        return dict(state='composer')
    # Blank except for a single caret. Unknown or pre-existing drafts are never replaced.
    yy,xx=np.nonzero(body.min(2)<235)
    caret=(len(xx) and max(xx)<21 and max(xx)-min(xx)<=2 and max(yy)<37)
    if not len(xx) or caret:
        state='empty'
    elif exactly(reader,px,entry,MARKER,.95):
        state='ready'
        # Do not accept extra text/attachments beyond the first, short line.
        if max(yy)>42 or max(xx)>215 or min(xx)>22:
            state='draft'
    else:
        state='draft'
    if state=='ready':
        action=w.Box(right-113,h-57,right-17,h-17)
        labels=reader.read(px,action)
        if len(labels)!=1 or labels[0].score<.83 or w.clean(labels[0].text) not in ('发送(S)','发送'):
            return dict(state='button')
        x,y=labels[0].box.center
    else:
        x=y=0
    return dict(state=state,title=frame.physical(geo.title),entry=frame.physical(entry),
                x=round(x*frame.width/px.shape[1]),y=round(y*frame.height/h))


def main():
    pipe=sys.stdin.buffer
    with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
        reader=w.LocalTextRecognizer()
    while True:
        frame=adaptive.receive(pipe)
        if frame is None:
            return
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            data=inspect(frame,reader)
        print(json.dumps(data,separators=(',',':')),flush=True)


if __name__=='__main__':
    main()
