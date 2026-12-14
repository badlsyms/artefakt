import os, json, pathlib, tempfile, time, unittest, fcntl, sys, subprocess, signal
from unittest.mock import patch
import watchdog as w
class WatchdogTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.base=pathlib.Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()
    def heart(self, pid=123, age=0):
        p=self.base/"heartbeat.json";p.write_text(json.dumps({"node":"artefakt-node-01","pid":pid}));os.utime(p,(time.time()-age,time.time()-age))
    def test_bad_heartbeat(self):
        self.heart(pid=-1); self.assertIsNone(w.heartbeat(self.base)[0])
    def test_missing_heartbeat(self): self.assertIsNone(w.heartbeat(self.base)[0])
    def test_free_slot_starts(self):
        with patch.object(w,"start",return_value=True) as s: self.assertEqual(w.tick(self.base),"started");s.assert_called_once()
    def test_locked_healthy(self):
        self.heart()
        with (self.base/"worker.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            with patch.object(w,"stop_verified") as stop,patch.object(w,"start") as start:
                self.assertEqual(w.tick(self.base),"healthy"); stop.assert_not_called();start.assert_not_called()
    def test_locked_stale_refuse_unverified_pid(self):
        self.heart(age=400)
        with (self.base/"worker.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            with patch.object(w,"stop_verified",return_value=False),patch.object(w,"start") as start:
                self.assertEqual(w.tick(self.base),"manual_review_required");start.assert_not_called()
    def test_pid_reuse_mismatch(self):
        with patch.object(w,"identity",return_value=None),patch.object(w.signal,"pidfd_send_signal",create=True) as kill:
            self.assertFalse(w.stop_verified(self.base,os.getpid()));kill.assert_not_called()
    def test_identity_current_python_wrong_script(self): self.assertIsNone(w.identity(os.getpid(), self.base/"node.py"))
    def test_persistent_rate_limit(self):
        w.log(self.base,"start_attempt",pid=123)
        with patch.object(w,"start") as start: self.assertEqual(w.tick(self.base),"rate_limited");start.assert_not_called()
    @unittest.skipUnless(hasattr(os,"pidfd_open") and hasattr(signal,"pidfd_send_signal"),"pidfd unsupported")
    def test_real_child_pidfd(self):
        script=self.base/"node.py";script.write_text("import time\ntime.sleep(30)\n")
        p=subprocess.Popen([sys.executable,"-u",str(script)])
        try:
            self.heart(pid=p.pid,age=400)
            self.assertIsNotNone(w.identity(p.pid,script))
            self.assertTrue(w.stop_verified(self.base,p.pid,timeout=3))
            p.wait(timeout=3)
        finally:
            if p.poll() is None: p.terminate();p.wait(timeout=3)
    def test_no_worker_no_start(self): self.assertFalse(w.start(self.base))
if __name__=="__main__": unittest.main()
