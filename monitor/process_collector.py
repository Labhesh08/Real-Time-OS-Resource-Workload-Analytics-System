"""
ProcessCollector monitors running processes and collects CPU, memory, thread, and I/O metrics.
"""
import time
from typing import List, Dict, Any, Optional
import psutil

class ProcessCollector:
    """Collects telemetry for running operating system processes with non-blocking timing."""

    def __init__(self, top_n: int = 40):
        self.top_n = top_n
        self.last_proc_io: Dict[int, Any] = {}
        self.last_proc_time: Dict[int, float] = {}

    def collect_top_processes(self) -> List[Dict[str, Any]]:
        """
        Collects top processes ordered by CPU and memory consumption.
        Optimized with two-pass evaluation to avoid unnecessary blocking syscalls.
        """
        current_time = time.time()
        procs: List[Dict[str, Any]] = []

        # Identify self monitor PIDs
        try:
            from monitor.process_manager import ProcessManager
            monitor_pids = ProcessManager.get_monitor_pids()
        except Exception:
            monitor_pids = set()

        # Cache total memory for fast percentage calculation
        try:
            total_ram = psutil.virtual_memory().total
        except Exception:
            total_ram = 1

        # Identify active workload simulator PID if any
        active_sim_pid = None
        try:
            from monitor.workload_manager import WorkloadManager
            active_sim_pid = WorkloadManager.get_active_pid()
        except Exception:
            pass

        # Fast Pass 1: Gather core identifiers, CPU%, and memory in a single iteration
        for p in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_info']):
            try:
                info = p.info
                pid = info['pid']
                if pid == 0:  # System idle process on Windows
                    continue

                mem_info = info.get('memory_info')
                rss_mb = round(mem_info.rss / (1024 * 1024), 2) if mem_info else 0.0
                vms_mb = round(mem_info.vms / (1024 * 1024), 2) if mem_info else 0.0
                cpu_pct = float(info.get('cpu_percent') or 0.0)
                mem_pct = round((mem_info.rss / total_ram * 100.0), 2) if (mem_info and total_ram > 0) else 0.0
                name = str(info.get('name') or 'unknown')

                # Identify workload simulator process clearly
                if active_sim_pid and pid == active_sim_pid:
                    name = "workload_simulator.py"

                procs.append({
                    "proc_ref": p,
                    "timestamp": current_time,
                    "pid": pid,
                    "name": name,
                    "cpu_percent": cpu_pct,
                    "memory_rss_mb": rss_mb,
                    "memory_vms_mb": vms_mb,
                    "memory_percent": mem_pct,
                    "num_threads": 1,
                    "status": "running",
                    "read_mbs": 0.0,
                    "write_mbs": 0.0,
                    "is_self": (pid in monitor_pids)
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

        # Sort to retain top processes by CPU and Memory
        n_cpu = max(15, min(self.top_n, 25))
        n_mem = max(10, min(self.top_n, 15))
        by_cpu = sorted(procs, key=lambda x: x["cpu_percent"], reverse=True)[:n_cpu]
        by_mem = sorted(procs, key=lambda x: x["memory_rss_mb"], reverse=True)[:n_mem]
        
        # Merge unique top consumers bounded by top_n
        merged_dict = {p["pid"]: p for p in by_cpu}
        for p in by_mem:
            if p["pid"] not in merged_dict and len(merged_dict) < self.top_n:
                merged_dict[p["pid"]] = p

        # Ensure active simulation process is always retained in top telemetry candidates
        if active_sim_pid and active_sim_pid not in merged_dict:
            for p in procs:
                if p["pid"] == active_sim_pid:
                    merged_dict[active_sim_pid] = p
                    break

        top_candidates = list(merged_dict.values())

        # Pass 2: Calculate threads and I/O rates selectively for top consumers
        for p_dict in top_candidates:
            p_ref = p_dict.pop("proc_ref", None)
            pid = p_dict["pid"]
            if p_ref:
                try:
                    p_dict["num_threads"] = p_ref.num_threads()
                except Exception:
                    pass

                try:
                    io = p_ref.io_counters()
                    if io:
                        prev_io = self.last_proc_io.get(pid)
                        prev_time = self.last_proc_time.get(pid)
                        if prev_io and prev_time:
                            dt = max(current_time - prev_time, 0.001)
                            read_mbs = round(max((io.read_bytes - prev_io.read_bytes) / (1024 * 1024) / dt, 0.0), 3)
                            write_mbs = round(max((io.write_bytes - prev_io.write_bytes) / (1024 * 1024) / dt, 0.0), 3)
                            p_dict["read_mbs"] = read_mbs
                            p_dict["write_mbs"] = write_mbs
                        self.last_proc_io[pid] = io
                        self.last_proc_time[pid] = current_time
                except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess, AttributeError):
                    pass

        # Clean stale cache entries
        current_pids = set(p["pid"] for p in procs)
        stale_pids = [pid for pid in self.last_proc_io if pid not in current_pids]
        for pid in stale_pids:
            self.last_proc_io.pop(pid, None)
            self.last_proc_time.pop(pid, None)

        return top_candidates

    @staticmethod
    def get_process_details(pid: int) -> Optional[Dict[str, Any]]:
        """Extracts comprehensive diagnostics for a single process using non-blocking calls."""
        try:
            p = psutil.Process(pid)
            mem = p.memory_info()
            cpu_pct = p.cpu_percent(interval=None)
            
            try:
                username = p.username()
            except Exception:
                username = "SYSTEM / Protected"

            try:
                cmd_parts = p.cmdline()
                cmdline = " ".join(cmd_parts) if cmd_parts else p.name()
            except Exception:
                cmdline = p.name()

            return {
                "pid": p.pid,
                "name": p.name(),
                "status": p.status(),
                "cpu_percent": float(cpu_pct or 0.0),
                "num_threads": p.num_threads(),
                "create_time": p.create_time(),
                "memory_rss_mb": round(mem.rss / (1024 * 1024), 2),
                "memory_vms_mb": round(mem.vms / (1024 * 1024), 2),
                "memory_percent": round(p.memory_percent(), 2),
                "username": username,
                "cmdline": cmdline
            }
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            return None
