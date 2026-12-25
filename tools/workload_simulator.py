"""
Workload Simulator & Stress Testing Utility
Used to trigger controlled system behaviors for testing & demonstrating:
- CPU bottlenecks & CPU-intensive workload classification
- Linear steady memory leaks (for MemoryLeakDetector verification)
- Disk I/O saturation
- Sudden anomaly bursts
"""
import sys
import time
import argparse
import threading
import tempfile
import os
import math

def simulate_cpu(duration: int = 15, thread_count: int = 4):
    """Generates heavy CPU utilization across multiple worker threads."""
    print(f"[SIMULATOR] Starting CPU stress ({thread_count} threads) for {duration} seconds...")
    stop_event = threading.Event()

    def cpu_worker():
        while not stop_event.is_set():
            # Heavy trigonometric and floating point computation
            _ = [math.sin(x) * math.cos(x) for x in range(10000)]

    threads = []
    for i in range(thread_count):
        t = threading.Thread(target=cpu_worker, name=f"CPUStressWorker-{i}")
        t.daemon = True
        t.start()
        threads.append(t)

    t_start = time.time()
    try:
        while time.time() - t_start < duration:
            elapsed = int(time.time() - t_start)
            remaining = duration - elapsed
            print(f"[SIMULATOR] CPU load running... {remaining}s remaining.", flush=True)
            time.sleep(1.0)
    finally:
        stop_event.set()
        for t in threads:
            t.join(timeout=1.0)
    print("\n[SIMULATOR] CPU simulation completed.")

def simulate_memory_leak(duration: int = 25, growth_rate_mb_per_step: float = 3.0, step_interval: float = 0.5, hold_seconds: float = 15.0):
    """Simulates linear monotonic memory growth to trigger MemoryLeakDetector ($R^2 > 0.95$)."""
    print(f"[SIMULATOR] Starting memory leak simulation (+{growth_rate_mb_per_step} MB every {step_interval}s) for {duration}s...")
    leak_storage = []
    chunk_bytes = int(growth_rate_mb_per_step * 1024 * 1024)

    t_start = time.time()
    step_num = 0
    try:
        while time.time() - t_start < duration:
            # Allocate and dirty new memory page to guarantee RSS growth
            buffer = bytearray(chunk_bytes)
            # Touch pages so OS commits them to RSS
            for offset in range(0, len(buffer), 4096):
                buffer[offset] = 42
            leak_storage.append(buffer)

            step_num += 1
            total_allocated_mb = len(leak_storage) * growth_rate_mb_per_step
            elapsed = time.time() - t_start
            print(f"[SIMULATOR] Leaked ~{total_allocated_mb:.1f} MB RSS in {elapsed:.1f}s (Step {step_num})...", flush=True)
            time.sleep(step_interval)
    finally:
        total_mb = len(leak_storage) * growth_rate_mb_per_step
        if hold_seconds > 0 and total_mb > 0:
            print(f"\n[SIMULATOR] Retaining {total_mb:.1f} MB allocated memory for {hold_seconds:.0f}s to allow inspection and leak detection...", flush=True)
            t_hold_start = time.time()
            while time.time() - t_hold_start < hold_seconds:
                time.sleep(1.0)
        leak_storage.clear()
        print("[SIMULATOR] Memory cleared and simulation completed.", flush=True)

def simulate_disk_io(duration: int = 15, block_size_mb: int = 16):
    """Generates continuous disk write and read activity to test disk bottlenecks."""
    print(f"[SIMULATOR] Starting Disk I/O stress ({block_size_mb} MB blocks) for {duration} seconds...")
    temp_dir = tempfile.gettempdir()
    temp_file = os.path.join(temp_dir, f"os_monitor_stress_{os.getpid()}.dat")
    payload = os.urandom(block_size_mb * 1024 * 1024)

    t_start = time.time()
    total_written_mb = 0
    try:
        while time.time() - t_start < duration:
            # Write block
            with open(temp_file, "wb") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())

            # Read block
            with open(temp_file, "rb") as f:
                _ = f.read()

            total_written_mb += block_size_mb
            elapsed = time.time() - t_start
            print(f"[SIMULATOR] Disk I/O churn: {total_written_mb} MB processed in {elapsed:.1f}s...", flush=True)
            time.sleep(0.1)
    finally:
        if os.path.exists(temp_file):
            try:
                os.remove(temp_file)
            except Exception:
                pass
        print("\n[SIMULATOR] Disk I/O simulation completed.")

def simulate_anomaly_burst(duration: int = 4):
    """Triggers an instantaneous multi-resource spike to trigger ML & Z-score alarms."""
    print(f"[SIMULATOR] Generating high-intensity sudden anomaly burst ({duration} seconds)...")
    # Quick memory burst
    mem = [bytearray(15 * 1024 * 1024) for _ in range(4)]
    for b in mem:
        for offset in range(0, len(b), 4096):
            b[offset] = 99

    # Quick CPU spin
    t_end = time.time() + float(duration)
    while time.time() < t_end:
        _ = [math.sqrt(i) for i in range(50000)]

    mem.clear()
    print("[SIMULATOR] Anomaly burst finished.")

def main():
    parser = argparse.ArgumentParser(description="Workload Simulator for OS Health & Performance Analytics")
    parser.add_argument("--mode", choices=["cpu", "memory_leak", "disk", "anomaly"], default="cpu",
                        help="Workload pattern to simulate")
    parser.add_argument("--duration", type=int, default=20,
                        help="Duration of simulation in seconds (default: 20)")
    parser.add_argument("--threads", type=int, default=4,
                        help="Number of threads for CPU stress")
    parser.add_argument("--hold", type=int, default=15,
                        help="Hold allocated memory for N seconds after memory leak (default: 15)")
    args = parser.parse_args()

    print(f"=== OS Analytics Workload Simulator [PID: {os.getpid()}] ===", flush=True)
    if args.mode == "cpu":
        simulate_cpu(duration=args.duration, thread_count=args.threads)
    elif args.mode == "memory_leak":
        simulate_memory_leak(duration=args.duration, hold_seconds=float(args.hold))
    elif args.mode == "disk":
        simulate_disk_io(duration=args.duration)
    elif args.mode == "anomaly":
        simulate_anomaly_burst(duration=args.duration)

if __name__ == "__main__":
    main()
