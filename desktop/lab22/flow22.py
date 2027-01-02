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


def start_wire(mode):
    return subprocess.Popen(
        [sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()), mode],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def supervise_wire():
    """Fixed relay outside the OCR sandbox. Never retry a grant on a broken pipe."""
    child = None
    try:
        for packet in sys.stdin.buffer:
            try:
                if child is None or child.poll() is not None:
                    child = start_wire("--wire")
                timer = threading.Timer(8, child.kill)
                timer.start()
                try:
                    child.stdin.write(packet)
                    child.stdin.flush()
                    response = child.stdout.readline(1048577)
                    if not response.endswith(b"\n") or not isinstance(json.loads(response), dict):
                        raise ValueError("wire")
                finally:
                    timer.cancel()
            except (OSError, ValueError):
                if child is not None:
                    child.kill()
                    child.wait()
                    child = None
                response = b"{}\n"
            sys.stdout.buffer.write(response)
            sys.stdout.buffer.flush()
    finally:
        if child is not None:
            child.kill()
            child.wait()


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
        self.proc = start_wire("--supervise-wire")
        self.poll_proc = start_wire("--supervise-wire")
        self.poll_lock = threading.Lock()
        self.restore_parts()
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
        threading.Thread(target=self.flush_loop, daemon=True).start()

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
        polling = action == "poll" and hasattr(self, "poll_proc")
        with self.poll_lock if polling else self.lock:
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
                if action == "uncertain" and task.get("_failure"):
                    data["failure"] = task["_failure"]
                if action=="editorEvent":
                    data.update({k:task[k] for k in ("eventId","kind","phase","since","attempt")})
                elif action in ("checkTake","take","missing","multiple","unresolved") and task.get("_retry"):
                    data["attempt"]=task["_retry"]["attempt"]
            durable = action in ("missing", "multiple", "unresolved", "found", "uncertain", "editorEvent")
            path = None
            if durable:
                import secrets
                data["eventId"] = task.get("eventId") or secrets.token_hex(16)
                path = self.folder / ("event22-" + data["id"] + "-" + data["eventId"] + ".json")
                self.persist(path, data)
                if data.get("kind") != "healed":
                    self._invalidate_next()
            reply = self.exchange(self.poll_proc if polling else self.proc, data)
            if path and self.acknowledged(data, reply):
                if data.get("kind") != "healed":
                    self._invalidate_next()
                path.unlink(missing_ok=True)
            if action=="poll":
                self.watch_enabled = reply.get("watchdogAck") is True
                if event and self.watch_enabled:
                    self.health.ack(event)
            return reply

    @staticmethod
    def acknowledged(data, reply):
        return reply.get("ok") is True and (data.get("op") != "uncertain"
                                            or reply.get("isolated") == data["id"])

    @staticmethod
    def exchange(proc, data):
        proc.stdin.write(json.dumps(data).encode() + b"\n")
        proc.stdin.flush()
        line = proc.stdout.readline(1048577)
        if not line.endswith(b"\n"):
            raise OSError("wire-eof")
        return json.loads(line)

    @staticmethod
    def persist(path, data):
        tmp = path.with_suffix(".part")
        with tmp.open("w", encoding="utf8") as stream:
            json.dump(data, stream)
            stream.flush()
            os.fsync(stream.fileno())
        tmp.replace(path)

    def quarantine(self, path):
        import secrets
        folder = self.folder / "quarantine22"
        folder.mkdir(exist_ok=True)
        path.rename(folder / (path.name + "." + secrets.token_hex(6) + ".bad"))

    def restore_parts(self):
        # At startup there is no active writer. Preserve both copies on collision.
        for pattern in ("receipt22-*.part", "event22-*.part"):
            for path in self.folder.glob(pattern):
                try:
                    target = path.with_suffix(".json")
                    if target.exists():
                        self.quarantine(path)
                    else:
                        path.rename(target)
                except OSError:
                    continue

    def flush_file(self, path):
        try:
            data = json.loads(path.read_text("utf-8-sig"))
            if (not isinstance(data, dict) or type(data["room"]) is not int
                    or not 1 <= data["room"] <= 204 or not re.fullmatch("[a-f0-9]{32}", data["id"])
                    or not re.fullmatch("[a-f0-9]{64}", data["tag"])):
                raise ValueError("receipt")
            event = path.name.startswith("event22-")
            if event and (data["op"] not in ("missing","multiple","unresolved","found","uncertain","editorEvent")
                          or not re.fullmatch("[a-f0-9]{32}", data["eventId"])):
                raise ValueError("event")
        except (ValueError, TypeError, KeyError, RecursionError):
            self.quarantine(path)
            return
        if event:
            with self.lock:
                if not path.exists():
                    return
                answer = self.exchange(self.proc, data)
                if answer.get("ok") is True and data.get("kind") != "healed":
                    self._invalidate_next()
        else:
            answer = self.call("confirmed", data)
        if self.acknowledged(data, answer):
            path.unlink(missing_ok=True)

    def flush_once(self):
        for pattern in ("event22-*.json", "receipt22-*.json"):
            for path in self.folder.glob(pattern):
                if self.closed.is_set():
                    return
                try:
                    self.flush_file(path)
                except (OSError, ValueError, TypeError):
                    continue
        batch = self.report.batch()
        if batch and not getattr(self, "ops351", False):
            batch["scan"] = {k:v for k,v in batch["scan"].items() if k != "nav"}
        if batch and self.call("scan25", batch).get("ok"):
            self.report.ack(batch)

    def flush_loop(self):
        while not self.closed.is_set():
            try:
                self.flush_once()
            except (OSError, ValueError, KeyError, TypeError):
                pass
            self.closed.wait(2)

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
                if job and (not re.fullmatch("[a-f0-9]{32}",job["id"]) or
                            any(self.folder.glob("event22-" + job["id"] + "-*.json"))):
                    job = None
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
            if self.proc.poll() is not None or (hasattr(self, "poll_proc") and self.poll_proc.poll() is not None):
                # A failed supervisor needs a fresh OCR process (the sandbox forbids Popen).
                # Service checks the persistent delivery marker before permitting recovery.
                if not self.closed.is_set():
                    os._exit(72)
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
        self.persist(path, {k: task[k] for k in ("room", "id", "tag")})

    def close(self):
        self.closed.set()
        self.poll_proc.terminate()
        self.proc.terminate()
        if self.upload:self.upload.proc.terminate()


if __name__ == "__main__":
    if sys.argv[1:] == ["--supervise-wire"]:
        supervise_wire()
        sys.exit(0)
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
from inspect02 import inspect,single,composer
from scanner25 import Finder,PROBE,query_for,probe_group,member_panel,unread_row,idle_center
from contract22 import group_name


class HeaderReader:
    """Retry the complete header only when the detector failed on the title band."""
    def __init__(self, reader):
        self.reader=reader
        self.title=None
        self.names=lambda: TARGETS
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
        self.last_title = ""
        self.title_issue = "unreadable"
        if px is not None:
            # The detector may return the expected prefix while dropping a
            # black trailing digit. Never accept a clipped or grey-only band.
            ink = box.crop(px).max(2) < 100
            if ink.any(1).sum() < 9 or ink[:, -2:].any():
                self.title_issue = "clipped_or_faint"
                return []
            if spans:
                right = max(w.box.right for w in spans) - box.left
                left = min(w.box.left for w in spans) - box.left
                if ink[:, right+2:].sum() >= 4 or ink[:, :max(0,left-2)].sum() >= 4:
                    self.title_issue = "partial"
                    return []
        if spans:
            from types import SimpleNamespace
            ordered = sorted(spans, key=lambda word: word.box.left)
            label = "".join(word.text for word in ordered).strip()
            self.last_title = label
            self.title_issue = "mismatch" if min(w.score for w in ordered)>=.93 else "low_confidence"
            # Preserve raw spelling, ordinals, punctuation and the weakest
            # confidence. Never substitute a catalogue entry for OCR evidence.
            if len(ordered) > 1:
                return [SimpleNamespace(text=label, score=min(w.score for w in ordered), box=box)]
            if spans[0].score >= .93:
                return spans
        # Never cut the title at the expected name length. Require two high
        # confidence readings of the whole band with no suffix, plus agreement
        # with any previous detection. Unknown groups stay unbound.
        other=self.reader.read(px,box,single_line=True)
        self.status["line"]=stats(other)
        if len(other)!=1 or other[0].score<.97 or other[0].text not in self.names():
            return spans
        if spans and spans[0].text!=other[0].text:
            return spans
        import cv2
        from inspect02 import Box
        tile=cv2.copyMakeBorder(box.crop(px),4,4,6,6,cv2.BORDER_REPLICATE)
        extra=self.reader.read(tile,Box(0,0,tile.shape[1],tile.shape[0]))
        self.status["padded"]=stats(extra)
        if len(extra)==1 and extra[0].text==other[0].text and extra[0].score>=.97:
            self.last_title = other[0].text
            self.title_issue = "mismatch"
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
        if self.finder:
            self.ocr.names = lambda: self.finder.names.values()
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
        task = self.purchase or getattr(self,"editor_candidate",None)
        if task and actual_room(task)==g and self.independent(task) and self.selected(task, g):
            return geo
        return geo if member_panel(frame.pixels,geo,self.ocr) else None

    FAULT_CODES={
        1:("wecom_restore_failed","restore"),
        2:("composer_not_visible","restore"),
        3:("editor_clear_failed","sample"),
        4:("ambiguous","V"),
    }

    def finish_delivery(self, g, confirm, reason=None):
        task = self.purchase
        if not task or actual_room(task) != g or self.stage not in ("granting", "V", "observed"):
            return {"state": "revoked"}
        if confirm:
            if self.stage != "observed":
                return {"state": "revoked"}
            self.outbox.received(task)
            state = "confirmed"
        else:
            self.outbox.health.outcome(task, "unconfirmed")
            self.outbox._invalidate_next()
            answer = self.outbox.call("uncertain", {**task, "_failure": reason})
            if answer.get("ok") is not True or answer.get("isolated") != task["id"]:
                return {"state": "deferred"}
            state = "isolated"
        self.editor_candidate = self.offer = self.purchase = None
        self.stage = ""
        return {"state": state, "group": g, "ticket": task["id"]}

    def report_fault(self,g,code):
        if code == 16:
            task = self.editor_candidate
            self.editor_candidate = None
            if not task or actual_room(task) != g or not self.selected(task,g):
                return {"state": "idle"}
            self.search_state = {}
            ok = self.outbox.editor_event(task, "send_failed", "sample")
            return {"state": "reported" if ok else "deferred"}
        if code in (5, 6, 15):
            # The polling slot may already contain another job. Only unwind our offer.
            task = self.purchase
            if not task or actual_room(task) != g or self.stage not in ("E", "D", "checked", "granting"):
                return {"state": "idle"}
            self.editor_candidate = self.offer = self.purchase = None
            self.stage = ""
            reason = getattr(self, "send_error", None) or "send_failed"
            self.outbox.health.outcome(task, reason)
            self.search_state = {}
            # A surviving reservation or unprovable draft is never retried.
            kind = {5: reason, 6: "draft_unverified", 15: "ledger_conflict"}[code]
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
        if mode == 11:
            return adaptive.layout_probe(frame)
        if mode == 12:
            # Never enter sample/commit or replace a selection with a fresh poll.
            original = getattr(self, "bounce_owner", None)
            if not original or original != (g, self.editor_candidate, self.outbox.current()):
                return {"state": "revoked"}
            geo = self.guard(frame, 1 if g == 4 else 4)
            if not geo or composer(frame.pixels, geo, self.ocr, "")[0] != "empty":
                return {"state": "waiting"}
            if g > 4:
                if not self.finder or not self.finder.sync() or g not in self.finder.names:
                    return {"state": "revoked"}
                target = self.finder.names[g]
            else:
                target = TARGETS[g-1]
            if self.editor_candidate and not self.selected(self.editor_candidate, g):
                return {"state": "revoked"}
            hit = unread_row(frame, geo, self.ocr, target, return_editor=True)
            if hit:
                return dict(hit, state="bounce_return", dest=g, chat=frame.physical(geo.chat))
            return {"state": "waiting"}
        if mode == 13:
            # Geometry only. Never consume the offer or update the alert history.
            geo, mask = adaptive.locate(frame.pixels)
            entry = None
            if geo and mask == 15 and frame.dpi == 96:
                _, entry, _ = composer(frame.pixels, geo, self.ocr, "")
            return dict(state="geometry", layoutMask=mask,
                        entry=frame.physical(entry) if entry else None)
        if mode in (9, 10):
            geo, mask = adaptive.locate(frame.pixels)
            if mask != 15 or not geo or frame.dpi != 96:
                return {"state": "layout", "layoutMask": mask} if mode == 10 else {"state": "revoked"}
            if not self.guard(frame, g):
                return {"state": "title" if mode == 10 else "revoked"}
            state, entry, _ = composer(frame.pixels, geo, self.ocr, "")
            ticket = ""
            decision = None
            if mode == 10:
                if (not self.purchase or self.stage != "V" or actual_room(self.purchase) != g
                        or not self.offer or self.offer[:2] != (g, self.purchase["id"])
                        or getattr(self, "verification", (None,))[0] != (self.offer[1], self.offer[3])):
                    return {"state": "revoked"}
                ticket = self.purchase["id"]
                if state == "empty" and entry:
                    decision = self.observe_alert(frame.pixels, geo.chat, first=True)
            if state == "empty" and entry:
                return {"state": "clean", "group": g, "ticket": ticket, "layoutMask": mask, "entry": frame.physical(entry),
                        "title": frame.physical(geo.title),
                        "retryClear": decision == "clear"}
            if mode == 9 and entry and state in ("draft", "composer", "button", "ready"):
                return dict(state="busy", vCode="editor_not_empty", group=g, layoutMask=mask,
                            entry=frame.physical(entry), title=frame.physical(geo.title))
            return {"state": "busy", "vCode": "editor_not_empty"}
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
                self.bounce_owner = (g, task, self.outbox.current())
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
        if self.finder and g in self.finder.names:
            query=self.search_query(g, self.finder.names[g], self.outbox.current())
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
            if gate.get("independent") or not getattr(self,"editor_room",None) or self.editor_room==g:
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

    def search_query(self, dest, name, task):
        # Freeze the hint for this job/round even if the directory is refreshed
        # between routing, typing and checking the popup.
        if not task or actual_room(task) != dest:
            return query_for(name)
        if not hasattr(self, "search_plans"):
            self.search_plans = {}
        job = task["id"]
        plans = self.search_plans
        if job not in plans or plans[job][0] != name:
            if len(plans) >= 256:
                plans.pop(next(iter(plans)))
            peers = self.finder.names.values() if dest > 4 else ()
            plans[job] = (name, [query_for(name, i, peers) for i in range(4)], 0)
        _, terms, attempt = plans[job]
        return terms[attempt % len(terms)]

    def task_route(self,task):
        """Recheck the current binding both before search and before offering a draft."""
        dest=actual_room(task)
        name=TARGETS[dest-1] if 1<=dest<=4 else ""
        for field,allowed in (("center31",self.internal_allowed),("supplier",self.supplier_allowed),
                              ("work_reminder",self.reminder_allowed),("channel_reply",self.channel_allowed)):
            if field not in task:continue
            if not allowed(task):return 0,""
            if dest>4:name=task[field]["group"]
        duty=task.get("duty")
        if duty and duty["room"]>4:
            if not self.finder or not self.finder.sync():return 0,""
            if self.finder.catalog.get(duty["room"],[])[:4]!=[duty["group"],"客户群",duty["revision"],True]:return 0,""
            if dest>4:name=duty["group"]
        if self.finder and not name:
            name=self.finder.names.get(dest,"")
        return dest,self.search_query(dest,name,task) if self.finder and name else ""

    def needs_center(self,task):
        return (task.get("trial") and task.get("manual","flow")=="flow"
                and task["room"]!=4 and self.checked!=task["id"])

    def navigation_target(self,task):
        if not task:return 0
        dest,_=self.task_route(task)
        return 4 if dest and self.needs_center(task) else dest

    @staticmethod
    def independent(task):
        return not (task.get("duty") or task.get("channel_reply"))

    def binding(self, task, dest):
        finder = getattr(self, "finder", None)
        schedule = finder.sync() if finder else {}
        if finder and not schedule:
            return None
        directory = tuple(sorted((g, *row[:4]) for g, row in finder.catalog.items())) if finder else ()
        return (task["id"], task.get("tag"), task.get("config"), dest,
                schedule.get("window"), schedule.get("revision"), directory)

    def selected(self, task, dest):
        state = getattr(self, "search_state", {})
        if state.get("stage") != "selected" or not state.get("binding"):
            return False
        if state["binding"] != self.binding(task, dest):
            self.search_state = {}
            return False
        return True

    def clicked(self, g, dest):
        # Only a successful, freshly guarded click can start the title clock.
        state = self.search_state
        task = self.outbox.current()
        if (state.get("stage") != "click" or state.get("pending") != (g, dest)
                or not task or not state.get("binding") or state["binding"] != self.binding(task, dest)):
            return {"state": "revoked"}
        state.update(stage="title", deadline=time.monotonic()+6)
        return {"state": "clicked", "dest": dest}

    def record_title(self, state, dest, matched):
        if not self.finder:
            return
        label = getattr(self.ocr, "last_title", "")
        self.finder.record("title", room=dest, candidate=state.get("candidate", 1),
                           rows=state.get("rows", 0), title_hash=self.finder.fingerprint(label),
                           result="match" if matched else getattr(self.ocr, "title_issue", "unreadable"))

    def navigate(self,frame,geo,mask,task):
        dest=self.navigation_target(task)
        if not dest:
            self.search_state = {}
            if task:
                self.outbox.grant(task, "unresolved")
            return (dict(state="scope" if task else "navigation_idle",layoutMask=mask),None)
        if dest>4:
            if not self.finder or not self.finder.sync() or dest not in self.finder.names:
                self.search_state = {}
                return dict(state="scope",layoutMask=mask),None
            name=self.finder.names[dest]
        else:name=TARGETS[dest-1]
        state = getattr(self, "search_state", {})
        if (not state.get("offered") and state.get("stage") in ("title", "selected") and state.get("binding")
                and state["binding"] == self.binding(task, dest)):
            if state["stage"] == "title" and time.monotonic() >= state["deadline"]:
                self.record_title(state, dest, False)
                index = state.get("candidate", 1)
                if index < min(3, state.get("rows", 1)):
                    # The next R drops the old focus ticket. Only carry the
                    # ordinal across, pinned to the same job and directory.
                    self.next_candidate = (state["binding"], index+1)
                    self.search_state = {}
                else:
                    self.lookup_failure(state["pending"][0], dest, "title")
                return dict(state="navigation_idle", layoutMask=mask), None
            if single(self.ocr,frame.pixels,geo.title,name):
                if state["stage"] == "title":
                    self.record_title(state, dest, True)
                state["stage"] = "selected"
                getattr(self, "prep_failures", {}).pop(task["id"], None)
                if task.get("kind")=="群定位":
                    self.outbox.grant(task,"found")
                    self.search_state = {}
                    return dict(state="navigation_idle",layoutMask=mask),None
                if mask==15:
                    return None
                return dict(state="composer_not_visible",group=dest,dest=dest,layoutMask=mask,
                            rescue=int(getattr(self.outbox,"editor36",False) and not task.get("duty"))),None
            if state["stage"] == "title":
                return dict(state="title_wait",layoutMask=mask),None
        if self.finder:
            self.finder.intent=None
            self.finder.pending_visit=None
        self.navigation_id=task["id"]
        binding = self.binding(task, dest)
        previous, index = getattr(self, "next_candidate", (None, 1))
        self.search_state = dict(id=task["id"], pending=(0, dest), stage="S", binding=binding,
                                 candidate=index if binding and binding == previous else 1)
        return dict(state="navigate",dest=dest,query=self.search_query(dest,name,task) if self.finder else "",
                    title=frame.physical(geo.title),layoutMask=mask),None

    def notice_sample(self, frame, geo, task):
        # Independent notices do not read or commit unrelated chat history.
        g = actual_room(task)
        state, entry, _ = composer(frame.pixels, geo, self.ocr, "")
        if state != "empty" or not entry:
            return dict(state="busy", group=g, layoutMask=15), None
        return (dict(state="pending", group=g, layoutMask=15, independent=1,
                     title=frame.physical(geo.title), chat=frame.physical(geo.chat),
                     entry=frame.physical(entry)), dict(group=g, notice=task["id"]))

    def read_sample(self,frame,expected):
        geo,mask=adaptive.locate_navigation(frame.pixels)
        self.ocr.title=geo.title if geo else None
        if frame.dpi!=96 or not geo:
            self.search_state = {}
            return dict(state="scale" if frame.dpi!=96 else "layout",layoutMask=mask),None
        task=self.outbox.current()
        if not task or (expected and expected != self.navigation_target(task)):
            self.search_state = {}
        # Scheduled unread visits never receive send tickets. The expected
        # room is set by the worker only after it actually clicked the row.
        visit = getattr(self, "visit_hit", None)
        self.visit_hit = None
        f = self.finder
        if visit and not task and f and f.pending_visit and expected == f.pending_visit[0]:
            name = f.pending_visit[1]
            if not f.sync().get("monitor") or f.names.get(expected) != name:
                f.finish_visit("changed")
                return dict(state="title", layoutMask=mask), None
            matched = single(self.ocr, frame.pixels, geo.title, name)
            self.record_title(visit, expected, matched)
            if not matched:
                if visit["candidate"] >= min(3, visit["rows"]):
                    f.finish_visit("title")
                    return dict(state="title", layoutMask=mask), None
                self.search_state = dict(observing=True, candidate=visit["candidate"]+1,
                                         pending=(0,expected))
                return dict(state="navigate", dest=expected, query=query_for(name),
                            title=frame.physical(geo.title), layoutMask=mask), None
        # Navigation can proceed from a sparse sidebar before a composer is visible.
        if mask!=15 or (task and (not expected or expected==self.navigation_target(task))):
            route=self.navigate(frame,geo,mask,task)
            if route:return route
            if (self.independent(task) and not self.needs_center(task)
                    and self.selected(task, actual_room(task))):
                return self.notice_sample(frame, geo, task)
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

    def lookup_failure(self, g, dest, reason):
        # Consume once. C# can also report the same failed step after cleanup.
        state = self.search_state
        current = self.outbox.current()
        if (state.get("pending") != (g, dest) or not current
                or current["id"] != state.get("id")
                or dest != (4 if self.needs_center(current) else actual_room(current))):
            return {"state": "idle"}
        state.pop("pending")
        binding = state.pop("binding", None)
        state.pop("route", None)
        job = current["id"]
        if not hasattr(self, "prep_failures"):
            self.prep_failures = {}
        self.next_candidate = (None, 1)
        if state["stage"] in ("S", "F"):
            if len(self.prep_failures) >= 256 and job not in self.prep_failures:
                self.prep_failures.pop(next(iter(self.prep_failures)))
            count = self.prep_failures[job] = self.prep_failures.get(job, 0) + 1
            if self.finder:
                self.finder.record(state["stage"], room=dest, result=reason, failures=count,
                                   attempt=state.get("attempt", 0))
            if count < 3:
                self.next_candidate = (binding, state.get("candidate", 1))
                return {"state": "retry"}
            reason = "unresolved"
        self.prep_failures.pop(job, None)
        if reason != "unstable" and job in getattr(self, "search_plans", {}):
            name, terms, attempt = self.search_plans[job]
            self.search_plans[job] = (name, terms, attempt + 1)
        self.outbox.grant(current, {"no_match":"missing", "multiple":"multiple"}.get(reason, "unresolved"))
        return {"state": "deferred"}

    def search(self, frame, g, dest, op, panel):
        f=self.finder
        navigation=(g,dest)
        task=self.outbox.current()
        key=(g,dest)
        observing = self.search_state.get("observing") and self.search_state.get("pending")==key
        if g==0 and observing:
            if (task or not f or not f.pending_visit or f.pending_visit[0]!=dest or frame.dpi!=96
                    or not f.sync().get("monitor") or f.names.get(dest)!=f.pending_visit[1]):
                return {"state":"revoked"}
        elif g==0:
            if (not task or task["id"]!=getattr(self,"navigation_id",None)
                    or dest!=self.navigation_target(task) or frame.dpi!=96):
                return {"state":"revoked"}
        if op=="S":
            if g==0 and self.search_state.get("binding") and self.search_state["binding"]!=self.binding(task,dest):
                return {"state":"revoked"}
            candidate = self.search_state.get("candidate", 1) if g==0 else 1
            self.next_candidate = (None, 1)
            self.search_state = dict(id=task["id"] if task else None, pending=key, stage="S", candidate=candidate,
                                     binding=self.binding(task,dest) if task else None)
        elif self.search_state.get("pending") == key and self.search_state.get("stage") != "title":
            self.search_state["stage"] = op.upper()
        if f and (g>4 or dest>4):
            if not f.sync() or (g and g not in f.names) or g==dest:return {"state":"scope"}
            if dest==PROBE and self.outbox.current():
                return {"state":"not_group" if op=="Q" else "busy"}
            table=dict(f.names)
            if dest==PROBE and group_name(f.probe):table[PROBE]=f.probe
            if dest not in table or dest in f.catalog and f.catalog[dest][1]=="忽略":return {"state":"scope"}
            # A refreshed directory must not retarget an already issued search.
            if task and actual_room(task)==dest:
                plan = getattr(self, "search_plans", {}).get(task["id"])
                if plan and plan[0] != table[dest]:
                    return {"state":"revoked"}
            navigation=(g,dest,table)
        elif (g and g not in self.readers) or dest not in self.readers or g==dest:
            return {"state":"scope"}
        elif f:
            navigation = (g, dest, dict(f.names))
        if op=="S":
            if task and task["id"] in getattr(self, "search_plans", {}):
                self.search_state["attempt"] = self.search_plans[task["id"]][2] % 4
            if f and f.intent and f.intent[0]==dest and self.outbox.current():
                f.intent=None
                return {"state":"busy"}
            if (g and f and f.start_visit(dest)) or (not g and observing):
                self.search_state["observing"]=True
        if self.search_state.get("observing") and (self.outbox.current() or not f.sync().get("monitor")):
            f.pending_visit=None
            return {"state":"busy"}
        if op in ("q","Q") and self.search_state.get("route") != key:
            return {"state":"anchor"}
        if op in ("F", "q", "Q") and self.search_state.get("id"):
            current = self.outbox.current()
            if (not current or current["id"] != self.search_state["id"]
                    or not self.search_state.get("binding")
                    or self.search_state["binding"] != self.binding(current,dest)):
                return {"state": "revoked"}
        if op == "q":
            # Only a miss needs a second frame. Commit hits
            # with the normal Q checks, without running OCR twice on the same pixels.
            answer = inspect(frame, self.ocr, "Q", 3, self.search_state.copy(), panel, navigation)
            if answer["state"] in ("no_match", "no_section"):
                return answer
            self.search_state.pop("focus", None)
            op = "Q"
        else:
            answer=inspect(frame,self.ocr,op,3,self.search_state,panel,navigation)
        if f and f.pending_visit and not task:
            state=answer["state"]
            if (g and op=="S" and state=="search_box" and dest!=PROBE and dest in f.hints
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
            if state not in ("result","search_box","search_focus"):
                f.finish_visit(state if state in ("no_match","no_section","title") else "changed")
        if f and op=="Q":
            name = f.probe if dest==PROBE else f.names[dest]
            query = self.search_query(dest, name, task)
            f.record(op, room=dest, result=answer["state"], attempt=self.search_state.get("attempt",0),
                     query_hash=f.fingerprint(query), section_y=answer.get("section_y"),
                     rows=answer.get("rows",0), candidate=self.search_state.get("candidate",1))
        if op=="Q" and dest==PROBE:
            self.search_state = {}
            if (answer["state"]=="result" and f and not self.outbox.current()
                    and probe_group(panel.pixels, self.ocr, f.probe,
                                    answer.get("section_y"), answer.get("rows",0))
                    and not self.outbox.current()):
                f.proved(f.probe)
                return {"state":"registered"}
            if f:
                f.finish_visit("no_match")
            return {"state":"not_group"}
        if op=="Q" and f and not task and dest in f.catalog and answer["state"]!="result":
            f.report.event(f.names[dest],"定位",False,"定位待复核")
            f.cool[dest]=time.monotonic()+12
        if op=="F" and answer["state"]=="search_focus":
            self.search_state["route"]=key
        elif op=="Q" and answer["state"]=="result":
            self.search_state.pop("route", None)
            self.search_state["stage"]="click"
            self.search_state["rows"] = answer.get("rows", 1)
            if task:
                answer["ticket"] = task["id"]
            elif self.search_state.get("observing"):
                self.visit_hit = dict(candidate=self.search_state["candidate"], rows=answer["rows"])
        elif answer["state"] not in ("search_box", "search_focus"):
            self.lookup_failure(g, dest, answer["state"])
        answer["dest"]=dest
        return answer

    def commit(self, out):
        # The internal room never enters customer history, ERP or the model.
        if self.finder and self.finder.pending_visit:
            dest=self.finder.pending_visit[0]
            reason=("changed" if dest==PROBE else "title" if out["group"]!=dest
                    else "members" if dest>4 and not out.get("proved25") else "")
            self.finder.finish_visit(reason)
        if "notice" in out:
            v=dict(state="observed",group=out["group"],readState="ready",fresh=0,hold=0)
        elif out["group"]>4:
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
        if "notice" in out:
            if not task or task["id"] != out["notice"] or not self.independent(task):
                self.search_state = {}
                return v
        elif g>4 and hasattr(self,"channel_watch"):
            self.channel_watch.observe_dynamic_room(self,v,out,task)
        if g<=4 and "notice" not in out:
            approved=self.watch.observe(self,v,out,task)
            if g<=3 and hasattr(self,"channel_watch"):
                self.channel_watch.observe_test_room(self,v,out,task)
            if self.finder and v.get("readState")!="checking":
                self.finder.visited_group(g,"有新文字" if v.get("fresh") else "已查看")
        if task is None:
            self.search_state = {}
            if self.finder and g not in self.watch.candidate and not (hasattr(self,"channel_watch") and g in self.channel_watch.candidate) and v["readState"]!="checking":
                self.finder.choose(v)
                if v.get("dest"):v["query"]=query_for(v.get("query") or self.finder.names[v["dest"]])
            return v
        if self.finder:self.finder.intent=None
        dest,query=self.task_route(task)
        if not dest:return v
        if query:v["query"]=query
        if not self.selected(task, g):
            return v
        if v.get("dest") and g>4:return v
        if task.get("kind")=="下班回复" and task["room"]==g and not approved:
            return v
        # During a two-message pilot, prove the internal destination can be opened
        # before placing any supplier draft. Ordinary work does not tour other rooms.
        if self.needs_center(task):
            if g!=4:
                v["query"]=TARGETS[3]
                v["dest"]=4
                return v
            self.checked=task["id"]
        v["dest"] = dest
        if g != dest or v["readState"] == "checking" or v.get("fresh") or v.get("hold"):
            return v
        if self.search_state.get("offered"):
            return v
        self.search_state["offered"] = True
        self.send_error = None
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

    def action(self, frame, g, op):
        task = self.purchase
        if (
            not task
            or op != self.stage
            or g != actual_room(task)
            or not self.offer
            or self.offer[1] != task["id"]
            or self.offer[2] != validate(task)["text"]
        ):
            return {"state": "expired"}
        if op in ("E","D") and not self.selected(task, g):
            return {"state": "revoked"}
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
        retry = task.get("_retry") or {}
        if retry.get("ambiguous") or retry.get("kind") in ("ambiguous", "suspected"):
            return {"state": "revoked"}
        if op == "V" and getattr(self, "verification", (None,))[0] != (task["id"], self.offer[3]):
            return {"state": "expired"}
        response = ReplyRooms.action(self, frame, g, op)
        if op=="E":
            self.send_error=None
        if op=="D":
            self.send_error="draft_ocr_mismatch" if response["state"]=="draft" else None
        if op=="E" and response["state"]=="busy" and hasattr(self.outbox,"editor_event"):
            self.outbox.health.outcome(task,"editor_busy")
            self.outbox.editor_event(task,"editor_busy","E")
            self.offer=self.purchase=None
        if op == "V" and response["state"] == "received":
            # C# must still verify the foreground, focus and ticket after the read.
            self.stage = "observed"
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
                or not self.selected(task, g) or time.monotonic() - self.offer[3] > 25):
            return {"state": "expired"}
        self.stage = "granting"
        if not self.outbox.grant(task, "take"):
            return {"state": "revoked"}
        if not self.selected(task, g):
            return {"state": "revoked"}
        if not self.outbox.grant(task, "submit"):
            # A lost response can hide a committed grant. Require explicit isolation.
            return {"state": "grant_unknown", "group": g, "ticket": task["id"]}
        self.verification = ((self.offer[1], self.offer[3]), time.monotonic())
        self.stage = "V"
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
