"""Optionally start one fixed HTTPS relay at application startup.

The desktop owns this pipe. The vision reader stays offline, including
its worker threads. The relay receives neither window data nor chat text.
"""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path


def execute(gateway, packet):
    import re
    if packet=={"op":"catalog"}:
        return gateway.catalog()
    if not isinstance(packet,dict) or set(packet)!={"op","args"} or packet['op']!='draft':
        raise ValueError("operation")
    args=packet['args']
    expected={'job','intent','context','sku','trigger'}
    if isinstance(args,dict) and 'qty' in args:
        if (type(args['qty']) is not int or not 1<=args['qty']<=999999 or
                args.get('unit') not in ('套','件','箱','个','盒','包') or
                args.get('intent')!='stock' or not args.get('sku')):raise ValueError('quantity')
        expected.update(('qty','unit'))
    if (not isinstance(args,dict) or set(args)!=expected
            or not all(type(v) is str for k,v in args.items() if k!='qty')
            or not re.fullmatch('[0-9a-f]{32}',args['job'])
            or args['intent'] not in ('stock','product','pack','hello','check','question')
            or args['context'] not in ('current','previous','missing','ambiguous')
            or args['trigger'] not in ('mention','timeout')
            or (args['sku'] and not re.fullmatch('SJ[0-9]{3,6}',args['sku']))):
        raise ValueError("invalid summary")
    return gateway.draft(**args)


class LocalLink:
    def __init__(self):
        self.lock=threading.Lock()
        self.proc=subprocess.Popen([sys.executable,'-I','-B','-X','utf8',str(Path(__file__).resolve()),'--serve'],
            cwd=Path(__file__).resolve().parent,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)

    def exchange(self,payload):
        with self.lock:
            self.proc.stdin.write(json.dumps(payload,ensure_ascii=True).encode('ascii')+b'\n')
            self.proc.stdin.flush()
            result=json.loads(self.proc.stdout.readline(524288))
            if 'data' not in result:raise ConnectionError('preview unavailable')
            return result['data']

    def catalog(self):
        return self.exchange({'op':'catalog'})

    def draft(self,**args):
        return self.exchange({'op':'draft','args':args})


def connect():
    try:return LocalLink()
    except OSError:return None


if __name__=='__main__' and sys.argv[1:]==['--serve']:
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from https_preview import Gateway
    gateway=Gateway()
    for line in sys.stdin.buffer:
        try:
            if len(line)>800:raise ValueError
            out={'data':execute(gateway,json.loads(line))}
        except Exception:
            out={'error':1}
        print(json.dumps(out,ensure_ascii=True,separators=(',',':')),flush=True)
