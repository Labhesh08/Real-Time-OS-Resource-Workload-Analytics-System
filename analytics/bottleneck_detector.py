"""
Bottleneck Detection Engine for identifying primary and secondary system resource constraints
and pinpointing culprit processes.
"""
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
import config

@dataclass
class BottleneckResult:
    """Represents the outcome of a multi-resource bottleneck analysis."""
    primary_bottleneck: str = "NONE"
    secondary_bottlenecks: List[str] = field(default_factory=list)
    severity: str = "NORMAL"  # "NORMAL", "WARNING", "CRITICAL"
    score_penalty: float = 0.0
    active_issues: List[str] = field(default_factory=list)
    culprit_processes: List[Dict[str, Any]] = field(default_factory=list)
    summary: str = "System resources operating within nominal limits."
    root_cause_explanation: str = ""
    recommended_action: str = ""
    action_type: str = "NO_ACTION"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "primary_bottleneck": self.primary_bottleneck,
            "secondary_bottlenecks": self.secondary_bottlenecks,
            "severity": self.severity,
            "score_penalty": self.score_penalty,
            "active_issues": self.active_issues,
            "culprit_processes": self.culprit_processes,
            "summary": self.summary,
            "root_cause_explanation": self.root_cause_explanation,
            "recommended_action": self.recommended_action,
            "action_type": self.action_type
        }

class BottleneckDetector:
    """
    Evaluates CPU, Memory, Disk I/O, Network, and Process/Thread contention
    to isolate the principal cause of system performance degradation.
    """

    def __init__(self):
        self.cpu_warn = config.CPU_BOTTLENECK_THRESHOLD
        self.cpu_crit = config.CPU_CRITICAL_THRESHOLD
        self.ram_warn = config.RAM_BOTTLENECK_THRESHOLD
        self.ram_crit = config.RAM_CRITICAL_THRESHOLD
        self.swap_warn = config.SWAP_WARNING_THRESHOLD
        self.swap_crit = config.SWAP_CRITICAL_THRESHOLD
        self.disk_io_thresh = config.DISK_IO_MB_THRESHOLD
        self.disk_busy_thresh = config.DISK_BUSY_THRESHOLD
        self.runaway_cpu = config.RUNAWAY_PROCESS_CPU_THRESHOLD
        self.thread_explosion = config.THREAD_EXPLOSION_THRESHOLD

    def analyze(
        self,
        sys_metrics: Optional[Dict[str, Any]] = None,
        proc_metrics: Optional[List[Dict[str, Any]]] = None
    ) -> BottleneckResult:
        """
        Analyzes instantaneous system metrics and top process records.
        Returns a BottleneckResult identifying the primary and secondary bottlenecks.
        """
        sys_metrics = sys_metrics or {}
        proc_metrics = proc_metrics or []
        pressures: Dict[str, float] = {}  # Normalized pressure scores [0.0 - 1.0+]
        issues: List[str] = []
        culprits: List[Dict[str, Any]] = []

        # 1. CPU Contention Analysis
        cpu_pct = float(sys_metrics.get("cpu_percent", 0.0))
        cpu_cores = sys_metrics.get("cpu_cores", [])
        
        # Check single-core pegging
        max_core = max(cpu_cores) if cpu_cores else cpu_pct
        cores_pegged = sum(1 for c in cpu_cores if c >= 95.0)
        min_overall_for_single_core = getattr(config, "SINGLE_CORE_CPU_MIN_OVERALL", 50.0)

        cpu_pressure = 0.0
        if cpu_pct >= self.cpu_crit:
            cpu_pressure = 1.0 + (cpu_pct - self.cpu_crit) / 5.0
            issues.append(f"Critical CPU saturation: overall usage is at {cpu_pct:.1f}%.")
        elif cpu_pct >= self.cpu_warn:
            cpu_pressure = 0.7 + (cpu_pct - self.cpu_warn) / (self.cpu_crit - self.cpu_warn) * 0.3
            issues.append(f"High CPU utilization: overall usage is at {cpu_pct:.1f}%.")
        elif max_core >= 98.0 and cores_pegged >= 1 and cpu_pct >= min_overall_for_single_core:
            cpu_pressure = 0.6
            issues.append(f"Single-core CPU saturation: Core pegged at {max_core:.1f}% (Overall CPU: {cpu_pct:.1f}%).")
        elif max_core >= 98.0 and cores_pegged >= 1:
            # Transient single-core burst during nominal load (<50% overall) - not a system bottleneck
            cpu_pressure = 0.3

        pressures["CPU_BOUND"] = cpu_pressure

        # 2. Memory Exhaustion Analysis
        ram_pct = float(sys_metrics.get("memory_percent", 0.0))
        swap_pct = float(sys_metrics.get("swap_percent", 0.0))
        avail_mb = float(sys_metrics.get("memory_available_mb", 1024.0))

        mem_pressure = 0.0
        if ram_pct >= self.ram_crit or (ram_pct >= self.ram_warn and swap_pct >= self.swap_crit):
            mem_pressure = 1.0 + (ram_pct - self.ram_crit) / 8.0
            issues.append(f"Critical memory exhaustion: RAM at {ram_pct:.1f}%, Swap at {swap_pct:.1f}%.")
        elif ram_pct >= self.ram_warn:
            mem_pressure = 0.7 + (ram_pct - self.ram_warn) / (self.ram_crit - self.ram_warn) * 0.3
            issues.append(f"High RAM consumption: {ram_pct:.1f}% used ({avail_mb:.0f} MB available).")
        elif swap_pct >= self.swap_warn:
            mem_pressure = 0.5
            issues.append(f"Elevated swap activity ({swap_pct:.1f}%): potential memory paging.")

        pressures["MEMORY_EXHAUSTION"] = mem_pressure

        # 3. Disk I/O Saturation Analysis
        read_mbs = float(sys_metrics.get("disk_read_mbs", 0.0))
        write_mbs = float(sys_metrics.get("disk_write_mbs", 0.0))
        total_io = read_mbs + write_mbs
        disk_usage = float(sys_metrics.get("disk_usage_percent", 0.0))

        disk_pressure = 0.0
        if total_io >= self.disk_io_thresh * 1.5:
            disk_pressure = 1.0
            issues.append(f"Severe Disk I/O bottleneck: throughput reached {total_io:.1f} MB/s (Read: {read_mbs:.1f}, Write: {write_mbs:.1f}).")
        elif total_io >= self.disk_io_thresh:
            disk_pressure = 0.75
            issues.append(f"High Disk I/O activity: throughput at {total_io:.1f} MB/s.")
        elif disk_usage >= self.disk_busy_thresh:
            disk_pressure = 0.5
            issues.append(f"Low storage headroom: root volume is {disk_usage:.1f}% full.")

        pressures["DISK_IO_BOTTLENECK"] = disk_pressure

        # 4. Process & Thread Contention
        thread_count = int(sys_metrics.get("thread_count", 0))
        thread_pressure = 0.0
        if thread_count >= self.thread_explosion:
            thread_pressure = 0.85
            issues.append(f"Thread explosion detected: {thread_count} active system threads.")
        
        # Check runaway individual processes (excluding self/monitor process)
        try:
            from monitor.process_manager import ProcessManager
            monitor_pids = ProcessManager.get_monitor_pids()
        except Exception:
            monitor_pids = set()

        runaway_pressure = 0.0
        for p in proc_metrics:
            p_cpu = float(p.get("cpu_percent", 0.0))
            p_mem = float(p.get("memory_percent", 0.0))
            p_name = p.get("name", "unknown")
            p_pid = p.get("pid", 0)
            is_self = p.get("is_self", False) or (p_pid in monitor_pids)

            # Skip flagging active OS Monitor processes as rogue runaways
            if is_self:
                continue

            if p_cpu >= self.runaway_cpu:
                runaway_pressure = max(runaway_pressure, 0.9)
                issues.append(f"Runaway process detected: '{p_name}' (PID: {p_pid}) consuming {p_cpu:.1f}% CPU.")
                culprits.append({
                    "pid": p_pid,
                    "name": p_name,
                    "type": "CPU_HOG",
                    "metric": f"{p_cpu:.1f}% CPU",
                    "value": p_cpu
                })
            elif p_mem >= 30.0:  # Single external process hogging >30% of system RAM
                issues.append(f"Excessive memory consumer: '{p_name}' (PID: {p_pid}) consuming {p_mem:.1f}% RAM ({p.get('memory_rss_mb', 0):.0f} MB).")
                culprits.append({
                    "pid": p_pid,
                    "name": p_name,
                    "type": "MEMORY_HOG",
                    "metric": f"{p_mem:.1f}% RAM",
                    "value": p_mem
                })

        pressures["THREAD_CONTENTION"] = thread_pressure
        pressures["RUNAWAY_PROCESS"] = runaway_pressure

        # Filter out negligible pressures (< 0.5)
        active_pressures = {k: v for k, v in pressures.items() if v >= 0.5}

        if not active_pressures:
            return BottleneckResult(
                primary_bottleneck="NONE",
                secondary_bottlenecks=[],
                severity="NORMAL",
                score_penalty=0.0,
                active_issues=[],
                culprit_processes=[],
                summary="All system resources operating within nominal parameters."
            )

        # Sort pressures descending
        sorted_bottlenecks = sorted(active_pressures.items(), key=lambda x: x[1], reverse=True)
        primary = sorted_bottlenecks[0][0]
        primary_score = sorted_bottlenecks[0][1]
        secondary = [k for k, _ in sorted_bottlenecks[1:]]

        # Calculate severity and penalty
        if primary_score >= 1.0:
            severity = "CRITICAL"
            penalty = 35.0 + min((primary_score - 1.0) * 20.0, 15.0)
        elif primary_score >= 0.7:
            severity = "WARNING"
            penalty = 18.0 + (primary_score - 0.7) * 40.0
        else:
            severity = "MODERATE"
            penalty = 10.0

        # Additional penalty for multiple secondary bottlenecks
        penalty += len(secondary) * 5.0
        penalty = min(penalty, 60.0)

        summary = f"{severity} bottleneck: {primary.replace('_', ' ').title()}."
        if culprits:
            summary += f" Culprit: {culprits[0]['name']} (PID {culprits[0]['pid']}, {culprits[0]['metric']})."
        elif issues:
            summary += f" {issues[0]}"

        res = BottleneckResult(
            primary_bottleneck=primary,
            secondary_bottlenecks=secondary,
            severity=severity,
            score_penalty=round(penalty, 1),
            active_issues=issues,
            culprit_processes=culprits,
            summary=summary
        )

        try:
            from .root_cause_explainer import RootCauseExplainer
            diag = RootCauseExplainer.diagnose(res, sys_metrics, proc_metrics)
            res.root_cause_explanation = diag.why_it_happened
            res.recommended_action = diag.recommended_action
            res.action_type = diag.action_type
        except Exception:
            pass

        return res
