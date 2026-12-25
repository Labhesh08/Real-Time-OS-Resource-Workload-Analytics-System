"""
Workload Classification Engine for classifying real-time operating system workloads
into CPU-intensive, Memory-intensive, Disk-intensive, Network-intensive, Mixed, or Idle.
"""
from typing import Dict, Any, Tuple

class WorkloadClassifier:
    """
    Classifies host OS workload patterns using multi-dimensional resource vectors,
    intensity scoring, and heuristics.
    """

    WORKLOAD_CPU = "CPU-intensive"
    WORKLOAD_MEMORY = "Memory-intensive"
    WORKLOAD_DISK = "Disk-intensive"
    WORKLOAD_NETWORK = "Network-intensive"
    WORKLOAD_MIXED = "Mixed"
    WORKLOAD_IDLE = "Idle"

    def __init__(self):
        # Threshold definitions for normalized scoring
        self.cpu_active_threshold = 45.0
        self.cpu_heavy_threshold = 70.0
        self.ram_heavy_threshold = 75.0
        self.disk_active_mbs = 15.0
        self.disk_heavy_mbs = 35.0
        self.net_active_mbs = 6.0
        self.net_heavy_mbs = 18.0

    def compute_intensity_scores(self, m: Dict[str, Any]) -> Dict[str, float]:
        """Calculates normalized intensity scores [0.0 to 1.0] for each resource pillar."""
        cpu = float(m.get("cpu_percent", 0.0))
        cpu_cores = m.get("cpu_cores", [])
        max_core = max(cpu_cores) if cpu_cores else cpu
        effective_cpu = max(cpu, max_core * 0.85)
        cpu_score = min(effective_cpu / 100.0, 1.0)

        ram = float(m.get("memory_percent", 0.0))
        swap = float(m.get("swap_percent", 0.0))
        ram_score = min((ram * 0.8 + swap * 0.2) / 100.0, 1.0)

        read_mbs = float(m.get("disk_read_mbs", 0.0))
        write_mbs = float(m.get("disk_write_mbs", 0.0))
        total_disk = read_mbs + write_mbs
        disk_score = min(total_disk / self.disk_heavy_mbs, 1.0)

        sent_mbs = float(m.get("net_sent_mbs", 0.0))
        recv_mbs = float(m.get("net_recv_mbs", 0.0))
        total_net = sent_mbs + recv_mbs
        net_score = min(total_net / self.net_heavy_mbs, 1.0)

        return {
            "cpu": round(cpu_score, 3),
            "memory": round(ram_score, 3),
            "disk": round(disk_score, 3),
            "network": round(net_score, 3)
        }

    def classify(self, sys_metrics: Dict[str, Any]) -> Tuple[str, float]:
        """
        Classifies current system metrics into a workload type and confidence score.
        Returns:
            Tuple[str, float]: (workload_type, confidence_between_0_and_1)
        """
        scores = self.compute_intensity_scores(sys_metrics)
        cpu = scores["cpu"]
        mem = scores["memory"]
        disk = scores["disk"]
        net = scores["network"]

        cpu_pct = float(sys_metrics.get("cpu_percent", 0.0))
        read_mbs = float(sys_metrics.get("disk_read_mbs", 0.0))
        write_mbs = float(sys_metrics.get("disk_write_mbs", 0.0))
        total_disk = read_mbs + write_mbs
        total_net = float(sys_metrics.get("net_sent_mbs", 0.0)) + float(sys_metrics.get("net_recv_mbs", 0.0))

        # Check for Idle condition first
        if cpu_pct < 20.0 and total_disk < 2.0 and total_net < 1.0:
            confidence = max(0.5, 1.0 - (cpu_pct / 20.0))
            return self.WORKLOAD_IDLE, round(confidence, 2)

        # Count active resource dimensions
        active_dimensions = []
        if cpu >= 0.50:
            active_dimensions.append(("cpu", cpu))
        if mem >= 0.75:
            active_dimensions.append(("memory", mem))
        if disk >= 0.40:
            active_dimensions.append(("disk", disk))
        if net >= 0.35:
            active_dimensions.append(("network", net))

        # If multiple dimensions are highly active simultaneously
        if len(active_dimensions) >= 2:
            # Sort top 2
            sorted_dims = sorted(active_dimensions, key=lambda x: x[1], reverse=True)
            margin = sorted_dims[0][1] - sorted_dims[1][1]
            if margin < 0.25:  # Close competition implies true Mixed workload
                confidence = round(0.70 + (sorted_dims[1][1] * 0.25), 2)
                return self.WORKLOAD_MIXED, min(confidence, 0.98)

        # Single primary driver classification
        scored_pillars = [
            (self.WORKLOAD_CPU, cpu),
            (self.WORKLOAD_MEMORY, mem if mem >= 0.70 else mem * 0.5),
            (self.WORKLOAD_DISK, disk),
            (self.WORKLOAD_NETWORK, net)
        ]
        sorted_pillars = sorted(scored_pillars, key=lambda x: x[1], reverse=True)
        top_type, top_score = sorted_pillars[0]
        second_score = sorted_pillars[1][1]

        # Calculate confidence based on lead over next highest pillar
        lead = max(top_score - second_score, 0.0)
        confidence = min(0.60 + (lead * 0.40) + (top_score * 0.20), 0.98)

        # Fallback to Idle if top score is still very faint
        if top_score < 0.20:
            return self.WORKLOAD_IDLE, 0.85

        return top_type, round(confidence, 2)
