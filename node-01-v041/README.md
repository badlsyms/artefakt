# Node 01 v0.4.1 – safe watchdog candidate

Based on v0.4 and existing v0.3 worker. Preserves worker and boot files, does not install or activate anything automatically. Replaces the unsafe PID-only termination pattern with exact interpreter/script/UID/process-start checks plus pidfd signaling, fail-closed if unsupported. Uses existing worker.lock and persistent cooldown from log. Test with Python on Linux:

    python -m unittest -v

Android/Termux test: unverified. Kernel may not support pidfd; stale worker then requires manual review, never force kill. No remote task execution, cloud registry, or guarantee of continuous Android service. This is a focused security patch, not the promised v0.5. Existing v0.4 installer still unchanged; install only after manual review and backup, then verify restart, heartbeat, cooldown and rollback on Redmi 15C.
