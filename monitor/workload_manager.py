"""
WorkloadManager manages synthetic stress testing and simulation processes.
Ensures workloads run in detached OS background processes that persist across Streamlit reruns
and tab transitions without blocking the UI thread.
"""
import os
import sys
import time
import subprocess
import logging
import tempfile
from pathlib import Path
from typing import Optional, Dict, Any, Tuple
import psutil

logger = logging.getLogger("WorkloadManager")


class WorkloadManager:
    """Singleton manager for background stress simulation workloads."""

    _active_proc: Optional[subprocess.Popen] = None
    _active_pid: Optional[int] = None
    _active_mode: Optional[str] = None
    _start_time: float = 0.0
    _duration: float = 0.0
    _hold: float = 0.0
    _status: str = "IDLE"  # "IDLE", "RUNNING", "COMPLETED", "STOPPED", "FAILED"
    _log_file: Optional[str] = None
    _last_error: Optional[str] = None
    _log_handle = None
    _finished_pid: Optional[int] = None

    @classmethod
    def is_running(cls) -> bool:
        """Returns True if a background workload process is actively running."""
        if not cls._active_pid:
            return False

        if psutil.pid_exists(cls._active_pid):
            try:
                p = psutil.Process(cls._active_pid)
                if p.is_running() and p.status() != psutil.STATUS_ZOMBIE:
                    return True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        # If PID is no longer running, update state and clean up file handles
        if cls._status == "RUNNING":
            total_duration = cls._duration + (cls._hold if cls._active_mode == "memory_leak" else 0.0)
            elapsed = time.time() - cls._start_time if cls._start_time else 0.0
            if elapsed >= max(1.0, total_duration - 2.0):
                cls._status = "COMPLETED"
            else:
                cls._status = "STOPPED"

        if cls._log_handle and cls._log_handle != subprocess.DEVNULL:
            try:
                cls._log_handle.close()
            except Exception:
                pass
            cls._log_handle = None

        cls._finished_pid = cls._active_pid
        cls._active_pid = None
        cls._active_proc = None
        return False

    @classmethod
    def get_active_pid(cls) -> Optional[int]:
        """Returns the PID of the active simulation process, or None if not running."""
        if cls.is_running():
            return cls._active_pid
        return None

    @classmethod
    def get_active_mode(cls) -> Optional[str]:
        """Returns the scenario mode of the active simulation, or None if not running."""
        if cls.is_running():
            return cls._active_mode
        return None

    @classmethod
    def start_workload(cls, mode: str, duration: int = 20, threads: int = 4, hold: int = 15) -> Tuple[bool, str, Optional[int]]:
        """
        Launches a workload simulation in a detached background OS process.
        Returns (success: bool, message: str, pid: Optional[int]).
        """
        if cls.is_running():
            return False, f"A simulation ({cls._active_mode}, PID {cls._active_pid}) is already running. Please stop it first.", cls._active_pid

        from config import BASE_DIR
        script_path = str(Path(BASE_DIR) / "tools" / "workload_simulator.py")
        if not os.path.exists(script_path):
            return False, f"Simulator script not found at {script_path}", None

        cmd = [
            sys.executable,
            "-u",
            script_path,
            "--mode", mode,
            "--duration", str(duration)
        ]
        if mode == "cpu":
            cmd.extend(["--threads", str(threads)])
        elif mode == "memory_leak":
            cmd.extend(["--hold", str(hold)])

        # Prepare dedicated log file in temporary directory
        log_path = os.path.join(tempfile.gettempdir(), f"oscp_workload_{mode}_{int(time.time())}.log")
        try:
            log_handle = open(log_path, "w", encoding="utf-8")
        except Exception as e:
            log_handle = subprocess.DEVNULL
            log_path = None

        creationflags = 0
        if sys.platform == "win32":
            # CREATE_NEW_PROCESS_GROUP detaches console signals so the child survives Streamlit script reruns
            creationflags = subprocess.CREATE_NEW_PROCESS_GROUP

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                creationflags=creationflags,
                cwd=str(BASE_DIR)
            )

            cls._active_proc = proc
            cls._active_pid = proc.pid
            cls._active_mode = mode
            cls._duration = float(duration)
            cls._hold = float(hold if mode == "memory_leak" else 0)
            cls._start_time = time.time()
            cls._status = "RUNNING"
            cls._log_file = log_path
            cls._log_handle = log_handle
            cls._last_error = None

            logger.info(f"Started background workload '{mode}' (PID: {proc.pid}) for {duration}s.")
            return True, f"Successfully started '{mode}' simulation in background (PID: {proc.pid}) for {duration}s.", proc.pid

        except Exception as e:
            cls._status = "FAILED"
            cls._last_error = str(e)
            logger.error(f"Failed to start workload: {e}", exc_info=True)
            return False, f"Failed to start workload simulation: {e}", None

    @classmethod
    def get_status(cls) -> Dict[str, Any]:
        """Returns the current state, progress, and telemetry of the simulation."""
        now = time.time()
        running = cls.is_running()
        live_proc_info = None

        target_pid = cls._active_pid or getattr(cls, "_finished_pid", None)

        if running and cls._active_pid and psutil.pid_exists(cls._active_pid):
            try:
                p = psutil.Process(cls._active_pid)
                with p.oneshot():
                    mem = p.memory_info()
                    live_proc_info = {
                        "cpu_percent": round(p.cpu_percent(), 1),
                        "rss_mb": round(mem.rss / (1024 * 1024), 2),
                        "vms_mb": round(mem.vms / (1024 * 1024), 2),
                        "num_threads": p.num_threads(),
                        "status": p.status()
                    }
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        total_duration = cls._duration + (cls._hold if cls._active_mode == "memory_leak" else 0.0)
        elapsed = max(0.0, now - cls._start_time) if cls._start_time else 0.0
        remaining = max(0.0, total_duration - elapsed) if total_duration else 0.0

        phase = "idle"
        if running:
            if cls._active_mode == "memory_leak":
                phase = "leaking" if elapsed < cls._duration else "holding"
            else:
                phase = "active"

        return {
            "is_running": running,
            "status": cls._status,
            "pid": target_pid,
            "mode": cls._active_mode,
            "start_time": cls._start_time,
            "duration": cls._duration,
            "hold": cls._hold,
            "total_duration": total_duration,
            "elapsed_seconds": round(elapsed, 1),
            "remaining_seconds": round(remaining, 1),
            "progress": min(1.0, elapsed / total_duration) if total_duration > 0 else 0.0,
            "phase": phase,
            "live_metrics": live_proc_info,
            "log_file": cls._log_file,
            "last_error": cls._last_error
        }

    @classmethod
    def stop_workload(cls) -> Tuple[bool, str]:
        """Terminates the active workload simulation process and any spawned child threads."""
        pid = cls._active_pid
        if not pid:
            return False, "No active workload simulation to stop."

        stopped = False
        try:
            if psutil.pid_exists(pid):
                p = psutil.Process(pid)
                # Terminate any child processes first
                for child in p.children(recursive=True):
                    try:
                        child.kill()
                    except Exception:
                        pass
                p.kill()
                stopped = True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            stopped = True

        if cls._log_handle and cls._log_handle != subprocess.DEVNULL:
            try:
                cls._log_handle.close()
            except Exception:
                pass
            cls._log_handle = None

        cls._status = "STOPPED"
        cls._finished_pid = pid
        cls._active_proc = None
        cls._active_pid = None
        logger.info(f"Workload simulation (PID {pid}) stopped by user.")
        return True, f"Simulation (PID {pid}) stopped successfully."

    @classmethod
    def get_recent_logs(cls, lines: int = 15) -> str:
        """Reads recent log entries from the simulation's log file."""
        if not cls._log_file or not os.path.exists(cls._log_file):
            return "No log output available."

        try:
            with open(cls._log_file, "r", encoding="utf-8", errors="replace") as f:
                all_lines = f.readlines()
                return "".join(all_lines[-lines:])
        except Exception as e:
            return f"Error reading logs: {e}"
