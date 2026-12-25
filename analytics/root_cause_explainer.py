"""
Root-Cause Diagnostic Engine that answers 'Why is this load happening?'
Provides attribution analysis, contention breakdown, and actionable remediation advice.
"""
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
import psutil


@dataclass
class RootCauseDiagnosis:
    """Detailed diagnostic explanation of system resource contention."""
    bottleneck_type: str = "NONE"
    primary_driver: str = "Nominal System State"
    why_it_happened: str = "All hardware subsystems are operating within acceptable thresholds."
    contributing_factors: List[str] = field(default_factory=list)
    recommended_action: str = "No remediation needed."
    action_type: str = "NO_ACTION"  # "KILL_PROCESS", "LOWER_PRIORITY", "TRIM_MEMORY", "NO_ACTION"
    target_pid: Optional[int] = None
    target_name: Optional[str] = None
    urgency: str = "LOW"  # "LOW", "MODERATE", "HIGH", "CRITICAL"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bottleneck_type": self.bottleneck_type,
            "primary_driver": self.primary_driver,
            "why_it_happened": self.why_it_happened,
            "contributing_factors": self.contributing_factors,
            "recommended_action": self.recommended_action,
            "action_type": self.action_type,
            "target_pid": self.target_pid,
            "target_name": self.target_name,
            "urgency": self.urgency
        }


class RootCauseExplainer:
    """Analyzes system metrics and process profiles to explain root causes and suggest solutions."""

    @classmethod
    def diagnose(
        cls,
        bottleneck_result: Any,
        sys_metrics: Optional[Dict[str, Any]] = None,
        proc_metrics: Optional[List[Dict[str, Any]]] = None
    ) -> RootCauseDiagnosis:
        """Generates a root-cause diagnosis from bottleneck results and active telemetry."""
        sys_metrics = sys_metrics or {}
        proc_metrics = proc_metrics or []
        b_type = getattr(bottleneck_result, "primary_bottleneck", "NONE")
        severity = getattr(bottleneck_result, "severity", "NORMAL")
        culprits = getattr(bottleneck_result, "culprit_processes", [])

        if b_type == "NONE":
            return RootCauseDiagnosis()

        # Sort processes for quick reference
        by_cpu = sorted(proc_metrics, key=lambda x: float(x.get("cpu_percent", 0.0)), reverse=True)
        by_mem = sorted(proc_metrics, key=lambda x: float(x.get("memory_percent", 0.0)), reverse=True)
        by_io = sorted(
            proc_metrics,
            key=lambda x: float(x.get("read_mbs", 0.0)) + float(x.get("write_mbs", 0.0)),
            reverse=True
        )

        # Identify monitor and protected processes
        try:
            from monitor.process_manager import ProcessManager
            monitor_pids = ProcessManager.get_monitor_pids()
        except Exception:
            monitor_pids = set()

        factors: List[str] = []

        # 1. CPU Contention Diagnosis
        if b_type in ["CPU_BOUND", "RUNAWAY_PROCESS"]:
            # Prefer culprits explicitly identified by bottleneck engine
            top_p = culprits[0] if culprits else (by_cpu[0] if by_cpu else {})
            top_pid = top_p.get("pid")
            top_name = top_p.get("name", "Unknown Process")
            top_cpu = float(top_p.get("cpu_percent", 0.0))
            sys_cpu = float(sys_metrics.get("cpu_percent", 0.0))
            cpu_cores = sys_metrics.get("cpu_cores", [])

            is_self = (top_pid in monitor_pids) or top_p.get("is_self", False)
            is_prot, prot_reason = (False, "")
            try:
                from monitor.process_manager import ProcessManager
                if top_pid:
                    is_prot, prot_reason = ProcessManager.is_protected(top_pid, top_name)
            except Exception:
                pass

            # If load is predominantly monitor telemetry under normal system conditions
            if is_self and sys_cpu < 70.0:
                return RootCauseDiagnosis(
                    bottleneck_type="NONE",
                    primary_driver="Active Telemetry Engine",
                    why_it_happened=f"Overall CPU utilization is nominal at {sys_cpu:.1f}%. Temporary compute activity in '{top_name}' reflects standard internal telemetry collection and UI refresh cycles.",
                    contributing_factors=[
                        f"Monitoring process '{top_name}' (PID: {top_pid}) is collecting metrics.",
                        f"System processor headroom is healthy with {100.0 - sys_cpu:.1f}% idle capacity."
                    ],
                    recommended_action="System operates within nominal baseline. No administrative remediation needed.",
                    action_type="NO_ACTION",
                    target_pid=None,
                    target_name=top_name,
                    urgency="LOW"
                )

            attribution_pct = round((top_cpu / max(sys_cpu, 1.0)) * 100.0, 1)
            pegged_cores = [f"Core {i} ({c:.1f}%)" for i, c in enumerate(cpu_cores) if c >= 90.0]

            factors.append(f"Top consumer '{top_name}' (PID: {top_pid}) is utilizing {top_cpu:.1f}% CPU.")
            if attribution_pct <= 100.0:
                factors.append(f"This process accounts for ~{attribution_pct:.0f}% of total active processor workload.")
            if pegged_cores:
                factors.append(f"Saturated processor cores: {', '.join(pegged_cores[:3])}.")

            threads = top_p.get("num_threads", 1)
            factors.append(f"Process has {threads} active worker threads.")

            why_text = (
                f"Overall CPU load reached {sys_cpu:.1f}%. The primary driver is '{top_name}' (PID: {top_pid}), "
                f"which accounts for {attribution_pct:.0f}% of active compute cycles across {threads} thread(s)."
            )

            # Calibrated Urgency
            if sys_cpu >= 90.0:
                urgency = "CRITICAL"
            elif sys_cpu >= 75.0:
                urgency = "HIGH"
            elif sys_cpu >= 50.0:
                urgency = "MODERATE"
            else:
                urgency = "LOW"

            if is_prot:
                rec_action = f"Process '{top_name}' is a protected Windows subsystem. Do not terminate; verify if dependent services are causing background queueing."
                action_type = "NO_ACTION"
            elif sys_cpu >= 90.0:
                rec_action = f"Terminate '{top_name}' (PID {top_pid}) or throttle priority to restore CPU headroom."
                action_type = "KILL_PROCESS"
            else:
                rec_action = f"Throttle CPU priority of '{top_name}' (PID {top_pid}) to 'Below Normal' to balance workload distribution."
                action_type = "LOWER_PRIORITY"

            return RootCauseDiagnosis(
                bottleneck_type=b_type,
                primary_driver=f"Heavy compute saturation by '{top_name}'",
                why_it_happened=why_text,
                contributing_factors=factors,
                recommended_action=rec_action,
                action_type=action_type,
                target_pid=top_pid if not is_prot else None,
                target_name=top_name,
                urgency=urgency
            )

        # 2. Memory Exhaustion / Paging Diagnosis
        elif b_type in ["MEMORY_EXHAUSTION", "SWAP_THRASHING"]:
            top_p = culprits[0] if culprits else (by_mem[0] if by_mem else {})
            top_pid = top_p.get("pid")
            top_name = top_p.get("name", "Unknown Process")
            top_mem_pct = float(top_p.get("memory_percent", 0.0))
            top_rss_mb = float(top_p.get("memory_rss_mb", 0.0))
            ram_pct = float(sys_metrics.get("memory_percent", 0.0))
            swap_pct = float(sys_metrics.get("swap_percent", 0.0))
            avail_mb = float(sys_metrics.get("memory_available_mb", 0.0))

            factors.append(f"Total RAM usage is at {ram_pct:.1f}% ({avail_mb:.0f} MB physical RAM available).")
            factors.append(f"Top consumer '{top_name}' (PID: {top_pid}) allocates {top_rss_mb:.0f} MB ({top_mem_pct:.1f}% of physical RAM).")
            if swap_pct >= 20.0:
                factors.append(f"Pagefile utilization is at {swap_pct:.1f}%, indicating active secondary memory paging.")

            why_text = (
                f"Physical RAM commitment reached {ram_pct:.1f}%. '{top_name}' (PID: {top_pid}) holds "
                f"{top_rss_mb:.0f} MB in its working set. Memory pressure has forced the kernel to initiate "
                f"pagefile swap operations ({swap_pct:.1f}% swap utilized), increasing I/O latency."
            )

            is_prot = False
            try:
                from monitor.process_manager import ProcessManager
                if top_pid:
                    is_prot, _ = ProcessManager.is_protected(top_pid, top_name)
            except Exception:
                pass

            if is_prot:
                rec_action = f"Trim working set memory for '{top_name}' (PID {top_pid}) to release unused resident pages safely."
                action_type = "TRIM_MEMORY"
            elif ram_pct >= 92.0:
                rec_action = f"Trim working set or terminate '{top_name}' (PID {top_pid}) to recover {top_rss_mb:.0f} MB of RAM."
                action_type = "KILL_PROCESS"
            else:
                rec_action = f"Trim working set for '{top_name}' (PID {top_pid}) to reclaim unreferenced pages."
                action_type = "TRIM_MEMORY"

            return RootCauseDiagnosis(
                bottleneck_type=b_type,
                primary_driver=f"Memory saturation led by '{top_name}'",
                why_it_happened=why_text,
                contributing_factors=factors,
                recommended_action=rec_action,
                action_type=action_type,
                target_pid=top_pid,
                target_name=top_name,
                urgency="CRITICAL" if ram_pct >= 92.0 else ("HIGH" if ram_pct >= 85.0 else "MODERATE")
            )

        # 3. Disk I/O Saturation Diagnosis
        elif b_type == "DISK_IO_BOTTLENECK":
            read_mbs = float(sys_metrics.get("disk_read_mbs", 0.0))
            write_mbs = float(sys_metrics.get("disk_write_mbs", 0.0))
            total_io = read_mbs + write_mbs

            top_p = by_io[0] if by_io else {}
            top_pid = top_p.get("pid")
            top_name = top_p.get("name", "Unknown Process")
            p_read = float(top_p.get("read_mbs", 0.0))
            p_write = float(top_p.get("write_mbs", 0.0))

            factors.append(f"Combined Disk Throughput: {total_io:.1f} MB/s (Read: {read_mbs:.1f} MB/s, Write: {write_mbs:.1f} MB/s).")
            if top_pid:
                factors.append(f"Primary storage I/O generator: '{top_name}' (PID: {top_pid}) transferring {p_read + p_write:.1f} MB/s.")

            why_text = (
                f"Disk I/O throughput reached {total_io:.1f} MB/s. "
                f"Storage queue saturation may introduce latency to active read/write system calls."
            )

            rec_action = f"Inspect active file operations or throttle '{top_name}' (PID: {top_pid})." if top_pid else "Wait for pending disk I/O flush operations to complete."

            return RootCauseDiagnosis(
                bottleneck_type=b_type,
                primary_driver="Storage bus queue saturation",
                why_it_happened=why_text,
                contributing_factors=factors,
                recommended_action=rec_action,
                action_type="KILL_PROCESS" if (top_pid and total_io >= 75.0) else "NO_ACTION",
                target_pid=top_pid,
                target_name=top_name,
                urgency="CRITICAL" if total_io >= 100.0 else ("HIGH" if total_io >= 50.0 else "MODERATE")
            )

        # 4. Thread Contention / Explosion Diagnosis
        elif b_type == "THREAD_CONTENTION":
            threads = int(sys_metrics.get("thread_count", 0))
            top_thread_p = sorted(proc_metrics, key=lambda x: int(x.get("num_threads", 1)), reverse=True)[0] if proc_metrics else {}
            top_pid = top_thread_p.get("pid")
            top_name = top_thread_p.get("name", "Unknown Process")
            p_threads = int(top_thread_p.get("num_threads", 0))

            factors.append(f"Active system-wide thread count: {threads} (Safe operating baseline: < 2500).")
            if top_pid:
                factors.append(f"Process with largest thread pool: '{top_name}' (PID: {top_pid}) maintaining {p_threads} threads.")

            why_text = (
                f"System thread concurrency reached {threads}. Excess active threads increase Windows kernel "
                f"context-switching overhead, allocating processor time to scheduling state rather than executing application code."
            )

            rec_action = f"Restart or inspect thread management in '{top_name}' (PID: {top_pid}) to clean up orphaned threads."

            return RootCauseDiagnosis(
                bottleneck_type=b_type,
                primary_driver="Thread pool & context-switch contention",
                why_it_happened=why_text,
                contributing_factors=factors,
                recommended_action=rec_action,
                action_type="KILL_PROCESS" if threads >= 3500 else "NO_ACTION",
                target_pid=top_pid,
                target_name=top_name,
                urgency="CRITICAL" if threads >= 3500 else "HIGH"
            )

        # Generic fallback
        return RootCauseDiagnosis(
            bottleneck_type=b_type,
            primary_driver=b_type.replace('_', ' ').title(),
            why_it_happened=getattr(bottleneck_result, "summary", "Resource constraint detected."),
            contributing_factors=getattr(bottleneck_result, "active_issues", []),
            recommended_action="Inspect active process loads in the Process Explorer tab.",
            action_type="NO_ACTION",
            urgency=severity
        )

    @classmethod
    def explain_memory_leak(cls, leak_candidate: Any, sys_metrics: Dict[str, Any]) -> Dict[str, Any]:
        """Calculates projected time to RAM exhaustion and explains leak mechanics."""
        avail_mb = float(sys_metrics.get("memory_available_mb", 2048.0))
        growth_rate = getattr(leak_candidate, "growth_rate_mb_per_min", 1.0)
        pid = getattr(leak_candidate, "pid", 0)
        name = getattr(leak_candidate, "name", "unknown")
        r2 = getattr(leak_candidate, "r2_score", 0.8)
        growth_total = getattr(leak_candidate, "total_growth_mb", 0.0)

        # Projected exhaustion time
        minutes_left = round(avail_mb / max(growth_rate, 0.01), 1) if growth_rate > 0 else 999.0

        explanation = (
            f"Process '{name}' (PID: {pid}) exhibits a continuous linear rise in Resident Memory (RSS) "
            f"with statistical linearity R² = {r2:.2f}. Over recent monitoring, it consumed an additional "
            f"{growth_total:.1f} MB at a rate of ~{growth_rate:.2f} MB/min without releasing garbage-collected heap."
        )

        exhaustion_warning = (
            f"At this trajectory, remaining physical RAM ({avail_mb:.0f} MB) will be depleted in approximately "
            f"**{minutes_left:.0f} minutes** if not remediated."
        )

        return {
            "pid": pid,
            "name": name,
            "growth_rate_mb_per_min": growth_rate,
            "minutes_until_exhaustion": minutes_left,
            "explanation": explanation,
            "exhaustion_warning": exhaustion_warning,
            "recommended_action": f"Terminate or restart '{name}' (PID: {pid}) to release allocated heap."
        }
