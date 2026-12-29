"""One WeCom window, separate notice and fixed after-hours jobs. No model replies."""

import sys, os, threading, json, time, subprocess, hashlib, re, collections
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path.cwd())]
from contract22 import VERSION, validate, from_queue, WATCH_STATES, watchdog_summary
from cloud21 import Sync


def actual_room(job):
    # Keep the server's logical center ID for grants, idempotent receipts and old clients.
    return job.get("center31",{}).get("room",job["room"])


def wire(learning=False):
    import http.client
    from https_preview import HOST, STATION, Gateway

    key = Gateway().key
    for line in sys.stdin.buffer:
        reply = {}
        conn = http.client.HTTPSConnection(HOST, timeout=4)
        try:
            b = json.loads(line)
            if learning:
                if b["op"]!="observe35" or len(line)>7400:raise ValueError()
            elif (
                b["op"] not in ("editorEvent","checkTake","checkSubmit","scan25","qianniu","channel38","dutyNew","dutyStop","dutyCheck","poll", "take", "submit", "confirmed", "uncertain", "found", "missing", "multiple", "unresolved")
                or len(line) > (7300 if b["op"] in ("scan25","channel38") else 1200 if b["op"]=="poll" else 600)
            ):
                raise ValueError()
            headers = {"X-Global-Staff":"1","Authorization":"Bearer "+key,"Content-Type":"application/json"}
            # A header keeps the strict legacy request schema and protocol version intact.
            build = b.pop("client_version", "")
            if b["op"] == "poll" and re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){2}", build):
                headers["X-Polaris-Client"] = build
            b.update(station=STATION, worker=VERSION)
            conn.request(
                "POST",
                "/api/polaris-agent/purchase",
                json.dumps(b,ensure_ascii=not (learning or b["op"]=="channel38")).encode(),
                headers,
            )
            res = conn.getresponse()
            if res.status == 200:
                reply = json.loads(res.read(1048576))
            elif res.status == 409:
                reply = {"conflict": True}
        except (OSError, http.client.HTTPException, KeyError, ValueError, TypeError):
            pass
        finally:
            conn.close()
        print(json.dumps(reply, ensure_ascii=True), flush=True)


class HealthWatch:
    """Reader produces failures, poll thread samples progress and drains alerts."""
    def __init__(self):
        self.block = None
        self.failures = collections.OrderedDict()
        self.cool = {}
        self.pending = collections.deque(maxlen=32)
        self.lock = threading.Lock()

    def observe(self, room, state):
        now = time.monotonic()
        if not 1 <= room <= 204 or state not in WATCH_STATES:
            self.block = None
        elif not self.block or self.block[:2] != (room, state):
            self.block = room, state, now
        elif now - self.block[2] >= 180:
            self.emit(room, state, state, now - self.block[2], 0)

    def outcome(self, task, code=None):
        key = (actual_room(task), task["id"])
        now = time.monotonic()
        count, start = self.failures.pop(key, (0, now))
        if code is None:
            return
        if len(self.failures) >= 256:
            self.failures.popitem(last=False)
        self.failures[key] = count+1, start
        if count+1 >= 2:
            self.emit(key[0], "failed", code, now-start, count+1)

    def emit(self, room, state, code, duration, failures):
        now = time.monotonic()
        key = room, state, code
        with self.lock:
            if now < self.cool.get(key, 0):
                return
            self.cool[key] = now+900
            self.pending.append(dict(room=room, state=state, code=code,
                                     duration_sec=int(duration), failures=failures,
                                     summary=watchdog_summary(state, code)))

    def peek(self):
        with self.lock:
            return self.pending[0] if self.pending else None

    def ack(self, event):
        with self.lock:
            if self.pending and self.pending[0] is event:
                self.pending.popleft()


class Outbox:
    def __init__(self, folder):
        self.health = HealthWatch()
        self.watch_enabled = False
        self.folder = folder
        self.proc = subprocess.Popen(
            [sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()), "--wire"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self.lock = threading.Lock()
        self.state_lock = threading.Lock()
        self.epoch = 0
        self.next = None
        self.schedule={}
        self.closed = threading.Event()
        self.learner=None
        self.upload=None
        try:
            from learning35 import Learner, Upload
            helper=subprocess.Popen([sys.executable,"-I","-B","-X","utf8",str(Path(__file__).resolve()),"--learn-wire"],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS)
            self.upload=Upload(self,helper)
            self.learner=Learner(self.upload.put)
        except (ImportError,OSError,RuntimeError) as exc:
            self.start_error=type(exc).__name__
        # scanner25 imports watch, permanently sealing the OCR process offline.
        # Both fixed relay processes must exist before that import.
        from scanner25 import Reporter
        self.report=Reporter()
        threading.Thread(target=self.loop, daemon=True).start()

    def telemetry(self):
        try:
            h=json.loads((self.folder/"health.json").read_text("utf-8-sig"))
        except (OSError,ValueError):h={}
        self.client_version = str(h.get("v", "")) if isinstance(h, dict) and h.get("armed") else ""
        def number(key):
            x=h.get(key,0) if isinstance(h,dict) else 0
            return x if type(x) is int and 0<=x<10**9 else 0
        return dict(v="0.35.3" if getattr(self,"ops353",False) else "0.35.2" if getattr(self,"ops352",False) else "0.35.1" if getattr(self,"ops351",False) else "0.35.0",age=number("secondsSinceRead"),pending=number("pending"),
                    restarts=number("restarts"),uptime=number("uptime"))

    def learning_state(self):
        u=self.upload
        if not u:return {"status":"unavailable","cause":getattr(self,"start_error","unknown")}
        return dict(status="stopped" if u.proc.poll() is not None else u.last_error or "ready",
                    pending=u.items.qsize(),accepted=u.accepted,dropped=u.dropped,errors=u.errors,
                    groups=len(self.learner.seen) if self.learner else 0)

    def call(self, action, task=None):
        with self.lock:
            data = {"op": action}
            if action=="poll":
                if getattr(self,"editor36",False):
                    data["editor36"]=True
                if getattr(self,"reminderCycle",False):
                    data["reminderCycle"]=True
                if getattr(self,"qianniuPrintReminder",False):
                    data["qianniuPrintReminder"]=True
                if getattr(self,"bagSilkscreenReminder",False):
                    data["bagSilkscreenReminder"]=True
                if getattr(self,"qianniu",False):
                    data["qianniu"]=True
                if getattr(self,"channel38",False):
                    data["channel38"]=True
                data.update(desk="unknown",current=0)
                if getattr(self,"cards29",False):
                    data["cards29"]=True
                    if getattr(self,"supplier30",False):
                        data["supplier30"]=True
                        if getattr(self,"ops31",False):
                            data["ops31"]=True
                            if getattr(self,"ops33",False):
                                data.update(ops33=True,health33=self.telemetry())
                                if self.client_version:
                                    data["client_version"] = self.client_version
                try:
                    path=self.folder/"progress.json"
                    if time.time()-path.stat().st_mtime<40:
                        pr=json.loads(path.read_text("utf-8-sig"))
                        phase=pr.get("phase","")
                        issue=pr.get("issue","")
                        if issue=="window_bounds":issue="layout"
                        status=issue if issue in {"locked","background","missing","minimized","restoring","multiple","scale","busy","title","layout","scroll","wecom_restore_failed","composer_not_visible","editor_clear_failed"} else (
                            "ready" if phase in ("listening","navigation_idle") else "input" if phase=="defer" else
                            "blocked" if phase in ("blocked","guarded") else "waiting")
                        data.update(desk=status,current=int(pr.get("target",0)))
                        if getattr(self,"layoutDiagnostics",False) and "health33" in data:
                            reason="tripped" if pr.get("composerTripped") else (
                                "window" if pr.get("issue") in ("window_bounds","minimized","wecom_restore_failed") else
                                "composer" if issue=="composer_not_visible" else "")
                            if reason:
                                data["health33"]["layout"]=dict(reason=reason,mask=pr.get("layoutMask",-1),
                                    failures=pr.get("composerFailures",0))
                        if phase=="standby" and status=="waiting":
                            status="standby" if issue else "ready"
                        self.health.observe(data["current"],status)
                    elif self.health.block:
                        self.health.observe(*self.health.block[:2])
                except (OSError,ValueError,AttributeError):pass
                event = self.health.peek() if self.watch_enabled else None
                if event:
                    data["watchdog"] = event
            elif action.startswith("duty") or action in ("scan25","channel38","qianniu"):
                data.update(task)
            elif task:
                data.update({k: task[k] for k in ["id", "room", "tag"]})
                if action=="editorEvent":
                    data.update({k:task[k] for k in ("eventId","kind","phase","since","attempt")})
                elif action in ("checkTake","take","missing","multiple","unresolved") and task.get("_retry"):
                    data["attempt"]=task["_retry"]["attempt"]
            self.proc.stdin.write(json.dumps(data).encode() + b"\n")
            self.proc.stdin.flush()
            reply = json.loads(self.proc.stdout.readline(1048577))
            if action=="poll":
                self.watch_enabled = reply.get("watchdogAck") is True
                if event and self.watch_enabled:
                    self.health.ack(event)
            return reply

    def _invalidate_next(self):
        lock = getattr(self, "state_lock", None)
        if lock is not None:
            with lock:
                self.epoch = getattr(self, "epoch", 0) + 1
                self.next = None
        else:
            self.epoch = getattr(self, "epoch", 0) + 1
            self.next = None

    def _set_next(self, seen_epoch, value):
        lock = getattr(self, "state_lock", None)
        if lock is not None:
            with lock:
                if getattr(self, "epoch", 0) == seen_epoch:
                    self.next = value
                    return True
                return False
        if getattr(self, "epoch", 0) == seen_epoch:
            self.next = value
            return True
        return False

    def poll_interval(self, reply=None):
        if reply and (reply.get("job") or reply.get("hasPending") or reply.get("editorRetry")):
            return 2
        if self.next is not None:
            return 2
        if hasattr(self, "folder") and any(self.folder.glob("receipt22-*.json")):
            return 2
        return 4

    def loop(self):
        while not self.closed.is_set():
            result = "offline"
            reply = None
            lock = getattr(self, "state_lock", None)
            if lock is not None:
                with lock:
                    seen_epoch = getattr(self, "epoch", 0)
            else:
                seen_epoch = getattr(self, "epoch", 0)
            try:
                for f in self.folder.glob("receipt22-*.json"):
                    ack = json.loads(f.read_text("utf8"))
                    answer = self.call("confirmed", ack)
                    if answer.get("ok"):
                        f.unlink(missing_ok=True)
                batch=self.report.batch()
                if batch and not getattr(self,"ops351",False):
                    batch["scan"]={k:v for k,v in batch["scan"].items() if k!="nav"}
                if batch and self.call("scan25",batch).get("ok"):
                    self.report.ack(batch)
                reply = self.call("poll")
                enabled=getattr(self,"editor36",False)
                self.editor36=reply.get("editor36") is True
                self.qianniuPrintReminder=reply.get("qianniuPrintReminder") is True
                self.bagSilkscreenReminder=reply.get("bagSilkscreenReminder") is True
                self.reminderCycle=reply.get("reminderCycle") is True
                negotiated = getattr(self, "qianniu", False)
                self.qianniu = reply.get("qianniu") is True
                if negotiated and self.qianniu:
                    try:
                        try:
                            from reception import flush
                        except ImportError:
                            from desktop.qianniu.reception import flush
                        flush(self.folder, self.call)
                    except Exception:
                        # A damaged local outbox must never stop WeCom.
                        pass
                self.channel38=reply.get("channel38") is True
                self.layoutDiagnostics=reply.get("layoutDiagnostics") is True
                self.ops353=reply.get("ops353") is True
                self.ops352=reply.get("ops352") is True
                self.ops351=reply.get("ops351") is True
                self.ops33=reply.get("ops33") is True
                self.ops31=reply.get("ops31") is True
                self.supplier30=reply.get("supplier30") is True
                self.cards29=reply.get("cards29") is True
                self.schedule=dict(reply.get("duty",{}),read=time.monotonic())
                job = reply.get("job") if enabled and self.editor36 else None
                if job and reply.get("editorRetry"):
                    job["_retry"]=reply["editorRetry"]
                self._set_next(seen_epoch, (time.monotonic(), from_queue(job)) if job else None)
                result = (
                    "waiting"
                    if job
                    else "online"
                    if reply.get("ok")
                    else reply.get("reason", "offline")
                )
            except (OSError, KeyError, ValueError, TypeError):
                self._set_next(seen_epoch, None)
            try:
                tmp = self.folder / "purchase22.tmp"
                tmp.write_text(
                    json.dumps(
                        dict(
                            learning=self.learning_state(),version=VERSION,duty=bool(self.schedule.get("active")),
                            at=int(time.time()),
                            state=result,
                            room=actual_room(self.next[1]) if self.next else 0,
                        )
                    ),
                    encoding="utf8",
                )
                tmp.replace(self.folder / "purchase22.json")
            except OSError:
                pass
            if self.proc.poll() is not None:
                return
            self.closed.wait(self.poll_interval(reply if isinstance(reply, dict) else None))

    def current(self):
        pair = self.next
        if pair and time.monotonic() - pair[0] < 12:
            return pair[1]

    def editor_event(self, task, kind, phase):
        import secrets
        retry=task.get("_retry",{})
        event=dict(task,eventId=secrets.token_hex(16),kind=kind,phase=phase,
                   since=retry.get("since",int(time.time())),attempt=retry.get("attempt",0))
        if kind!="healed":
            self._invalidate_next()
        try:
            return self.call("editorEvent",event).get("ok") is True
        except (OSError,ValueError):
            return False

    def grant(self, task, op):
        self._invalidate_next()
        try:
            if op in ("take","submit"):
                if not self.editor36 or not self.call("check"+op.title(),task).get("ok"):
                    return False
            return self.call(op, task).get("ok") is True
        except (OSError, ValueError):
            return False

    def received(self, task):
        self.health.outcome(task)
        path = self.folder / ("receipt22-" + task["id"] + ".json")
        tmp = path.with_suffix(".part")
        tmp.write_text(json.dumps({k: task[k] for k in ("room", "id", "tag")}), encoding="utf8")
        tmp.replace(path)

    def close(self):
        self.closed.set()
        self.proc.terminate()
        if self.upload:self.upload.proc.terminate()


if __name__ == "__main__":
    if sys.argv[1:] in (["--wire"],["--learn-wire"]):
        wire(sys.argv[1]=="--learn-wire")
        sys.exit(0)
    from preview_link import connect

    folder = Path(os.environ["PROGRAMDATA"]) / "Polaris-B/Lab19/run"
    relay = connect()
    # Start the fixed relays before loading scanner25, which seals OCR offline.
    kb = Sync(folder)
    notices = Outbox(folder)

import flow21
from flow19 import ReplyRooms
from flow18 import serve, Registry, adaptive
from contract22 import TARGETS
from inspect02 import inspect,single,composer,Box
from scanner25 import Finder,PROBE,query_for,member_panel,unread_row,idle_center
from contract22 import group_name


class HeaderReader:
    """Retry the complete header only when the detector failed on the title band."""
    def __init__(self, reader):
        self.reader=reader
        self.title=None
        self.status={}

    def __getattr__(self,key):
        return getattr(self.reader,key)

    def read(self,px,box,*,single_line=False):
        spans=self.reader.read(px,box,single_line=single_line)
        if box!=self.title or single_line:
            return spans
        def stats(a):
            return [dict(size=len(s.text),score=round(float(s.score),3),
                         room=TARGETS.index(s.text)+1 if s.text in TARGETS else 0) for s in a[:4]]
        self.status={"detected":stats(spans)}
        if len(spans)>1 or len(spans)==1 and spans[0].score>=.93:
            return spans
        # Never cut the title at the expected name length. Require two high
        # confidence readings of the whole band with no suffix, plus agreement
        # with any previous detection. Unknown groups stay unbound.
        other=self.reader.read(px,box,single_line=True)
        self.status["line"]=stats(other)
        if len(other)!=1 or other[0].score<.97 or other[0].text not in TARGETS:
            return spans
        if spans and spans[0].text!=other[0].text:
            return spans
        import cv2
        from inspect02 import Box
        tile=cv2.copyMakeBorder(box.crop(px),4,4,6,6,cv2.BORDER_REPLICATE)
        extra=self.reader.read(tile,Box(0,0,tile.shape[1],tile.shape[0]))
        self.status["padded"]=stats(extra)
        if len(extra)==1 and extra[0].text==other[0].text and extra[0].score>=.97:
            return other
        return spans


class NoGeneration:
    """Only use the local timeline. Never generate an answer from a question."""
    def __init__(self):
        self.jobs={}
        self.info={}
    def step(self,*args):
        return "",{}


class DutyWatch:
    def __init__(self,channel):
        self.channel=channel
        self.window=""
        self.visited={}
        self.candidate={}
        self.last_move=0.
        self.last_signal={}

    def send(self,op,g,anchor):
        now=time.monotonic()
        key=(g,op,anchor)
        if now-self.last_signal.get(key,-60)<8:
            return
        self.last_signal={k:v for k,v in self.last_signal.items() if now-v<60}
        self.last_signal[key]=now
        try:return self.channel.call(op,dict(window=self.window,room=g,anchor=anchor)).get("ok") is True
        except (OSError,ValueError):pass

    def observe(self,app,v,out,task):
        s=getattr(self.channel,"schedule",{}) or {}
        now=time.monotonic()
        key=s.get("window","") if now-s.get("read",0)<15 else ""
        if self.window!=key:
            self.window=key
            self.visited.clear()
            self.candidate.clear()
            self.last_signal.clear()
        if not key:return False
        g=v["group"]
        rooms=s["rooms"]
        info=s["rows"].get(str(g),{})
        allowed=False
        if v["readState"]=="checking":return False
        if g<=3 and g in rooms:
            rows=app.readers[g].items
            recent=app.finder and app.finder.fresh_badge(TARGETS[g-1])
            # Idle rooms no longer get synthetic visits every minute. A fresh badge
            # can bridge the idle gap, but never replaces the append/identity proof.
            baseline=(g not in self.visited or now-self.visited[g]>150) and not recent
            self.visited[g]=now
            store=app.history.stores[g-1]
            anchor=""
            if rows:
                from advice import staff_key
                row=rows[-1]
                msg=row.message
                who=staff_key(msg.sender_name or "")
                # The server sends one global staff list. Fall back to the
                # legacy per-room projection when talking to an older server.
                if "globalStaff" in s:names=s["globalStaff"]
                else:names=[*store.staff,*s.get("staff",{}).get(str(g),[])]
                staff={staff_key(x) for x in names}
                text=(msg.text or "").strip()
                if (msg.direction=="INBOUND" and msg.kind=="TEXT" and text and who
                        and row.source=="label" and row.score>=.88 and who not in staff
                        and msg.status not in ("OCR_PARTIAL","SKU_UNCERTAIN")
                        and not v.get("hold") and not v.get("possible") and not v.get("badgeCheck")
                        and not out["visible"].get("noDir") and v["readState"] not in ("gap","shift","reframe")):
                    ctx=store.data["groups"][str(g)]
                    anchor=store.tag("duty24",g,ctx["total"],store.signature(g,row))
            pending=info.get("anchor")
            active=info.get("state") in ("等待人工","待内部回读","待回群复核","待原群回读")
            if v.get("fresh"):
                self.candidate.pop(g,None)
                if not baseline and anchor and not info.get("alertRef") and v["readState"]=="append" and not v.get("resumeFresh"):
                    self.candidate[g]=anchor
            if active and pending and pending!=anchor and (v.get("fresh") or v["readState"] not in ("reframe","base")):
                self.send("dutyStop",g,pending)
            if not v.get("fresh") and anchor:
                if self.candidate.get(g)==anchor and anchor!=pending and not (active and pending):
                    # A completed night also gets an OK. Never pin the reader to
                    # an already served room while waiting for an unchanged row.
                    if self.send("dutyNew",g,anchor):
                        self.candidate.pop(g,None)
                if pending==anchor:
                    self.candidate.pop(g,None)
                    if info.get("state") in ("等待人工","待回群复核") and s["now"]>=info["due"]:
                        self.send("dutyCheck",g,anchor)
                    if task and task.get("duty"):
                        allowed=(info.get("state")=="待原群回读" and task["duty"]["anchor"]==anchor
                                 and task["duty"]["window"]==key and task["room"]==g)
            elif not v.get("fresh"):
                self.candidate.pop(g,None)
        if getattr(app,"finder",None) is not None:return allowed
        if task is not None or v.get("fresh") or g in self.candidate:
            return allowed
        # Legacy standalone readers have neither a discovery queue nor a sweep.
        # Only deadlines and an observed unread can initiate navigation.
        others=[i for i in rooms if i!=g]
        due=Finder.deadlines(dict(s,active=bool(key)))
        dest=next((i for i in others if i in due),None)
        if not dest and v.get("unread") in others:dest=v["unread"]
        if dest and now-self.last_move>=2:
            self.last_move=now
            v["dest"]=dest
        return allowed


class ChannelWatch:
    """Detect confirmed global-staff @-mentions and forward to server channel38 gateway.

    Never specifies policy or channel (server assigns external_admin after authoritative
    staff check). Ignores outbound/self messages, quotes, and duplicate observations.
    """
    QUOTES = ("「", "」", "“", "”", '"', "引用", "转发", "回复@", ">")
    DEFAULT_BOT_NAMES = ("北极星", "北极星AI")
    DEDUPE_WINDOW_SEC = 60
    EMIT_RETRY_COOLDOWN_SEC = 30

    def __init__(self, channel, diag_path=None):
        self.channel = channel
        self._diag_path = diag_path
        self.visited = {}
        self.baseline_tokens = {}
        self.candidate = {}
        self.dyn_sessions = {}
        self.sent_order = collections.deque()
        self.sent_tokens = set()
        self.seen_tokens = self.sent_tokens
        self.recent_content = {}
        self.failed_until = {}
        self.last_diag = {}

    @classmethod
    def _clean_bot_names(cls, bot_names=None):
        names = [n.strip() for n in (bot_names or cls.DEFAULT_BOT_NAMES) if isinstance(n, str) and n.strip()]
        if not names:
            names = list(cls.DEFAULT_BOT_NAMES)
        names.sort(key=len, reverse=True)
        return names

    @classmethod
    def matches_mention(cls, text, bot_names=None):
        if not isinstance(text, str):
            return False
        raw = text.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not raw or any(q in raw for q in cls.QUOTES):
            return False
        names = cls._clean_bot_names(bot_names)
        alias_group = "|".join(re.escape(n) for n in names)
        for bot in names:
            bot_pat = rf"{re.escape(bot)}(?:\s*[（(]\s*(?:{alias_group})\s*[)）])?"
            if re.match(rf"^[@＠]\s*{bot_pat}(?:[\u2005\u2006\u00a0\s,，。!！?？:：、]+|$)", raw, re.IGNORECASE):
                return True
            if re.match(rf"^[@＠]{bot_pat}(?=\S)", raw, re.IGNORECASE):
                return True
            if re.search(
                rf"(?:(?<=^)|(?<=[\s,，。!！?？:：、]))[@＠]\s*{bot_pat}(?=$|[\u2005\u2006\u00a0\s,，。!！?？:：、])",
                raw,
                re.IGNORECASE,
            ):
                return True
        return False

    @staticmethod
    def trim_text(text, max_chars=2100, max_bytes=6200):
        s = (text or "").strip()[:max_chars]
        while len(s.encode("utf-8")) > max_bytes and len(s) > 1:
            s = s[:-1]
        return s

    def _remember(self, token):
        if not token or token in self.seen_tokens:
            return
        self.seen_tokens.add(token)
        self.sent_order.append(token)
        while len(self.sent_order) > 256:
            old = self.sent_order.popleft()
            self.seen_tokens.discard(old)

    def _content_key(self, room, sender, text):
        from advice import staff_key
        norm_text = re.sub(r"\s+", " ", (text or "").strip())
        digest = hashlib.sha256(norm_text.encode("utf-8")).hexdigest()[:24]
        return (room, staff_key(sender), digest)

    def _is_recent_content(self, room, sender, text, now):
        self.recent_content = {k: ts for k, ts in self.recent_content.items() if now - ts < self.DEDUPE_WINDOW_SEC}
        return self._content_key(room, sender, text) in self.recent_content

    def _remember_content(self, room, sender, text, now):
        self.recent_content = {k: ts for k, ts in self.recent_content.items() if now - ts < self.DEDUPE_WINDOW_SEC}
        self.recent_content[self._content_key(room, sender, text)] = now

    def _staff_names(self, s, g, app):
        if "globalStaff" in s:
            return s["globalStaff"]
        if g <= 3 and hasattr(app, "history"):
            return [*app.history.stores[g - 1].staff, *s.get("staff", {}).get(str(g), [])]
        policy = app.finder.catalog.get(g) if getattr(app, "finder", None) else None
        return policy[4] if policy and len(policy) > 4 else []

    def _bot_keys(self, bot_names):
        from advice import staff_key
        return {staff_key(n) for n in self._clean_bot_names(bot_names)}

    @staticmethod
    def _sender_is_bot(sender, bot_keys):
        from advice import staff_key
        who = staff_key(sender)
        if who in bot_keys:
            return True
        base = re.sub(r"\s*[（(][^()（）]{1,24}[)）]\s*$", "", sender).strip()
        return bool(base and staff_key(base) in bot_keys)

    def _inspect_row(self, row, staff_set, bot_names):
        from advice import staff_key
        info = {
            "direction": "",
            "sender": "",
            "score": 0.0,
            "staff_hit": False,
            "mention_hit": False,
            "reject_reason": "",
            "parsed": None,
        }
        if row is None:
            info["reject_reason"] = "no_rows"
            return info
        msg = row.message
        direction = str(getattr(msg, "direction", "") or "")
        kind = str(getattr(msg, "kind", "") or "")
        source = str(getattr(row, "source", "") or "")
        try:
            score = round(float(getattr(row, "score", 0.0) or 0.0), 3)
        except (TypeError, ValueError):
            score = 0.0
        status = str(getattr(msg, "status", "") or "")
        sender = (getattr(msg, "sender_name", "") or "").strip()
        text = (getattr(msg, "text", "") or "").strip()

        who = staff_key(sender) if sender else ""
        bot_keys = self._bot_keys(bot_names)
        is_bot = bool(sender) and (sender == "本机人工" or self._sender_is_bot(sender, bot_keys))
        staff_hit = bool(who and not is_bot and who in staff_set)
        mention_hit = self.matches_mention(text, bot_names)

        info.update(
            direction=direction,
            sender=sender[:40],
            score=score,
            staff_hit=staff_hit,
            mention_hit=mention_hit,
        )

        if direction != "INBOUND":
            info["reject_reason"] = "outbound" if direction == "OUTBOUND" else "non_inbound"
            return info
        if kind != "TEXT":
            info["reject_reason"] = "non_text"
            return info
        if source != "label":
            info["reject_reason"] = "non_label_source"
            return info
        if score < 0.88:
            info["reject_reason"] = "low_score"
            return info
        if status in ("OCR_PARTIAL", "SKU_UNCERTAIN"):
            info["reject_reason"] = "ocr_status"
            return info
        if not sender or not text:
            info["reject_reason"] = "empty_sender_or_text"
            return info
        if is_bot:
            info["reject_reason"] = "self_message"
            return info
        if not staff_hit:
            info["reject_reason"] = "not_staff"
            return info
        if not mention_hit:
            raw = text.replace("\r\n", "\n").replace("\r", "\n").strip()
            info["reject_reason"] = "quote_blocked" if any(q in raw for q in self.QUOTES) else "not_mention"
            return info
        info["parsed"] = (sender, self.trim_text(text))
        return info

    def _eligible_row(self, row, staff_set, bot_names):
        return self._inspect_row(row, staff_set, bot_names)["parsed"]

    def _diag_file(self):
        from pathlib import Path as _Path
        if self._diag_path is not None:
            return _Path(self._diag_path)
        folder = getattr(self.channel, "folder", None)
        if not folder:
            return None
        return _Path(folder) / "channel38.jsonl"

    def _log_diag(
        self,
        *,
        at,
        g,
        read_state,
        fresh,
        tail_token,
        info,
        reject_reason,
        emit_ok=None,
        event="reject",
    ):
        # Anti-spam: do not repeat identical (tail_token, event, reject_reason, emit_ok)
        # across consecutive idle frames for the same room.
        key = (tail_token or "", event, reject_reason or "", emit_ok)
        if self.last_diag.get(g) == key:
            return
        self.last_diag[g] = key

        path = self._diag_file()
        if path is None:
            return
        import json as _json
        entry = {
            "at": int(at),
            "g": int(g),
            "event": str(event),
            "readState": str(read_state or ""),
            "fresh": int(fresh or 0),
            "tail_token": str(tail_token or ""),
            "direction": str(info.get("direction") or ""),
            "sender": str(info.get("sender") or "")[:40],
            "score": round(float(info.get("score") or 0.0), 3),
            "staff_hit": bool(info.get("staff_hit")),
            "mention_hit": bool(info.get("mention_hit")),
            "reject_reason": str(reject_reason or ""),
            "emit_ok": emit_ok,
        }
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fp:
                fp.write(_json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            pass

    @staticmethod
    def _tail_token(store, g, row):
        if row is None:
            return ""
        ctx = (store.data.get("groups") or {}).get(str(g), {})
        return store.tag("channel38", g, ctx.get("total", 0), store.signature(g, row))

    def _emit_detail(self, room, group, revision, token, sender, text, now_ts, now_mono=None):
        if token in self.seen_tokens:
            return False, "duplicate_token"
        mono = time.monotonic() if now_mono is None else now_mono
        self.failed_until = {k: v for k, v in self.failed_until.items() if v > mono}
        payload = {
            "room": room,
            "group": group,
            "revision": revision,
            "token": token,
            "sender": sender[:80],
            "text": text,
            "at": int(now_ts),
        }
        try:
            res = self.channel.call("channel38", payload)
            if isinstance(res, dict) and res.get("ok"):
                self._remember(token)
                self._remember_content(room, sender, text, mono)
                self.failed_until.pop(token, None)
                return True, ""
            self.failed_until[token] = mono + self.EMIT_RETRY_COOLDOWN_SEC
            return False, "http_error"
        except OSError:
            self.failed_until[token] = mono + self.EMIT_RETRY_COOLDOWN_SEC
            return False, "os_error"
        except ValueError:
            self.failed_until[token] = mono + self.EMIT_RETRY_COOLDOWN_SEC
            return False, "value_error"

    def _emit(self, room, group, revision, token, sender, text, now_ts):
        ok, _ = self._emit_detail(room, group, revision, token, sender, text, now_ts)
        return ok

    def observe_test_room(self, app, v, out, task):
        s = getattr(self.channel, "schedule", {}) or {}
        now = time.monotonic()
        now_ts = int(s.get("now") or time.time())
        if now - s.get("read", 0) >= 18 or not s.get("monitor"):
            return False
        ch = s.get("channel38") or {}
        g = v["group"]
        if not ch.get("enabled") or g not in ch.get("rooms", []) or g not in (1, 2, 3):
            self.candidate.pop(g, None)
            return False
        read_state = str(v.get("readState") or "")
        fresh = int(v.get("fresh") or 0)
        if read_state == "checking":
            return False

        from advice import staff_key
        rows = app.readers[g].items
        row = rows[-1] if rows else None
        store = app.history.stores[g - 1]
        tail_token = self._tail_token(store, g, row)
        staff_set = {staff_key(n) for n in self._staff_names(s, g, app)}
        bot_names = ch.get("botNames") or list(self.DEFAULT_BOT_NAMES)
        info = self._inspect_row(row, staff_set, bot_names)

        block_reason = ""
        if v.get("hold"):
            block_reason = "hold"
        elif v.get("possible"):
            block_reason = "possible"
        elif v.get("badgeCheck"):
            block_reason = "badge_check"
        elif out["visible"].get("noDir"):
            block_reason = "no_dir"
        elif read_state in ("shift", "reframe"):
            block_reason = f"read_state_{read_state}"
        if block_reason:
            self.candidate.pop(g, None)
            self._log_diag(
                at=now_ts,
                g=g,
                read_state=read_state,
                fresh=fresh,
                tail_token=tail_token,
                info=info,
                reject_reason=block_reason,
            )
            return False

        recent = bool(app.finder and app.finder.fresh_channel_badge(TARGETS[g - 1]))
        self.visited[g] = now

        if g not in self.baseline_tokens:
            if not recent:
                self.baseline_tokens[g] = tail_token
                self.candidate.pop(g, None)
                self._log_diag(
                    at=now_ts,
                    g=g,
                    read_state=read_state,
                    fresh=fresh,
                    tail_token=tail_token,
                    info=info,
                    reject_reason="baseline",
                )
                return False
            self.baseline_tokens[g] = ""

        if v.get("resumeFresh"):
            if tail_token:
                self._remember(tail_token)
            self.candidate.pop(g, None)
            self._log_diag(
                at=now_ts,
                g=g,
                read_state=read_state,
                fresh=fresh,
                tail_token=tail_token,
                info=info,
                reject_reason="resume_fresh",
            )
            return False

        if not row or not tail_token:
            self.candidate.pop(g, None)
            self._log_diag(
                at=now_ts,
                g=g,
                read_state=read_state,
                fresh=fresh,
                tail_token=tail_token,
                info=info,
                reject_reason="no_rows",
            )
            return False

        if self.baseline_tokens.get(g) and tail_token == self.baseline_tokens[g]:
            self.candidate.pop(g, None)
            self._log_diag(
                at=now_ts,
                g=g,
                read_state=read_state,
                fresh=fresh,
                tail_token=tail_token,
                info=info,
                reject_reason="baseline",
            )
            return False

        if tail_token in self.seen_tokens:
            self.candidate.pop(g, None)
            self._log_diag(
                at=now_ts,
                g=g,
                read_state=read_state,
                fresh=fresh,
                tail_token=tail_token,
                info=info,
                reject_reason="duplicate_token",
            )
            return False

        if info["parsed"] is None:
            self.candidate.pop(g, None)
            self._log_diag(
                at=now_ts,
                g=g,
                read_state=read_state,
                fresh=fresh,
                tail_token=tail_token,
                info=info,
                reject_reason=info["reject_reason"] or "ineligible",
            )
            return False

        sender, text = info["parsed"]
        if self._is_recent_content(g, sender, text, now):
            self.candidate.pop(g, None)
            self._log_diag(
                at=now_ts,
                g=g,
                read_state=read_state,
                fresh=fresh,
                tail_token=tail_token,
                info=info,
                reject_reason="duplicate_recent",
            )
            return False

        if now < self.failed_until.get(tail_token, 0):
            self.candidate.pop(g, None)
            self._log_diag(
                at=now_ts,
                g=g,
                read_state=read_state,
                fresh=fresh,
                tail_token=tail_token,
                info=info,
                reject_reason="emit_cooldown",
            )
            return False

        current = (tail_token, sender, text)
        # Never emit on a gap or fresh transition frame directly; buffer as a
        # 2-frame debounce candidate and confirm on the next stable frame.
        if read_state == "gap" or fresh:
            self.candidate[g] = current
            self._log_diag(
                at=now_ts,
                g=g,
                read_state=read_state,
                fresh=fresh,
                tail_token=tail_token,
                info=info,
                reject_reason="",
                emit_ok=None,
                event="candidate",
            )
            return False

        cand = self.candidate.get(g)
        if cand and cand[0] == tail_token:
            if task is not None:
                self._log_diag(
                    at=now_ts,
                    g=g,
                    read_state=read_state,
                    fresh=fresh,
                    tail_token=tail_token,
                    info=info,
                    reject_reason="task_busy",
                )
                return False
            self.candidate.pop(g, None)
            ok, err_kind = self._emit_detail(g, TARGETS[g - 1], 0, cand[0], cand[1], cand[2], now_ts, now)
            self._log_diag(
                at=now_ts,
                g=g,
                read_state=read_state,
                fresh=fresh,
                tail_token=tail_token,
                info=info,
                reject_reason="" if ok else err_kind,
                emit_ok=ok,
                event="emit",
            )
            return ok

        # First stable frame observing a strictly unseen non-baseline tail bubble
        # (including recovery after a gap/held frame or a fresh unread badge).
        self.candidate[g] = current
        self._log_diag(
            at=now_ts,
            g=g,
            read_state=read_state,
            fresh=fresh,
            tail_token=tail_token,
            info=info,
            reject_reason="",
            emit_ok=None,
            event="candidate",
        )
        return False

    def observe_dynamic_room(self, app, v, out, task):
        s = getattr(self.channel, "schedule", {}) or {}
        now = time.monotonic()
        now_ts = int(s.get("now") or time.time())
        if now - s.get("read", 0) >= 18 or not s.get("monitor"):
            return False
        ch = s.get("channel38") or {}
        g = v["group"]
        f = getattr(app, "finder", None)
        policy = f.catalog.get(g) if f else None
        if (
            not ch.get("enabled")
            or g not in ch.get("rooms", [])
            or not policy
            or policy[1] != "客户群"
            or not policy[3]
            or not out.get("proved25")
            or out.get("uncertain25")
        ):
            self.dyn_sessions.pop(g, None)
            return False

        from advice import staff_key
        rows = out.get("items25") or []
        def row_key(row):
            m = row.message
            return hashlib.sha256(repr([m.direction, m.kind, m.text or "", staff_key(m.sender_name or "")]).encode()).hexdigest()[:24]
        tail = [row_key(r) for r in rows][-10:]
        epoch = (policy[0], policy[2], ch.get("revision", 0))
        sess = self.dyn_sessions.get(g)
        recent = bool(f.fresh_channel_badge(policy[0]))
        if not sess or sess["epoch"] != epoch:
            sess = self.dyn_sessions[g] = {
                "epoch": epoch,
                "previous": [] if recent else tail,
                "candidate": None,
                "seq": 0,
            }
            if not recent:
                return False
        if sess["candidate"] != tail:
            sess["candidate"] = tail
            return False
        prev = sess["previous"]
        if prev == tail:
            return False
        sess["previous"] = tail
        if not tail:
            return False
        overlap = next((n for n in range(min(len(prev), len(tail)), 0, -1) if prev[-n:] == tail[:n]), 0)
        if prev and (not overlap or overlap >= len(tail)):
            return False
        sess["seq"] += 1
        row = rows[-1]
        staff_set = {staff_key(n) for n in self._staff_names(s, g, app)}
        bot_names = ch.get("botNames") or list(self.DEFAULT_BOT_NAMES)
        info = self._inspect_row(row, staff_set, bot_names)
        token = hashlib.sha256(f"ch38:{g}:{policy[0]}:{policy[2]}:{tail[-1]}:{sess['seq']}".encode()).hexdigest()[:32]
        if info["parsed"] is None:
            self._log_diag(
                at=now_ts,
                g=g,
                read_state=str(v.get("readState") or "dynamic"),
                fresh=1,
                tail_token=token,
                info=info,
                reject_reason=info["reject_reason"] or "ineligible",
            )
            return False
        sender, text = info["parsed"]
        if task is not None:
            self._log_diag(
                at=now_ts,
                g=g,
                read_state=str(v.get("readState") or "dynamic"),
                fresh=1,
                tail_token=token,
                info=info,
                reject_reason="task_busy",
            )
            return False
        if self._is_recent_content(g, sender, text, now):
            self._log_diag(
                at=now_ts,
                g=g,
                read_state=str(v.get("readState") or "dynamic"),
                fresh=1,
                tail_token=token,
                info=info,
                reject_reason="duplicate_recent",
            )
            return False
        ok, err_kind = self._emit_detail(g, policy[0], policy[2], token, sender, text, now_ts, now)
        self._log_diag(
            at=now_ts,
            g=g,
            read_state=str(v.get("readState") or "dynamic"),
            fresh=1,
            tail_token=token,
            info=info,
            reject_reason="" if ok else err_kind,
            emit_ok=ok,
            event="emit",
        )
        return ok


def _norm_lines(text):
    return [part.strip() for part in (text or "").replace("\r\n", "\n").split("\n") if part.strip()]


def history_risk(rows, stamps, since, now, text, incomplete, *, line_matcher=None, failed_checker=None):
    # Only a centered, unambiguous time marker preceding the fault can prove coverage.
    # Match outbound bubbles line-by-line without red failure icons; ignore unrelated outbound bubbles.
    import datetime
    import re
    if incomplete or not rows or not 0 <= now-since <= 600:
        return "history_gap"
    day=datetime.datetime.fromtimestamp(now)
    anchor=None
    for label,bottom in stamps:
        if re.fullmatch(r"(?:[01]?\d|2[0-3]):[0-5]\d",label):
            h,m=map(int,label.split(":"))
            at=day.replace(hour=h,minute=m,second=0,microsecond=0).timestamp()
            if 0 <= since-at <= 3600:
                anchor=bottom if anchor is None else min(anchor,bottom)
    if anchor is None or not any(x.box.top>=anchor for x in rows):
        return "history_gap"
    expected_lines=_norm_lines(text)
    for msg in rows:
        if msg.box.bottom<=anchor:
            continue
        if msg.direction=="OUTBOUND":
            if msg.kind!="TEXT":
                continue
            failed=bool(failed_checker(msg)) if failed_checker is not None else bool(getattr(msg,"failed",False))
            if failed:
                continue
            matched=bool(line_matcher(msg)) if line_matcher is not None else False
            if not matched:
                matched=bool(expected_lines) and _norm_lines(msg.text)==expected_lines
            if matched:
                return "confirmed"
            continue
        if msg.direction!="INBOUND":
            return "history_gap"
    return ""


class PurchaseRooms(flow21.KnowledgeRooms):
    def __init__(self, *args, channel=None):
        super().__init__(*args)
        self.ocr=HeaderReader(self.ocr)
        for reader in self.readers.values():
            reader.ocr=self.ocr
        self.registry=Registry(TARGETS,(1,2,3,4))
        self.readers[4]=adaptive.Adaptive(self.ocr,self.registry)
        self.search_state={}
        self.heals={}
        self.editor_room=None
        self.editor_candidate=None
        self.checked=None
        self.outbox = channel or notices
        self.watch=DutyWatch(self.outbox)
        self.channel_watch=ChannelWatch(self.outbox)
        self.finder=Finder(self.outbox) if hasattr(self.outbox,"report") else None
        self.preview=NoGeneration()
        self.purchase = None
        self.offer = None
        self.stage = ""

    def page25(self,frame,g,d):
        f=self.finder
        if f is None or not f.can_page():return {"state":"busy"}
        geo=self.guard(frame,g)
        if geo is None or composer(frame.pixels,geo,self.ocr,"")[0]!="empty":return {"state":"changed"}
        f.page=d
        f.next_read=0
        try:
            f.scan(frame.pixels,geo,self.ocr)
            if not f.can_page():return {"state":"busy"}
            if d==0:f.begin_sweep()
            return dict(state="page",finger=f.last_side,unread=int(any(
                i!=g and not f.blocked(f.names[i],time.monotonic()) for i in f.hints if i in f.names)))
        finally:f.page=0

    def guard(self,frame,g):
        if g<=4:return super().guard(frame,g)
        f=self.finder
        geo,mask=adaptive.locate(frame.pixels)
        if not geo or mask!=15 or frame.dpi!=96 or not f or not f.sync():return None
        if g not in f.names or not single(self.ocr,frame.pixels,geo.title,f.names[g]):return None
        return geo if member_panel(frame.pixels,geo,self.ocr) else None

    FAULT_CODES={
        1:("wecom_restore_failed","restore"),
        2:("composer_not_visible","restore"),
        3:("editor_clear_failed","sample"),
        4:("ambiguous","V"),
    }

    def report_fault(self,g,code):
        if code in (5, 6):
            # The polling slot may already contain another job. Only unwind our offer.
            task = self.purchase
            if not task or actual_room(task) != g or self.stage not in ("D", "checked", "granting", "V"):
                return {"state": "idle"}
            self.editor_candidate = self.offer = self.purchase = None
            self.stage = ""
            reason = getattr(self, "send_error", None) or "send_failed"
            self.outbox.health.outcome(task, reason)
            # Code 5 means ClearOwnDraft verified a blank editor after abort.
            kind = reason if code == 5 else "editor_clear_failed"
            ok = self.outbox.editor_event(task, kind, "E")
            return {"state": "reported" if ok else "deferred"}
        kind,phase=self.FAULT_CODES.get(code,("editor_busy","sample"))
        task=self.purchase if code==4 else self.outbox.current()
        if (not task or not getattr(self.outbox,"editor36",False) or
                actual_room(task)!=g or task.get("kind")=="群定位" or task.get("duty")):
            return {"state":"idle"}
        if code==4:
            self.outbox.health.outcome(task,"unconfirmed")
        self.outbox.editor_event(task,kind,phase)
        self.editor_candidate=self.offer=self.purchase=None
        self.stage=""
        return {"state":"reported","kind":kind}

    def editor_gate(self,frame,g,mode):
        if not hasattr(self,"heals"):
            self.heals={}
        if mode==5:
            task=self.purchase
            if task and self.stage=="D" and actual_room(task)==g:
                self.outbox.editor_event(task,"editor_busy","E")
                self.purchase=self.offer=None
                self.stage=""
            return {"state":"busy"}
        task=getattr(self,"editor_candidate",None)
        if task and (actual_room(task)!=g or self.outbox.current()!=task):
            task=None
        if not 1<=g<=204 or (mode!=2 and getattr(self,"editor_room",None)!=g and not task):
            return {"state":"revoked"}
        if mode==6:
            # A failed return from a bounce can itself leave a different room visible.
            # Charge the attempt locally, but require fresh title proof for task events.
            count,_=self.heals.get(g,(0,0))
            self.heals[g]=(0,time.monotonic()+60) if count else (1,0)
        geo=self.guard(frame,g)
        if not geo:
            return {"state":"revoked"}
        if mode==8:
            safe_room=1 if g==4 else 4
            hit=unread_row(frame,geo,self.ocr,TARGETS[safe_room-1],return_center=True)
            if hit:
                return dict(hit,state="bounce_click",dest=safe_room)
            return {"state":"no_bounce"}
        state,entry,_=composer(frame.pixels,geo,self.ocr,"")
        if mode in (1,4,6,7):
            kind="editor_clear_failed" if mode==6 else "composer_not_visible" if mode==7 else "editor_busy"
            if task:
                self.outbox.editor_event(task,kind,"E" if mode==4 else "sample")
            self.editor_candidate=self.editor_room=None
            return {"state":"busy"}
        if mode==2 and state=="empty":
            self.heals.pop(g,None)
            self.editor_room=None
            if task:
                self.outbox.editor_event(task,"healed","sample")
            return {"state":"restored"}
        if state=="size" or not entry:
            return {"state":"composer_not_visible","rescue":1,"dest":g}
        if mode!=0 or state not in ("draft","composer","button","ready"):
            return {"state":"busy"}
        query=""
        if g>4 and self.finder and g in self.finder.names:
            query=query_for(self.finder.names[g])
        return dict(state="editor",group=g,ticket=task["id"] if task else "",entry=frame.physical(entry),
                    title=frame.physical(geo.title),chat=frame.physical(geo.chat),query=query)

    def sample(self,frame,expected):
        gate,out=self.read_sample(frame,expected)
        task=self.outbox.current()
        g=gate.get("group",0)
        if not 1<=g<=204:
            return gate,out
        if gate["state"]=="pending":
            getattr(self,"heals",{}).pop(g,None)
            if not getattr(self,"editor_room",None) or self.editor_room==g:
                self.editor_room=None
                self.editor_candidate=task if task and actual_room(task)==g else None
        if gate["state"]!="busy":
            return gate,out
        if time.monotonic()<getattr(self,"heals",{}).get(g,(0,0))[1]:
            return gate,out
        self.editor_room=g
        self.editor_candidate=None
        if task and actual_room(task)==g and getattr(self.outbox,"editor36",False):
            self.editor_candidate=task
        probe=self.editor_gate(frame,g,0)
        if probe["state"]=="composer_not_visible" and self.navigation_target(task)!=g:
            return dict(state="navigation_idle",layoutMask=gate.get("layoutMask",-1)),None
        if probe["state"] in ("editor","composer_not_visible"):
            return dict(probe,layoutMask=gate.get("layoutMask",-1)),None
        return gate,out

    def task_route(self,task):
        """Recheck the current binding both before search and before offering a draft."""
        dest=actual_room(task)
        query=""
        for field,allowed in (("center31",self.internal_allowed),("supplier",self.supplier_allowed),
                              ("work_reminder",self.reminder_allowed),("channel_reply",self.channel_allowed)):
            if field not in task:continue
            if not allowed(task):return 0,""
            if dest>4:query=query_for(task[field]["group"])
        duty=task.get("duty")
        if duty and duty["room"]>4:
            if not self.finder or not self.finder.sync():return 0,""
            if self.finder.catalog.get(duty["room"],[])[:4]!=[duty["group"],"客户群",duty["revision"],True]:return 0,""
            if dest>4:query=query_for(duty["group"])
        return dest,query

    def needs_center(self,task):
        return (task.get("trial") and task.get("manual","flow")=="flow"
                and task["room"]!=4 and self.checked!=task["id"])

    def navigation_target(self,task):
        if not task:return 0
        dest,_=self.task_route(task)
        return 4 if dest and self.needs_center(task) else dest

    def navigate(self,frame,geo,mask,task):
        dest=self.navigation_target(task)
        if not dest:
            return (dict(state="scope" if task else "navigation_idle",layoutMask=mask),None)
        if dest>4:
            if not self.finder or not self.finder.sync() or dest not in self.finder.names:
                return dict(state="scope",layoutMask=mask),None
            name=self.finder.names[dest]
        else:name=TARGETS[dest-1]
        if single(self.ocr,frame.pixels,geo.title,name):
            if mask==15:return None  # normal reader rechecks title, composer and chat
            if task.get("kind")=="群定位":
                self.outbox.grant(task,"found")
                return dict(state="navigation_idle",layoutMask=mask),None
            return dict(state="composer_not_visible",group=dest,dest=dest,layoutMask=mask,
                        rescue=int(getattr(self.outbox,"editor36",False) and not task.get("duty"))),None
        if self.finder:
            self.finder.intent=None
            self.finder.pending_visit=None
        self.navigation_id=task["id"]
        return dict(state="navigate",dest=dest,query=query_for(name) if dest>4 else "",
                    title=frame.physical(geo.title),layoutMask=mask),None

    def read_sample(self,frame,expected):
        geo,mask=adaptive.locate_navigation(frame.pixels)
        self.ocr.title=geo.title if geo else None
        if frame.dpi!=96:return dict(state="scale",layoutMask=mask),None
        if not geo:return dict(state="layout",layoutMask=mask),None
        task=self.outbox.current()
        # A guarded editor bounce still needs its intermediate room observation.
        if mask!=15 or (task and (not expected or expected==actual_room(task))):
            route=self.navigate(frame,geo,mask,task)
            if route:return route
        if self.finder and self.finder.sync():
            f=self.finder
            try:f.scan(frame.pixels,geo,self.ocr)
            except (ValueError,IndexError,TypeError,AttributeError):pass
            spans=self.ocr.read(frame.pixels,geo.title)
            if len(spans)==1 and spans[0].score>=.93:
                name=spans[0].text
                if name not in TARGETS and group_name(name):
                    g=next((i for i,v in f.catalog.items() if v[0]==name),0)
                    if g:
                        self.unknown_since=0
                        gate,out=f.dynamic(frame,geo,self.ocr,g,expected)
                        return dict(gate,layoutMask=int(mask)),out
                    if member_panel(frame.pixels,geo,self.ocr):
                        f.report.event(name,"群成员")
        gate,out=super().sample(frame,expected)
        if hasattr(self.outbox,"folder") and time.monotonic()>=getattr(self,"next_title",0):
            self.next_title=time.monotonic()+8
            try:
                tmp=self.outbox.folder/"title23.tmp"
                tmp.write_text(json.dumps(dict(self.ocr.status,at=int(time.time()),w=frame.width,h=frame.height,
                    left=int(geo.title.left) if geo else 0,mask=int(mask),state=gate.get("state"),expected=expected)),encoding="utf8")
                tmp.replace(self.outbox.folder/"title23.json")
            except (OSError,TypeError):pass
        if gate.get("group")==4 and gate.get("state")=="pending" and hasattr(self.outbox,"folder") and not self.outbox.current():
            self.check_internal(frame)
        if (self.finder and geo and mask==15 and not expected and frame.dpi==96
                and gate.get("state")=="title" and out is None and self.finder.sync().get("monitor")):
            now=time.monotonic()
            self.unknown_since=getattr(self,"unknown_since",0) or now
            if (now-self.unknown_since>=30 and now>=getattr(self,"retry_center",0)
                    and (self.outbox.current() or self.finder.hints or
                         self.finder.deadlines(self.outbox.schedule))):
                self.retry_center=now+120
                hit=idle_center(frame,geo,self.ocr)
                if hit:
                    self.finder.record("return-center")
                    return dict(hit,layoutMask=int(mask)),None
        else:self.unknown_since=0
        return dict(gate,layoutMask=int(mask)),out

    def check_internal(self,frame):
        # Optional, read-only investigation of the last outbound internal card.
        # No task id, capability, click, draft, network request or chat text in the report.
        import flow19
        folder=self.outbox.folder
        path=folder/"check23.json"
        if not path.is_file() or time.monotonic()<getattr(self,"nextcheck",0):
            return
        self.nextcheck=time.monotonic()+10
        try:
            if path.stat().st_size>2048 or not 0<=time.time()-path.stat().st_mtime<=900:
                return
            task=json.loads(path.read_text("utf8"))
            if task.get("room")!=4: return
            from contract22 import render
            text=render(task)
            geo=self.guard(frame,4)
            if not geo:return
            px=frame.pixels
            rows,away,_,_=flow19.w.read_chat(px,self.ocr,geo.chat)
            info=dict(at=int(time.time()),ref=task["ref"],count=len(rows),away=bool(away))
            if rows and not away:
                msg=rows[-1].message
                box=msg.box
                info.update(direction=msg.direction,kind=msg.kind,width=int(box.width),height=int(box.bottom-box.top),
                            full=flow19.norm(msg.text or "")==flow19.norm(text))
                if msg.direction=="OUTBOUND" and msg.kind=="TEXT":
                    icon=px[box.top:box.bottom,max(geo.chat.left,box.left-52):box.left].astype("int16")
                    info["red"]=int(((icon[:,:,2]-icon[:,:,0]>55)&(icon[:,:,2]>188)).sum())
                    info["exact"]=bool(flow19.exact_lines(self.ocr,px,box,text,diag=info))
            if not away and not info.get("exact"):
                info["matched"]=0
                info["exact"]=bool(flow19.card_echo(self.ocr,px,geo,text,info))
            tmp=folder/"last23.tmp"
            tmp.write_text(json.dumps(info),encoding="utf8")
            tmp.replace(folder/"last23.json")
        except (ValueError,OSError,KeyError,TypeError,IndexError):
            return

    def search(self, frame, g, dest, op, panel):
        f=self.finder
        navigation=(g,dest)
        if g==0:
            task=self.outbox.current()
            if (not task or task["id"]!=getattr(self,"navigation_id",None)
                    or dest!=self.navigation_target(task) or frame.dpi!=96):
                return {"state":"revoked"}
        if f and (g>4 or dest>4):
            if not f.sync() or (g and g not in f.names) or g==dest:return {"state":"scope"}
            if dest==PROBE and self.outbox.current():
                return {"state":"not_group" if op=="Q" else "busy"}
            table=dict(f.names)
            if dest==PROBE and group_name(f.probe):table[PROBE]=f.probe
            if dest not in table or dest in f.catalog and f.catalog[dest][1]=="忽略":return {"state":"scope"}
            navigation=(g,dest,table,query_for(table[dest]) if dest>4 else table[dest])
        elif (g and g not in self.readers) or dest not in self.readers or g==dest:
            return {"state":"scope"}
        key=(g,dest)
        if op=="S":
            self.search_state={"owned":self.search_state.get("owned","")}
            if f and f.intent and f.intent[0]==dest and self.outbox.current():
                f.intent=None
                return {"state":"busy"}
            if g and f and f.start_visit(dest):
                self.search_state["observing"]=True
        if self.search_state.get("observing") and (self.outbox.current() or not f.sync().get("monitor")):
            f.pending_visit=None
            return {"state":"busy"}
        if op=="Q" and self.search_state.get("route")!=key:
            return {"state":"anchor"}
        answer=inspect(frame,self.ocr,op,3,self.search_state,panel,navigation)
        if g and f and f.pending_visit:
            state=answer["state"]
            if (op=="S" and state=="search_box" and dest!=PROBE and dest in f.hints
                    and frame.dpi==96 and f.sync().get("monitor") and
                    (dest in (1,2,3) or f.catalog.get(dest,[None,None])[1]=="客户群")):
                geo,mask=adaptive.locate(frame.pixels)
                hit=unread_row(frame,geo,self.ocr,f.names[dest]) if geo and mask==15 else None
                if self.outbox.current():
                    f.pending_visit=None
                    return {"state":"busy"}
                if hit:
                    f.pending_visit=(*f.pending_visit[:3],True)
                    f.record("direct",room=dest)
                    return dict(answer,**hit,dest=dest)
            if state not in ("result","search_box","clear_fixed","search_focus"):
                f.finish_visit(state if state in ("structure","query","name_count","no_match","no_section","title") else "changed")
        if f and dest>4 and (op=="Q" or answer["state"] not in ("search_box","search_focus")):
            f.record(op,room=dest,result=answer["state"])
        if op in ("S","F") and hasattr(self.outbox,"folder"):
            try:
                diag=dict(stage=op,state=answer["state"],at=int(time.time()),x=answer.get("x",0),
                          width=frame.width,group=g,room=dest)
                (self.outbox.folder/"search29.json").write_text(json.dumps(diag),"utf8")
            except (OSError,ValueError,TypeError):pass
        if op=="Q" and dest==PROBE:
            if answer["state"]=="result":
                f.proved(f.probe)
                return {"state":"registered"}
            return {"state":"not_group"}
        if op=="Q" and f and dest in f.catalog and answer["state"]!="result":
            f.report.event(f.names[dest],"定位",False,"定位待复核")
            f.cool[dest]=time.monotonic()+100
        if op=="F" and answer["state"]=="search_focus":
            self.search_state["route"]=key
            self.search_state["owned"]=navigation[3] if len(navigation)==4 else TARGETS[dest-1]
        if op=="Q" and answer["state"] in ("no_match","multiple","name_count","structure","no_section","incomplete","query"):
            # Report failures before touching the conversation or its composer.
            current=self.outbox.current()
            if current and actual_room(current)==dest and current["id"]==self.search_state.get("id"):
                self.outbox.grant(current,{"no_match":"missing","multiple":"multiple"}.get(answer["state"],"unresolved"))
        if op=="S":
            current=self.outbox.current()
            self.search_state["id"]=current["id"] if current else None
        answer["dest"]=dest
        return answer

    def commit(self, out):
        # The internal room never enters customer history, ERP or the model.
        if self.finder and self.finder.pending_visit:
            dest=self.finder.pending_visit[0]
            reason=("changed" if dest==PROBE else "title" if out["group"]!=dest
                    else "members" if dest>4 and not out.get("proved25") else "")
            self.finder.finish_visit(reason)
        if out["group"]>4:
            v,approved=self.finder.commit(out,self.outbox.current())
        elif out["group"]==4:
            v=dict(state="observed",group=4,readState="ready",fresh=0,hold=0)
        else:
            self.book.refresh()
            v = ReplyRooms.commit(self,out)
        self.offer = None
        self.purchase = None
        self.stage = ""
        for name in ("ticket", "reply"):
            v.pop(name, None)
        task = self.outbox.current()
        g=v["group"]
        if g>4 and hasattr(self,"channel_watch"):
            self.channel_watch.observe_dynamic_room(self,v,out,task)
        if g<=4:
            approved=self.watch.observe(self,v,out,task)
            if g<=3 and hasattr(self,"channel_watch"):
                self.channel_watch.observe_test_room(self,v,out,task)
            if self.finder and v.get("readState")!="checking":
                self.finder.visited_group(g,"有新文字" if v.get("fresh") else "已查看")
        if task is None:
            if self.finder and g not in self.watch.candidate and not (hasattr(self,"channel_watch") and g in self.channel_watch.candidate) and v["readState"]!="checking":
                self.finder.choose(v)
                if v.get("dest",0)>4:v["query"]=query_for(v["query"])
            return v
        if self.finder:self.finder.intent=None
        dest,query=self.task_route(task)
        if not dest:return v
        if query:v["query"]=query
        if v.get("dest") and g>4:return v
        g = v["group"]
        if task.get("kind")=="下班回复" and task["room"]==g and not approved:
            return v
        if task.get("kind")=="群定位":
            if task["room"]==g:
                self.outbox.grant(task,"found")
            else:
                v["dest"]=task["room"]
            return v
        # During a two-message pilot, prove the internal destination can be opened
        # before placing any supplier draft. Ordinary work does not tour other rooms.
        if self.needs_center(task):
            if g!=4:
                v["dest"]=4
                return v
            self.checked=task["id"]
        v["dest"] = dest
        if g != dest or v["readState"] == "checking" or v.get("fresh") or v.get("hold"):
            return v
        self.purchase = validate(task)
        self.offer = (g, task["id"], task["text"], time.monotonic())
        self.stage = "E"
        retry=task.get("_retry") or {}
        ambiguous=int(bool(retry.get("ambiguous") or retry.get("kind") in ("ambiguous","suspected")))
        v.update(ticket=task["id"], reply=task["text"],
                 source=10 if "qianniu" in task else 9 if "channel_reply" in task else 8 if "work_reminder" in task else 7 if "center31" in task else 6 if "duty" in task else 5,
                 ambiguous=ambiguous, retry=int(retry.get("attempt",0)) if ambiguous else 0)
        return v

    def channel_allowed(self,task):
        x=task["channel_reply"]
        if not x.get("formal"):
            return task["room"] in (1,2,3) and x["group"]==TARGETS[task["room"]-1]
        f=self.finder
        return bool(f and f.sync().get("monitor") and f.catalog.get(task["room"],[])[:4]==
                    [x["group"],"客户群",x["revision"],True])

    def reminder_allowed(self,task):
        x=task["work_reminder"]
        if "qianniu_print" in x:
            # Recheck the structured product rows and rendered text before routing a cached job.
            try:
                validate(task)
            except (KeyError, TypeError, ValueError):
                return False
        if not x.get("formal"):
            return task["room"] in (1,2,3) and x["group"]==TARGETS[task["room"]-1]
        f=self.finder
        return bool(f and f.sync().get("monitor") and f.catalog.get(task["room"],[])[:4]==
                    [x["group"],"工作群",x["revision"],False])

    def internal_allowed(self,task):
        f=self.finder
        x=task["center31"]
        if x["room"]==4:return x["group"]==TARGETS[3]
        return bool(f and f.sync().get("monitor") and f.catalog.get(x["room"],[])[:4]==
                    [x["group"],"内部群",x["revision"],False])

    def supplier_allowed(self,task):
        f=self.finder
        target=task["supplier"]
        return bool(f and f.sync().get("monitor") and f.catalog.get(task["room"],[])[:4]==
                    [target["group"],"进货群",target["revision"],False])

    def receipt_route(self, frame, g):
        # Identify a known intervening conversation without sampling a new job or
        # replacing the original offer / pre-send mask. Never leave a user's draft.
        task = self.purchase
        if not (task and self.stage == "V" and self.offer and self.offer[1] == task["id"]
                and actual_room(task) == g and self.finder and self.finder.sync()):
            return {"state": "revoked"}
        geo, mask = adaptive.locate(frame.pixels)
        if not geo or mask != 15 or frame.dpi != 96:
            return {"state": "layout"}
        spans = self.ocr.read(frame.pixels, geo.title)
        if len(spans) != 1 or spans[0].score < .97:
            return {"state": "title"}
        matches = [i for i, name in self.finder.names.items() if name == spans[0].text]
        if len(matches) != 1 or matches[0] == g or not self.guard(frame, matches[0]):
            return {"state": "title"}
        state, entry, _ = composer(frame.pixels, geo, self.ocr, "")
        if state != "empty" or not entry:
            return {"state": "busy"}
        return dict(state="route", ticket=task["id"], group=matches[0], dest=g,
                    title=frame.physical(geo.title), chat=frame.physical(geo.chat),
                    entry=frame.physical(entry))

    def action(self, frame, g, op):
        recovering = op == "Y"
        if recovering:
            op = "V"
        task = self.purchase
        if (
            not task
            or op != self.stage
            or g != actual_room(task)
            or not self.offer
            or self.offer[2] != validate(task)["text"]
        ):
            return {"state": "expired"}
        if "center31" in task and not self.internal_allowed(task):
            return {"state":"revoked"}
        if "supplier" in task and not self.supplier_allowed(task):
            return {"state":"revoked"}
        if "work_reminder" in task and not self.reminder_allowed(task):
            return {"state":"revoked"}
        if "channel_reply" in task and not self.channel_allowed(task):
            return {"state":"revoked"}
        if task.get("duty") and task["duty"]["room"]>4:
            x=task["duty"]
            f=self.finder
            if not f or not f.sync() or f.catalog.get(x["room"],[])[:4]!=[x["group"],"客户群",x["revision"],True]:
                return {"state":"revoked"}
        response = ReplyRooms.action(self, frame, g, "Y" if recovering else op, require_change=True)
        if op=="E":
            self.send_error=None
        if op=="D":
            self.send_error="draft_ocr_mismatch" if response["state"]=="draft" else None
        if op=="E" and response["state"]=="busy" and hasattr(self.outbox,"editor_event"):
            self.outbox.health.outcome(task,"editor_busy")
            self.outbox.editor_event(task,"editor_busy","E")
            self.offer=self.purchase=None
        retry_info=task.get("_retry") or {}
        need_history=bool(retry_info.get("ambiguous") or retry_info.get("kind") in ("ambiguous","suspected"))
        if op=="E" and response["state"]=="blank" and need_history:
            import flow19
            geo=self.guard(frame,g)
            if not geo:return {"state":"revoked"}
            px=frame.pixels
            rows,away,missing,diag=flow19.w.read_chat(px,self.ocr,geo.chat)
            mid=(geo.chat.left+geo.chat.right)//2
            stamps=[(s.text,s.box.bottom) for s in flow19.w.read_bands(px,self.ocr,geo.chat)
                    if s.score>=.95 and abs((s.box.left+s.box.right)//2-mid)<20
                    and not any(x.message.box.contains(s.box.center) for x in rows)]
            def _has_red_alert(msg):
                box=msg.box
                icon=px[box.top:box.bottom,max(geo.chat.left,box.left-52):box.left].astype("int16")
                return int(((icon[:,:,2]-icon[:,:,0]>55)&(icon[:,:,2]>188)).sum())>=6
            def _exact_match(msg):
                if "\n" in task["text"]:
                    return bool(flow19.exact_lines(self.ocr,px,msg.box,task["text"]))
                return bool(flow19.norm(msg.text or "")==flow19.norm(task["text"]) or
                            flow19.exact(self.ocr,px,msg.box,task["text"]))
            incomplete=away or missing or any(diag.get(k) for k in ("cut","noDir","unknownKind","ocrHold","longCut"))
            risk=history_risk([x.message for x in rows],stamps,retry_info["since"],
                              time.time(),task["text"],incomplete,
                              line_matcher=_exact_match,failed_checker=_has_red_alert)
            if risk=="confirmed":
                self.outbox.received(task)
                try:self.outbox.call("confirmed",task)
                except (OSError,ValueError):pass
                self.offer=self.purchase=None
                self.stage=""
                return {"state":"revoked"}
            if risk:
                self.outbox.editor_event(task,risk,"E")
                self.offer=self.purchase=None
                return {"state":"revoked"}
        if op == "V" and response["state"] == "received":
            self.outbox.received(task)
            self.stage = ""
        elif op in ("E", "D") and response["state"] == ("blank" if op == "E" else "ready"):
            # Keep the job queued until the worker has checked the actual draft.
            if op == "E" and not self.outbox.grant(task, "checkTake"):
                self.offer = None
                return {"state": "revoked"}
            self.stage = "D" if op == "E" else "checked"
        return response

    def authorize(self, g):
        task = self.purchase
        if (not task or self.stage != "checked" or actual_room(task) != g
                or not self.offer or self.offer[1] != task["id"]
                or time.monotonic() - self.offer[3] > 25):
            return {"state": "expired"}
        self.stage = "granting"
        if not self.outbox.grant(task, "take") or not self.outbox.grant(task, "submit"):
            return {"state": "revoked"}
        self.verification = ((self.offer[1], self.offer[3]), time.monotonic())
        self.stage = "V"
        if g==4 and not task.get("duty") and hasattr(self.outbox,"folder"):
            try:
                public={k:task[k] for k in ("kind","items","room","ref","alert","event") if k in task}
                (self.outbox.folder/"check23.json").write_text(json.dumps(public),encoding="utf8")
            except OSError:
                pass
        return dict(state="authorized", group=g, ticket=task["id"])


if __name__ == "__main__":
    flow21.sync = kb
    try:
        serve(
            relay,
            factory=PurchaseRooms,
            archive="Lab19Archive",
            inspect_action=PurchaseRooms.action,
        )
    finally:
        notices.close()
        kb.close()
