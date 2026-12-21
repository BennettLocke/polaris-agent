"""A manages bounded internal replays on B. No WeCom or input APIs."""
from collections import Counter
from contextlib import contextmanager
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import uuid

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(BASE/'local'/'deployment'))
HOME = BASE / 'local' / 'diagnostics' / 'v0151'
VERSION = '0.15.1'
PREFIX = r'cd /d "%ProgramData%\Polaris-B\AutoIM\Reader15" && ..\runtime\python.exe -I -B -X utf8 '
SAMPLES, INTERVAL, SHIFT = 24, 1080, 480*60


def remote(op, index=None):
    if op in ('rules','health') and index is None:
        arg = op
    elif op in ('sample','ocr') and type(index) is int and 0<=index<8:
        arg = op+' '+str(index)
    else:
        raise ValueError('fixed diagnostic actions only')
    import station_a
    raw = station_a.ssh(PREFIX+'bench151.py '+arg, timeout={'health':16,'sample':80}.get(op,180))
    data = json.loads(raw)
    if data['version']!=VERSION:
        raise RuntimeError('incompatible diagnostic')
    return data


def stamp(ts=None):
    return time.strftime('%Y-%m-%d %H:%M:%S',time.localtime(ts))


def atomic(path, text):
    tmp = path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(text,encoding='utf8')
    for count in range(6):
        try:
            os.replace(tmp,path)
            return
        except PermissionError:
            if count==5:
                raise
            time.sleep(.1)


def append(path, data):
    with path.open('a',encoding='utf8') as out:
        out.write(json.dumps(data,ensure_ascii=False)+'\n')


@contextmanager
def exclusive():
    import msvcrt
    HOME.mkdir(exist_ok=True, parents=True)
    with (HOME/'job.lock').open('a+b') as f:
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            yield False
            return
        try:
            yield True
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)


def status():
    try:
        data = json.loads((HOME/'latest.json').read_text('utf8'))
    except (OSError,ValueError):
        return {}
    if data['running'] and time.time()-data['updated']>125:
        data['phase']='心跳中断，请检查 A 电脑'
    return data


def start(mode):
    if mode not in ('night','replay'):
        raise ValueError
    with exclusive() as free:
        if not free:
            return False
    pythonw=Path(sys.executable).with_name('pythonw.exe')
    subprocess.Popen([str(pythonw),'-B',str(Path(__file__).resolve()),mode],cwd=BASE,
                     creationflags=subprocess.CREATE_NO_WINDOW,stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    return True


def stop():
    state = status()
    if not state.get('running'):
        return False
    (HOME/('stop-'+uuid.UUID(state['id']).hex)).touch()
    return True


def check_batch(rows,batch):
    ids = (['T%03d'%x for x in range(1,301)] if batch is None else
           ['V%03d'%x for x in range(batch*25+1,batch*25+26)])
    if [x['id'] for x in rows]!=ids or any(type(x['passed']) is not bool for x in rows):
        raise ValueError('missing or duplicate cases')


def metrics(rows):
    visual = [x for x in rows if x['id'].startswith('V')]
    rule = [x for x in rows if x['id'].startswith('T')]
    def count(data,key):
        return sum(x[key] is True for x in data)
    return dict(n=len(rows),passed=count(rows,'passed'),rules=len(rule),rule_pass=count(rule,'passed'),
                ocr=len(visual),ocr_pass=count(visual,'passed'),exact=count(visual,'exact'),
                detected=count(visual,'detected'),extras=sum(x['extras'] for x in visual),
                names=sum(x['sender'] is not None for x in visual),named=count(visual,'sender'),
                chars=sum(x['chars'] for x in visual),errors=sum(x['errors'] for x in visual),
                direction=count(visual,'direction'),
                at=sum(x['want'][0]==2 for x in visual),
                hit=sum(x['want'][0]==2 and x['got'][0]==2 for x in visual),
                false_at=sum(x['want'][0]!=2 and x['got'][0]==2 for x in visual))


def stability(log):
    received = [x for x in log if 'live' in x]
    live = [x for x in received if x['live'] and x['worker']]
    jumps = [int(y['ts']-x['ts']) for x,y in zip(log,log[1:])]
    deltas = Counter()
    restarts = 0
    for x,y in zip(received,received[1:]):
        if y['sec']<x['sec'] or y['loops']<x['loops']:
            restarts+=1
            continue
        for key in ('loops','heavy','failed','stalls','gaps','added','reloads'):
            deltas[key]+=max(0,y[key]-x[key])
    changes = 0
    visits = Counter()
    last = 0
    seen = {}
    for pos,sample in enumerate(live):
        if pos==0 or sample['sec']<live[pos-1]['sec']:
            seen={k:g['t'] for k,g in sample['groups'].items()}
            last=max(seen,key=seen.get,default=0)
            continue
        for k,g in sorted(sample['groups'].items(),key=lambda t:t[1]['t']):
            if g['t']<sample['sec']-70 or seen.get(k,-1)>=g['t']:
                continue
            if last and last!=k:
                changes+=1
            last=k
            visits[k]+=1
            seen[k]=g['t']
    return dict(samples=len(log),online=len(live),issues=len(log)-len(received),
                polling=sum(bool(x['polling']) for x in live),maxInterval=max(jumps,default=0),
                peak=max((x['rss'] for x in live),default=0),restarts=restarts,delta=dict(deltas),
                visits=dict(visits),changes=changes,
                warnings=dict(Counter(a for x in received for a in x['alerts'])))


def keep_awake(enabled):
    # A per-thread request only. It expires with this process. No display or lock overrides.
    return bool(ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if enabled else 0x80000000))


class Run:
    def __init__(self,mode):
        self.ident=uuid.uuid4().hex
        self.path=HOME/(time.strftime('%Y%m%d-%H%M%S')+'-'+self.ident[:6])
        self.path.mkdir(parents=True)
        self.mode=mode
        self.lock=threading.Lock()
        self.stopfile=HOME/('stop-'+self.ident)
        self.cancel=threading.Event()
        self.finished=threading.Event()
        self.started=time.time()
        self.clock=time.monotonic()
        self.limit=SHIFT if mode=='night' else 2400
        self.log=[]
        self.rows=[]
        self.models=[]
        self.checks={}
        self.errors=[]
        self.awake=False
        self.end=''

    def issue(self,stage,err):
        with self.lock:
            self.errors.append(stage+' / '+type(err).__name__)

    def stopping(self):
        if self.stopfile.exists() or time.monotonic()-self.clock>=self.limit:
            self.cancel.set()
        return self.cancel.is_set()

    def replay(self):
        try:
            for index in (None,*range(8)):
                if self.stopping():
                    break
                try:
                    result=remote('rules') if index is None else remote('ocr',index)
                    rows=result['rows']
                    check_batch(rows,index)
                    atomic(self.path/('rules.json' if index is None else 'ocr-%d.json'%index),
                           json.dumps(result,ensure_ascii=False,indent=2))
                    with self.lock:
                        self.rows.extend(rows)
                        self.checks.update(result.get('checks',{}))
                except Exception as err:
                    self.issue('rules' if index is None else 'ocr-%d'%index,err)
        finally:
            self.finished.set()

    def model(self):
        for slot in range(SAMPLES):
            # No catch-up bursts after sleep or a connection outage.
            target=self.clock+slot*INTERVAL
            while not self.stopping() and time.monotonic()<target:
                self.cancel.wait(1)
            if self.stopping():
                break
            row=dict(slot=slot+1,at=stamp(),case=slot%8)
            if time.monotonic()-target>120:
                row.update(skipped='missed',passed=False)
            else:
                try:
                    row.update(remote('sample',slot%8))
                except Exception as err:
                    row.update(error=type(err).__name__,passed=False)
            with self.lock:
                self.models.append(row)
            append(self.path/'samples.jsonl',row)

    def measure(self):
        item=dict(ts=time.time(),at=stamp())
        try:
            item.update(remote('health'))
        except Exception as err:
            item['error']=type(err).__name__
        self.log.append(item)
        append(self.path/'health.jsonl',item)
        if self.mode=='night' and item.get('live'):
            self.limit=min(self.limit,time.monotonic()-self.clock+max(0,SHIFT-item['sec'])+45)
        return item

    def save(self):
        from report151 import render
        with self.lock:
            rows,models,checks,errors=list(self.rows),list(self.models),dict(self.checks),list(self.errors)
        phase=self.end or ('模拟回放中' if not self.finished.is_set() else '夜间采样中')
        state=dict(version=VERSION,id=self.ident,folder=self.path.name,mode=self.mode,
                   running=not self.end,phase=phase,pid=os.getpid(),updated=time.time(),
                   start=stamp(self.started),now=stamp(),deadline=stamp(self.started+self.limit),
                   awake=self.awake and not self.end,bench=metrics(rows),health=stability(self.log),
                   checks=checks,models=models,errors=errors,budget=SAMPLES if self.mode=='night' else 0)
        report=render(state,rows)
        value=json.dumps(state,ensure_ascii=False,indent=2)
        atomic(self.path/'report.html',report)
        atomic(self.path/'summary.json',value)
        atomic(HOME/'report.html',report)
        atomic(HOME/'latest.json',value)

    def main(self):
        threads=[]
        try:
            self.awake=keep_awake(True)
            self.measure()
            if not self.awake:
                self.errors.append('A 未能请求临时防睡眠')
            self.save()
            for work in ([self.replay,self.model] if self.mode=='night' else [self.replay]):
                thread=threading.Thread(target=work,daemon=True)
                threads.append(thread)
                thread.start()
            read_at=time.monotonic()+30
            write_at=time.monotonic()+5
            while not self.stopping():
                if self.mode=='replay' and self.finished.is_set():
                    break
                if time.monotonic()>=read_at:
                    current=self.measure()
                    if self.mode=='night' and current.get('state') in ('closed','expired','paused'):
                        self.end={'closed':'B 已关闭','expired':'B 观察到时','paused':'B 已暂停'}[current['state']]
                        break
                    read_at=time.monotonic()+30
                if time.monotonic()>=write_at:
                    self.save()
                    write_at=time.monotonic()+(15 if self.finished.is_set() else 5)
                self.cancel.wait(1)
            if not self.end:
                self.end='已手动停止' if self.stopfile.exists() else ('回放结束' if self.mode=='replay' else '到时结束')
        except Exception as exc:
            self.issue('runner',exc)
            self.end='任务中断'
        finally:
            self.cancel.set()
            try:
                for t in threads:
                    t.join(timeout=185)
            finally:
                keep_awake(False)
            self.save()


if __name__=='__main__':
    if sys.argv[1:] not in (['night'],['replay']):
        raise SystemExit(2)
    with exclusive() as free:
        if not free:
            raise SystemExit(3)
        Run(sys.argv[1]).main()
