"""
ProcessManager provides secure process control, lifecycle management,
priority throttling, working set trimming, and safety guardrails on Windows.
"""
import os
import sys
import time
import subprocess
import shlex
import logging
from typing import Tuple, Optional, Dict, Any, List
import psutil

logger = logging.getLogger("ProcessManager")

# Essential Windows core processes that should never be terminated
PROTECTED_PROCESS_NAMES = {
    "system",
    "system idle process",
    "registry",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "winlogon.exe",
    "fontdrvhost.exe",
    "dwm.exe",
    "spoolsv.exe",
    "sihost.exe",
    "taskhostw.exe",
    "explorer.exe",  # Protected by default to prevent UI shell crash
}

PROTECTED_PIDS = {0, 4}


class ProcessManager:
    """Manages process termination, prioritization, working set trimming, and execution."""

    @classmethod
    def get_monitor_pids(cls) -> set:
        """Returns a set of process IDs for the active OS Monitor runtime (excludes spawned child workloads)."""
        monitor_pids = {os.getpid()}
        try:
            current_proc = psutil.Process(os.getpid())
            parent = current_proc.parent()
            if parent and "python" in parent.name().lower():
                # Check if parent is streamlit runner
                cmd = " ".join(parent.cmdline()).lower()
                if "streamlit" in cmd:
                    monitor_pids.add(parent.pid)
        except Exception:
            pass
        return monitor_pids

    @classmethod
    def is_self_process(cls, pid: int) -> bool:
        """Returns True if the process PID belongs to the active OS Monitor."""
        return pid in cls.get_monitor_pids()

    @classmethod
    def is_protected(cls, pid: int, name: Optional[str] = None) -> Tuple[bool, str]:
        """
        Determines whether a process is an essential Windows OS component or the active monitor.
        Returns (is_protected, reason).
        """
        if pid in PROTECTED_PIDS:
            return True, f"PID {pid} is a core Windows kernel process (PID 0/4)."

        # Protect current Python monitor and related runtime processes from terminating themselves
        if cls.is_self_process(pid):
            return True, "Cannot terminate the active OS Monitor process (Self-Protection Active)."

        proc_name = name
        if not proc_name:
            try:
                proc = psutil.Process(pid)
                proc_name = proc.name()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                return False, ""

        if proc_name and proc_name.lower() in PROTECTED_PROCESS_NAMES:
            return True, f"Process '{proc_name}' is a protected Windows subsystem component."

        return False, ""

    @classmethod
    def terminate_process(cls, pid: int, force: bool = False) -> Tuple[bool, str]:
        """
        Gracefully terminates or forcefully kills a process with timeout handling.
        Returns (success: bool, message: str).
        """
        protected, reason = cls.is_protected(pid)
        if protected:
            return False, f"Action Blocked: {reason}"

        try:
            p = psutil.Process(pid)
            proc_name = p.name()

            if force:
                p.kill()
                return True, f"Successfully force-killed process '{proc_name}' (PID: {pid})."

            # Graceful termination
            p.terminate()
            try:
                p.wait(timeout=2.0)
                return True, f"Successfully terminated process '{proc_name}' (PID: {pid})."
            except psutil.TimeoutExpired:
                # Fallback to kill if graceful termination hangs
                p.kill()
                return True, f"Process '{proc_name}' (PID: {pid}) did not exit gracefully and was force-killed."

        except psutil.NoSuchProcess:
            return True, f"Process (PID: {pid}) has already exited."
        except psutil.AccessDenied:
            return False, f"Access Denied: Insufficient administrator privileges to terminate PID {pid}."
        except Exception as e:
            return False, f"Error terminating PID {pid}: {str(e)}"

    @classmethod
    def set_priority(cls, pid: int, priority_level: str) -> Tuple[bool, str]:
        """
        Adjusts process CPU scheduling priority to throttle runaway processes.
        priority_level: 'idle', 'below_normal', 'normal', 'above_normal', 'high'
        """
        protected, reason = cls.is_protected(pid)
        if protected and priority_level in ['idle', 'below_normal']:
            return False, f"Cannot throttle protected process: {reason}"

        level = priority_level.lower()
        try:
            p = psutil.Process(pid)
            proc_name = p.name()

            if os.name == 'nt':
                # Windows priority mapping
                prio_map = {
                    'idle': psutil.IDLE_PRIORITY_CLASS,
                    'below_normal': psutil.BELOW_NORMAL_PRIORITY_CLASS,
                    'normal': psutil.NORMAL_PRIORITY_CLASS,
                    'above_normal': psutil.ABOVE_NORMAL_PRIORITY_CLASS,
                    'high': psutil.HIGH_PRIORITY_CLASS
                }
                if level not in prio_map:
                    return False, f"Unknown priority level: '{priority_level}'"
                p.nice(prio_map[level])
            else:
                # POSIX nice mapping
                prio_map = {
                    'idle': 19,
                    'below_normal': 10,
                    'normal': 0,
                    'above_normal': -5,
                    'high': -10
                }
                if level not in prio_map:
                    return False, f"Unknown priority level: '{priority_level}'"
                p.nice(prio_map[level])

            return True, f"Priority for '{proc_name}' (PID: {pid}) adjusted to '{priority_level}'."

        except psutil.NoSuchProcess:
            return False, f"Process PID {pid} not found."
        except psutil.AccessDenied:
            return False, f"Access Denied: Insufficient administrator privileges to alter priority for PID {pid}."
        except Exception as e:
            return False, f"Failed to adjust priority for PID {pid}: {str(e)}"

    @classmethod
    def trim_working_set(cls, pid: int) -> Tuple[bool, str]:
        """
        Empties process working set on Windows, flushing non-essential memory pages to disk.
        Returns (success: bool, message: str).
        """
        if os.name != 'nt':
            return False, "Working set trimming is only supported on Windows operating systems."

        try:
            import ctypes
            from ctypes import wintypes

            # PROCESS_SET_QUOTA (0x0100) | PROCESS_QUERY_INFORMATION (0x0400)
            PROCESS_QUERY_INFORMATION = 0x0400
            PROCESS_SET_QUOTA = 0x0100
            h_process = ctypes.windll.kernel32.OpenProcess(
                PROCESS_QUERY_INFORMATION | PROCESS_SET_QUOTA,
                False,
                pid
            )
            if not h_process:
                return False, f"Could not acquire process handle for PID {pid}."

            res = ctypes.windll.psapi.EmptyWorkingSet(h_process)
            ctypes.windll.kernel32.CloseHandle(h_process)

            if res:
                return True, f"Successfully trimmed working set for PID {pid}."
            else:
                return False, f"EmptyWorkingSet returned failure for PID {pid}."

        except Exception as e:
            return False, f"Working set trim failed: {str(e)}"

    @classmethod
    def restart_process(cls, pid: int) -> Tuple[bool, str, Optional[int]]:
        """
        Captures the command line of an active process, terminates it, and restarts it.
        Returns (success: bool, message: str, new_pid: Optional[int]).
        """
        protected, reason = cls.is_protected(pid)
        if protected:
            return False, f"Action Blocked: {reason}", None

        try:
            p = psutil.Process(pid)
            proc_name = p.name()
            cmdline = p.cmdline()
            cwd = None
            try:
                cwd = p.cwd()
            except (psutil.AccessDenied, Exception):
                cwd = None

            if not cmdline:
                return False, f"Could not extract command line for '{proc_name}' (PID: {pid}).", None

            # Terminate original
            term_ok, term_msg = cls.terminate_process(pid, force=True)
            if not term_ok:
                return False, f"Could not terminate existing process: {term_msg}", None

            # Give a brief pause for file locks to release
            time.sleep(0.5)

            # Spawn new process
            new_proc = subprocess.Popen(cmdline, cwd=cwd, shell=False)
            return True, f"Successfully restarted '{proc_name}'. New PID: {new_proc.pid}.", new_proc.pid

        except psutil.NoSuchProcess:
            return False, f"Process PID {pid} not found.", None
        except psutil.AccessDenied:
            return False, f"Access Denied: Cannot inspect or restart PID {pid}.", None
        except Exception as e:
            return False, f"Failed to restart PID {pid}: {str(e)}", None

    @classmethod
    def launch_process(cls, command: str, priority: str = "normal") -> Tuple[bool, str, Optional[int]]:
        """
        Launches a new application or command, optionally setting its initial priority.
        Returns (success: bool, message: str, pid: Optional[int]).
        """
        if not command or not command.strip():
            return False, "Command cannot be empty.", None

        cmd_clean = command.strip()
        try:
            # Launch via subprocess
            proc = subprocess.Popen(cmd_clean, shell=True)
            new_pid = proc.pid

            # Apply priority if non-normal
            if priority and priority.lower() != "normal":
                time.sleep(0.1)
                cls.set_priority(new_pid, priority)

            return True, f"Successfully launched process (PID: {new_pid}).", new_pid
        except Exception as e:
            return False, f"Failed to launch command '{cmd_clean}': {str(e)}", None
