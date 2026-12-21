"""Fixed-host relay. No archive or desktop access."""
import http.client
import json
import re
import time
from pathlib import Path
from rehearsal import SKU, INTENT

HOST='ai.513sjbz.com'
PATH='/api/polaris-agent/preview'
STATION='ec2b1005'


class Gateway:
    def __init__(self):
        self.key=(Path(__file__).resolve().parents[2]/'preview.key').read_text('ascii').strip()
        if not re.fullmatch('[a-zA-Z0-9_-]{48}',self.key):raise ValueError('unpaired')

    def call(self,op,**args):
        conn=http.client.HTTPSConnection(HOST,timeout=7)
        try:
            data=json.dumps(dict(station=STATION,op=op,**args),ensure_ascii=True).encode('ascii')
            conn.request('POST',PATH,data,{'Authorization':'Bearer '+self.key,'Content-Type':'application/json'})
            res=conn.getresponse()
            if res.status!=200:raise RuntimeError('unavailable')
            return json.loads(res.read(512000 if op=='catalog' else 4096))
        finally:
            conn.close()

    def catalog(self):return self.call('catalog')['items']

    def draft(self,*,job,trigger,intent,sku,context,qty=None,unit=None):
        if (not re.fullmatch('[0-9a-f]{32}',job) or trigger not in ('mention','timeout')
            or intent not in INTENT or (sku and not SKU.fullmatch(sku))
            or context not in ('current','previous','missing','ambiguous')):raise ValueError('summary')
        extra={}
        if qty is not None or unit is not None:
            if (type(qty) is not int or not 1<=qty<=999999 or unit not in ('套','件','箱','个','盒','包')
                    or intent!='stock' or not sku):raise ValueError('quantity')
            extra.update(qty=qty,unit=unit)
        out=self.call('draft',job=job,trigger=trigger,intent=intent,sku=sku,context=context,**extra)
        limit=time.monotonic()+40
        while out.get('state')=='pending' and time.monotonic()<limit:
            time.sleep(1.1)
            out=self.call('poll',job=job)
        if out.get('state')!='ready':raise TimeoutError
        return out
