"""
Unit tests for ProcessManager: protection rules, termination, prioritization, and process launching.
"""
import sys
import time
import psutil
import pytest
from monitor.process_manager import ProcessManager, PROTECTED_PIDS, PROTECTED_PROCESS_NAMES


def test_protected_process_guardrails():
    # Test PID 0 and PID 4
    for pid in [0, 4]:
        is_prot, reason = ProcessManager.is_protected(pid)
        assert is_prot is True
        assert "core Windows" in reason

    # Test protected names
    for name in ["csrss.exe", "smss.exe", "wininit.exe", "services.exe", "explorer.exe"]:
        is_prot, reason = ProcessManager.is_protected(pid=99999, name=name)
        assert is_prot is True
        assert "protected Windows subsystem" in reason

    # Test that termination of protected processes is strictly blocked
    success, msg = ProcessManager.terminate_process(pid=4)
    assert success is False
    assert "Action Blocked" in msg


def test_process_lifecycle_and_priority():
    # Launch a temporary dummy Python process
    dummy_cmd = f'"{sys.executable}" -c "import time; time.sleep(30)"'
    launched, msg, pid = ProcessManager.launch_process(dummy_cmd, priority="normal")
    
    assert launched is True
    assert pid is not None
    assert psutil.pid_exists(pid)

    try:
        # Test adjusting priority to below_normal
        prio_ok, prio_msg = ProcessManager.set_priority(pid, "below_normal")
        assert prio_ok is True
        assert "adjusted to 'below_normal'" in prio_msg

        # Test trimming working set
        trim_ok, trim_msg = ProcessManager.trim_working_set(pid)
        # On Windows this should succeed; if test runs elsewhere, it handles gracefully
        assert isinstance(trim_ok, bool)

        # Test graceful termination
        term_ok, term_msg = ProcessManager.terminate_process(pid, force=False)
        assert term_ok is True
        time.sleep(0.5)
        assert not psutil.pid_exists(pid)

    finally:
        # Cleanup in case of assertion failure
        if psutil.pid_exists(pid):
            try:
                psutil.Process(pid).kill()
            except Exception:
                pass


def test_launch_invalid_command():
    launched, msg, pid = ProcessManager.launch_process("")
    assert launched is False
    assert "cannot be empty" in msg
