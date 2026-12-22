"""Observe confirmed daytime customer rooms. This module has no delivery operations."""
import hashlib
import json
import queue
import threading
import time
import uuid


class Learner:
    def __init__(self,emit):
        self.emit=emit
        self.seen={}

    @staticmethod
    def event(row):
        m=row.message
        text=(m.text or "").strip()
        if (m.kind!="TEXT" or not text or len(text)>1400 or m.status in ("OCR_PARTIAL","SKU_UNCERTAIN")
                or not all(c.isprintable() or c in "\r\n\t" for c in text)):
            return ("gap","","")
        if m.direction=="OUTBOUND":return ("out","",text)
        name=(m.sender_name or "").strip()
        if (m.direction!="INBOUND" or not name or len(name)>80 or not name.isprintable()
                or row.source!="label" or row.score<.88):
            return ("gap","","")
        return ("in",name,text)

    def observe(self,s,policy,g,rows,uncertain,seed=False):
        cfg=s.get("learning35",{})
        if (not cfg.get("active") or g<=4 or not s.get("monitor") or s.get("active")
                or not policy or policy[1]!="客户群" or not policy[3]):
            self.seen.pop(g,None)
            return
        now=s["now"]
        epoch=(cfg["day"],cfg["revision"],policy[0],policy[2])
        session=self.seen.get(g)
        if not session or session["epoch"]!=epoch:
            session=self.seen[g]=dict(epoch=epoch,run=uuid.uuid4().hex,previous=None,
                                      candidate=None,initial=seed)
        events=[self.event(row) for row in rows[-32:]]
        keys=[hashlib.sha256(repr(x).encode()).digest()[:16] for x in events]
        if not keys and (uncertain or session["previous"]):
            session["candidate"]=None
            return
        # Require the same frame twice, never use a single unconfirmed OCR reading.
        marker=(keys,uncertain)
        if session["candidate"]!=marker:
            session["candidate"]=marker
            return True
        prev=session["previous"]
        if prev==keys:return
        session["previous"]=keys
        if prev is None:
            if not session["initial"] or not keys or uncertain:return
            new=events[-1:]
        elif uncertain:
            new=[("gap","","")]
        elif not prev:
            new=events
        else:
            overlap=next((n for n in range(min(len(keys),len(prev)),0,-1) if prev[-n:]==keys[:n]),0)
            if not overlap or len(keys)<len(prev) and keys==prev[-len(keys):]:
                new=[("gap","","")]
            else:
                new=events[overlap:]
        for direction,name,text in new:
            token=uuid.uuid4().hex
            self.emit(dict(room=g,group=policy[0],revision=policy[2],config=cfg["revision"],
                           events=[[token,session["run"],now,direction,name,text]]))


class Upload:
    """Dedicated low-priority pipe. Receipts, grants and polling never wait for this pipe."""
    def __init__(self,parent,proc):
        self.parent=parent
        self.proc=proc
        self.items=queue.Queue(300)
        self.dropped=0
        self.accepted=0
        self.errors=0
        self.last_error=""
        threading.Thread(target=self.run,daemon=True,name="daytime-observation").start()

    def put(self,data):
        try:self.items.put_nowait(data)
        except queue.Full:self.dropped+=1

    def run(self):
        wait=self.parent.closed.wait
        while not self.parent.closed.is_set():
            try:item=self.items.get(timeout=1)
            except queue.Empty:continue
            t=time.monotonic()
            while not self.parent.closed.is_set():
                if time.monotonic()-t>240:
                    self.dropped+=1
                    break
                if self.parent.current() or not self.parent.schedule.get("learning35",{}).get("active"):
                    if self.parent.schedule.get("active"):
                        self.dropped+=1
                        break
                    wait(1)
                    continue
                try:
                    self.proc.stdin.write(json.dumps(dict(op="observe35",**item),ensure_ascii=False).encode()+b"\n")
                    self.proc.stdin.flush()
                    result=json.loads(self.proc.stdout.readline(4096))
                    if result.get("ok"):
                        self.accepted+=1
                        self.last_error=""
                        break
                    if result.get("conflict"):
                        self.dropped+=1
                        self.last_error="changed"
                        break
                    self.errors+=1
                    self.last_error="connection"
                except (OSError,ValueError):
                    self.errors+=1
                    self.last_error="pipe"
                    if self.proc.poll() is not None:return
                wait(5)
