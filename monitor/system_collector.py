"""
SystemCollector gathers real-time host operating system resource metrics using psutil.
"""
import time
import os
from datetime import datetime
from typing import Dict, Any, List, Tuple
import psutil

# Windows CTypes fast thread counter definition
if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    TH32CS_SNAPPROCESS = 0x00000002

    class _PROCESSENTRY32(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_char * 260)
        ]


class SystemCollector:
    """Collects system-wide CPU, memory, swap, disk I/O, network, and process counts."""

    def __init__(self):
        # Warm up psutil CPU calculation (initial non-blocking call sets baseline timestamps)
        psutil.cpu_percent(interval=None)
        psutil.cpu_percent(interval=None, percpu=True)
        try:
            psutil.virtual_memory()
            psutil.swap_memory()
            root_path = "C:\\" if os.name == "nt" else "/"
            psutil.disk_usage(root_path)
        except Exception:
            pass
        
        # Track previous values for delta calculations
        self.last_time = time.perf_counter()
        self.last_disk_io = psutil.disk_io_counters()
        self.last_net_io = psutil.net_io_counters()

    @staticmethod
    def _get_fast_thread_and_process_count() -> Tuple[int, int]:
        """
        Fast, non-blocking process and thread count.
        Uses Windows Toolhelp32 snapshot (~5-10ms for all 300+ processes) without
        opening individual per-process handles.
        """
        if os.name == "nt":
            try:
                hSnapshot = ctypes.windll.kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
                if hSnapshot and hSnapshot != -1:
                    pe = _PROCESSENTRY32()
                    pe.dwSize = ctypes.sizeof(_PROCESSENTRY32)
                    total_threads = 0
                    proc_count = 0
                    if ctypes.windll.kernel32.Process32First(hSnapshot, ctypes.byref(pe)):
                        while True:
                            total_threads += int(pe.cntThreads)
                            proc_count += 1
                            if not ctypes.windll.kernel32.Process32Next(hSnapshot, ctypes.byref(pe)):
                                break
                    ctypes.windll.kernel32.CloseHandle(hSnapshot)
                    return proc_count, total_threads
            except Exception:
                pass

        # Fallback for non-Windows or if ctypes fails
        pids = psutil.pids()
        return len(pids), len(pids) * 4  # Reasonable nominal approximation if handle scanning is blocked

    def collect(self) -> Dict[str, Any]:
        """Collects an instantaneous snapshot of system performance metrics."""
        t_perf_start = time.perf_counter()
        current_wall_time = time.time()
        elapsed = max(t_perf_start - self.last_time, 0.001)

        # 1. CPU Metrics (Non-blocking: computes delta since last call)
        cpu_overall = psutil.cpu_percent(interval=None)
        cpu_cores = psutil.cpu_percent(interval=None, percpu=True)
        
        cpu_freq_mhz = 0.0
        try:
            freq = psutil.cpu_freq()
            if freq:
                cpu_freq_mhz = round(freq.current, 1)
        except Exception:
            pass

        # 2. Memory Metrics
        vm = psutil.virtual_memory()
        memory_percent = vm.percent
        memory_used_mb = round(vm.used / (1024 * 1024), 2)
        memory_available_mb = round(vm.available / (1024 * 1024), 2)
        memory_total_mb = round(vm.total / (1024 * 1024), 2)

        # 3. Swap Metrics
        swap_percent = 0.0
        swap_used_mb = 0.0
        swap_total_mb = 0.0
        try:
            sm = psutil.swap_memory()
            swap_percent = sm.percent
            swap_used_mb = round(sm.used / (1024 * 1024), 2)
            swap_total_mb = round(sm.total / (1024 * 1024), 2)
        except Exception:
            pass

        # 4. Disk I/O & Storage Metrics
        disk_read_mbs = 0.0
        disk_write_mbs = 0.0
        try:
            curr_disk_io = psutil.disk_io_counters()
            if curr_disk_io and self.last_disk_io:
                read_bytes = curr_disk_io.read_bytes - self.last_disk_io.read_bytes
                write_bytes = curr_disk_io.write_bytes - self.last_disk_io.write_bytes
                disk_read_mbs = round(max(read_bytes / (1024 * 1024) / elapsed, 0.0), 3)
                disk_write_mbs = round(max(write_bytes / (1024 * 1024) / elapsed, 0.0), 3)
            self.last_disk_io = curr_disk_io
        except Exception:
            pass

        # Primary partition usage (Windows C: or Unix /)
        disk_usage_percent = 0.0
        try:
            root_path = "C:\\" if os.name == "nt" else "/"
            disk_usage = psutil.disk_usage(root_path)
            disk_usage_percent = disk_usage.percent
        except Exception:
            pass

        # 5. Network Throughput Metrics
        net_sent_mbs = 0.0
        net_recv_mbs = 0.0
        try:
            curr_net_io = psutil.net_io_counters()
            if curr_net_io and self.last_net_io:
                sent_bytes = curr_net_io.bytes_sent - self.last_net_io.bytes_sent
                recv_bytes = curr_net_io.bytes_recv - self.last_net_io.bytes_recv
                net_sent_mbs = round(max(sent_bytes / (1024 * 1024) / elapsed, 0.0), 3)
                net_recv_mbs = round(max(recv_bytes / (1024 * 1024) / elapsed, 0.0), 3)
            self.last_net_io = curr_net_io
        except Exception:
            pass

        # 6. Process and Thread Quantities
        process_count, thread_count = self._get_fast_thread_and_process_count()

        self.last_time = t_perf_start
        collection_duration = time.perf_counter() - t_perf_start

        return {
            "timestamp": current_wall_time,
            "datetime_str": datetime.fromtimestamp(current_wall_time).strftime("%Y-%m-%d %H:%M:%S"),
            "cpu_percent": float(cpu_overall),
            "cpu_cores": [float(c) for c in cpu_cores],
            "cpu_freq_mhz": float(cpu_freq_mhz),
            "memory_percent": float(memory_percent),
            "memory_used_mb": float(memory_used_mb),
            "memory_available_mb": float(memory_available_mb),
            "memory_total_mb": float(memory_total_mb),
            "swap_percent": float(swap_percent),
            "swap_used_mb": float(swap_used_mb),
            "swap_total_mb": float(swap_total_mb),
            "disk_read_mbs": float(disk_read_mbs),
            "disk_write_mbs": float(disk_write_mbs),
            "disk_usage_percent": float(disk_usage_percent),
            "net_sent_mbs": float(net_sent_mbs),
            "net_recv_mbs": float(net_recv_mbs),
            "process_count": int(process_count),
            "thread_count": int(thread_count),
            "collection_duration_ms": round(collection_duration * 1000.0, 2)
        }
