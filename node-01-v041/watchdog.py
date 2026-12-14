#!/usr/bin/env python3
"""Node 01 v0.4.1: conservative independent watchdog for the v0.3 worker."""
import fcntl, json, os, pathlib, select, signal, subprocess, sys, time
from contextlib import contextmanager

BASE = pathlib.Path.home() / "artefakt-node-01"
INTERVAL, STALE, COOLDOWN, MAX_RESTARTS_HOUR = 120, 300, 600, 4

def log(base, action, **details):
    with (base / "watchdog.jsonl").open("a") as f:
        f.write(json.dumps({"timestamp": time.time(), "watchdog_version": "0.4.1", "action": action, **details}) + "\n")

def heartbeat(base):
    try:
        p = base / "heartbeat.json"
        data = json.loads(p.read_text())
        age = max(0, time.time() - p.stat().st_mtime)
        pid = data["pid"]
        if type(pid) is not int or pid <= 1 or data.get("node") != "artefakt-node-01":
            return None, float("inf")
        return pid, age
    except (OSError, ValueError, KeyError, TypeError):
        return None, float("inf")

@contextmanager
def worker_slot(base):
    with (base / "worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            try: yield True
            finally: fcntl.flock(lock, fcntl.LOCK_UN)

def identity(pid, script, proc_root=pathlib.Path("/proc")):
    """Verify UID, absolute script argument and Linux process-start ticks."""
    if type(pid) is not int or pid <= 1: return None
    try:
        p=proc_root / str(pid)
        if p.stat().st_uid != os.getuid(): return None
        args=(p / "cmdline").read_bytes().split(b"\0")
        expected=os.fsencode(str(script.resolve()))
        # Accept only Python interpreter and exact absolute script as argv[1]/argv[2].
        if not args or not pathlib.Path(os.fsdecode(args[0])).name.startswith("python"): return None
        valid=len(args)>1 and args[1]==expected or len(args)>2 and args[1]==b"-u" and args[2]==expected
        if not valid: return None
        fields=(p / "stat").read_text().rsplit(")",1)[1].split()
        return int(fields[19])
    except (OSError, ValueError, IndexError, UnicodeError):
        return None

def stop_verified(base, pid, timeout=30):
    """Use pidfd to prevent PID reuse races; fail closed on unsupported Android kernels."""
    script=base / "node.py"
    before=identity(pid,script)
    if before is None or not hasattr(os,"pidfd_open") or not hasattr(signal,"pidfd_send_signal"):
        return False
    try: fd=os.pidfd_open(pid,0)
    except OSError: return False
    try:
        if identity(pid,script)!=before: return False
        check_pid,age=heartbeat(base)
        if check_pid!=pid or age<=STALE: return False
        signal.pidfd_send_signal(fd,signal.SIGTERM)
        poll=select.poll()
        poll.register(fd, select.POLLIN)
        return bool(poll.poll(int(timeout*1000)))
    except OSError: return False
    finally: os.close(fd)

def start(base):
    boot=base/"node.py"
    if not boot.is_file() or not (base/"config.json").is_file(): return False
    with (base/"worker.log").open("a") as output:
        p=subprocess.Popen([sys.executable,"-u",str(boot.resolve())],stdin=subprocess.DEVNULL,stdout=output,stderr=subprocess.STDOUT,start_new_session=True)
    (base/"worker.pid").write_text(str(p.pid)+"\n")
    log(base,"start_attempt",pid=p.pid)
    return True

def prior_attempts(base, now):
    # Limit persists across watchdog restarts. Ignore malformed lines.
    try:
        with (base/"watchdog.jsonl").open() as f:
            records=[]
            for line in f:
                try:
                    d=json.loads(line); t=float(d["timestamp"])
                    if d["action"] in ("restart_attempt","start_attempt","start") and now-3600<t<=now:
                        records.append(t)
                except (ValueError,TypeError,KeyError): pass
            return records
    except OSError: return []

def tick(base):
    pid,age=heartbeat(base)
    with worker_slot(base) as free:
        if not free and age<=STALE: return "healthy"
    now=time.time(); attempts=prior_attempts(base,now)
    if len(attempts)>=MAX_RESTARTS_HOUR or attempts and now-max(attempts)<COOLDOWN:
        log(base,"rate_limited",pid=pid); return "rate_limited"
    # Never signal a PID from worker.pid alone. Never launch while worker lock held.
    if not free:
        if pid is None or not stop_verified(base,pid):
            log(base,"manual_review_required",pid=pid); return "manual_review_required"
        with worker_slot(base) as free:
            if not free:
                log(base,"worker_still_locked",pid=pid); return "worker_still_locked"
    # Worker itself takes worker.lock atomically, preventing competing copies.
    return "started" if start(base) else "missing_worker_or_config"

def main():
    BASE.mkdir(parents=True,exist_ok=True)
    with (BASE/"watchdog.lock").open("a") as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return
        while True:
            try: tick(BASE)
            except (OSError, ValueError) as e: log(BASE,"watchdog_error",error=type(e).__name__)
            time.sleep(INTERVAL)

if __name__=="__main__": main()
