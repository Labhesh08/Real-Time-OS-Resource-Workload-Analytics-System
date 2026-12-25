"""
Intelligent OS Health & Performance Analytics System
Interactive Streamlit & Plotly Dashboard
"""
import time
import os
import sys
import platform
import json
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional

import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
import psutil

# Ensure workspace root is in path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

# Auto-launch Streamlit if executed directly via `python app.py`
if __name__ == "__main__":
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        if get_script_run_ctx() is None:
            from streamlit.web import cli as stcli
            sys.argv = ["streamlit", "run", os.path.abspath(__file__)] + sys.argv[1:]
            sys.exit(stcli.main())
    except Exception:
        pass

import config
from database.db_manager import DatabaseManager
from monitor.background_service import MonitorService
from monitor.process_manager import ProcessManager
from monitor.workload_manager import WorkloadManager
from analytics.memory_leak_detector import MemoryLeakDetector
from analytics.bottleneck_detector import BottleneckDetector
from analytics.workload_classifier import WorkloadClassifier
from analytics.health_scorer import HealthScorer
from analytics.root_cause_explainer import RootCauseExplainer, RootCauseDiagnosis

# Start page load timer to measure render latency
page_load_start = time.perf_counter()

# Page Configuration
st.set_page_config(
    page_title="Intelligent OS Health & Analytics",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom Styling (Dark Glassmorphism UI)
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500;700&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }

    .main {
        background-color: #0b0f19;
    }

    /* Metric Cards */
    .metric-card {
        background: linear-gradient(135deg, rgba(22, 30, 49, 0.75), rgba(15, 23, 42, 0.85));
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 12px;
        padding: 16px 20px;
        box-shadow: 0 8px 24px rgba(0, 0, 0, 0.25);
        backdrop-filter: blur(12px);
        margin-bottom: 12px;
        transition: transform 0.2s ease, border-color 0.2s ease;
    }
    .metric-card:hover {
        border-color: rgba(99, 102, 241, 0.4);
        transform: translateY(-2px);
    }
    .metric-label {
        font-size: 0.82rem;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: #94a3b8;
        font-weight: 600;
        margin-bottom: 4px;
    }
    .metric-val {
        font-size: 1.8rem;
        font-weight: 700;
        color: #f8fafc;
        font-family: 'JetBrains Mono', monospace;
    }
    .metric-sub {
        font-size: 0.8rem;
        color: #64748b;
        margin-top: 4px;
    }

    /* Workload Badges */
    .badge-pill {
        display: inline-flex;
        align-items: center;
        padding: 6px 16px;
        border-radius: 9999px;
        font-size: 0.95rem;
        font-weight: 600;
        letter-spacing: 0.02em;
        margin-bottom: 8px;
    }
    .badge-cpu { background: rgba(239, 68, 68, 0.18); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.4); }
    .badge-memory { background: rgba(245, 158, 11, 0.18); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.4); }
    .badge-disk { background: rgba(168, 85, 247, 0.18); color: #c084fc; border: 1px solid rgba(168, 85, 247, 0.4); }
    .badge-net { background: rgba(59, 130, 246, 0.18); color: #60a5fa; border: 1px solid rgba(59, 130, 246, 0.4); }
    .badge-mixed { background: rgba(236, 72, 153, 0.18); color: #f472b6; border: 1px solid rgba(236, 72, 153, 0.4); }
    .badge-idle { background: rgba(16, 185, 129, 0.18); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.4); }

    /* Bottleneck Alert Banners */
    .bn-banner-normal {
        background: rgba(16, 185, 129, 0.12);
        border: 1px solid rgba(16, 185, 129, 0.3);
        border-radius: 10px;
        padding: 12px 18px;
        color: #34d399;
        font-weight: 500;
    }
    .bn-banner-warning {
        background: rgba(245, 158, 11, 0.12);
        border: 1px solid rgba(245, 158, 11, 0.3);
        border-radius: 10px;
        padding: 12px 18px;
        color: #fbbf24;
        font-weight: 500;
    }
    .bn-banner-critical {
        background: rgba(239, 68, 68, 0.15);
        border: 1px solid rgba(239, 68, 68, 0.4);
        border-radius: 10px;
        padding: 12px 18px;
        color: #f87171;
        font-weight: 500;
    }
</style>
""", unsafe_allow_html=True)


# Detect Cloud vs Local Hosting Environment (without altering local monitoring)
def is_cloud_environment() -> bool:
    if os.getenv("OSCP_CLOUD_MODE", "").lower() in ("1", "true", "yes"):
        return True
    if os.getenv("STREAMLIT_SHARING_MODE") or os.getenv("IS_STREAMLIT_CLOUD"):
        return True
    if sys.platform != "win32" and (
        os.path.exists("/mount/src")
        or os.getenv("HOME", "").startswith("/home/appuser")
        or os.getenv("HOSTNAME", "").startswith("streamlit")
    ):
        return True
    return False

IS_CLOUD_ENV = is_cloud_environment()

# Initialize Database and Background Monitor in Session State
@st.cache_resource
def get_db_manager() -> DatabaseManager:
    return DatabaseManager()

@st.cache_resource
def get_monitor_service() -> MonitorService:
    service = MonitorService()
    service.start()
    return service

db = get_db_manager()
monitor_svc = get_monitor_service()

# --- SIDEBAR CONTROLS ---
with st.sidebar:
    st.markdown("### ⚡ OS Health Monitor")
    st.caption("Intelligent Performance Analytics System")
    st.divider()

    # Host Machine Specs
    st.markdown("##### 🖥️ Host System")
    sys_name = platform.system()
    sys_release = platform.release()
    total_ram_gb = round(psutil.virtual_memory().total / (1024**3), 1)
    cpu_count_logical = psutil.cpu_count(logical=True)
    cpu_count_phys = psutil.cpu_count(logical=False)
    
    st.markdown(f"**OS:** `{sys_name} {sys_release}`")
    st.markdown(f"**CPU:** `{cpu_count_phys} Cores / {cpu_count_logical} Threads`")
    st.markdown(f"**Total RAM:** `{total_ram_gb} GB`")
    if IS_CLOUD_ENV:
        st.caption("☁️ **Source:** Cloud container host (not visitor PC)")
    else:
        st.caption("💻 **Source:** Local host machine")
    
    boot_time = datetime.fromtimestamp(psutil.boot_time())
    uptime_delta = datetime.now() - boot_time
    hours, remainder = divmod(int(uptime_delta.total_seconds()), 3600)
    minutes, _ = divmod(remainder, 60)
    st.markdown(f"**Uptime:** `{hours}h {minutes}m`")

    st.divider()

    # Daemon Status & Controls
    st.markdown("##### ⚙️ Collector Service")
    is_running = monitor_svc.is_running
    status_color = "🟢 Active" if is_running else "🔴 Stopped"
    st.markdown(f"**Daemon Status:** {status_color}")

    col_btn1, col_btn2 = st.columns(2)
    with col_btn1:
        if not is_running:
            if st.button("▶️ Start", width="stretch"):
                monitor_svc.start()
                st.rerun()
        else:
            if st.button("⏹️ Stop", width="stretch"):
                monitor_svc.stop()
                st.rerun()

    with col_btn2:
        if st.button("🔄 Collect", width="stretch"):
            monitor_svc.collect_and_store_cycle()
            st.rerun()

    st.divider()

    # Refresh Settings
    st.markdown("##### ⏱️ Auto Refresh")
    auto_refresh = st.checkbox("Auto-refresh dashboard", value=True)
    default_refresh = int(getattr(config, "DASHBOARD_REFRESH_INTERVAL", 1.0))
    refresh_sec = st.slider("Interval (seconds)", min_value=1, max_value=10, value=default_refresh, step=1)
    
    if auto_refresh:
        st.caption(f"Refreshes every {refresh_sec}s")

    st.divider()

    # Latency Diagnostics
    st.markdown("##### ⚡ Telemetry & Latency Diagnostics")
    @st.fragment(run_every=f"{refresh_sec}s" if auto_refresh else None)
    def render_sidebar_diagnostics():
        lat_diag = monitor_svc.get_latency_diagnostics() if hasattr(monitor_svc, "get_latency_diagnostics") else {}
        if lat_diag:
            st.markdown(f"""
            <div style="font-family: 'JetBrains Mono', monospace; font-size: 0.78rem; background: rgba(15, 23, 42, 0.75); border: 1px solid rgba(255,255,255,0.08); border-radius: 8px; padding: 10px 12px; margin-bottom: 8px; line-height: 1.6;">
                <div><strong>Telemetry Interval:</strong> {lat_diag.get('telemetry_interval_s', 1.0):.2f} s</div>
                <div><strong>Collection Duration:</strong> {lat_diag.get('collection_duration_ms', 0.0):.1f} ms</div>
                <div><strong>Database Write:</strong> {lat_diag.get('database_write_duration_ms', 0.0):.1f} ms</div>
                <div><strong>Analytics Duration:</strong> {lat_diag.get('analytics_duration_ms', 0.0):.1f} ms</div>
                <div><strong>Latest Data Age:</strong> {lat_diag.get('telemetry_age_s', 0.0):.2f} s</div>
            </div>
            """, unsafe_allow_html=True)
            st.caption("Pipeline: `psutil → collection → SQLite (WAL) → analytics → UI`")
    render_sidebar_diagnostics()

    st.divider()

    # Prevention & Guardrails Policy
    st.markdown("##### 🛡️ Safeguards & Prevention")
    st.markdown("<span style='color:#10b981;font-weight:600;'>● Kernel Shield: Active</span>", unsafe_allow_html=True)
    if os.name == "nt":
        st.caption("Essential Windows subsystems (PID 4, csrss, dwm, etc.) are protected from accidental termination.")
    else:
        st.caption("Active monitor runtime and protected OS processes cannot be terminated. Working-set trimming is Windows-only.")
    
    auto_throttle = st.checkbox("Auto-throttle runaway CPU (>90%)", value=False, help="Automatically lowers the CPU priority of non-protected processes pegging the CPU.")


# --- INSTANT TELEMETRY & DATA RETRIEVAL ---
now = time.time()
latest_metric = db.get_latest_system_metric()
is_stale = (latest_metric is None) or ((now - float(latest_metric.get("timestamp", 0.0))) > 3.0)

if is_stale:
    # Instant non-blocking hardware sample (< 40ms) so real-time display is immediate on launch
    fast_sys = monitor_svc.sys_collector.collect()
    db.insert_system_metrics(fast_sys)
    latest_metric = fast_sys

recent_metrics = db.get_recent_system_metrics(limit=60)
latest_snapshots = db.get_recent_snapshots(limit=1)
latest_snapshot = latest_snapshots[0] if latest_snapshots else None
latest_procs = db.get_latest_processes(limit=getattr(config, "TOP_PROCESSES_COUNT", 35))

# If no health snapshot exists yet or if snapshot is stale (> 10s), generate an instant baseline snapshot (< 2ms)
if not latest_snapshot or ((now - float(latest_snapshot.get("timestamp", 0.0))) > 10.0):
    fast_bn = BottleneckDetector().analyze(latest_metric, latest_procs or [])
    fast_wl, _ = WorkloadClassifier().classify(latest_metric)
    fast_snap = HealthScorer().compute_health(
        sys_metrics=latest_metric,
        bottleneck_result=fast_bn,
        workload_type=fast_wl
    )
    db.insert_analysis_snapshot(fast_snap)
    latest_snapshot = fast_snap

# --- MAIN DASHBOARD HEADER & ENVIRONMENT BANNER ---
if IS_CLOUD_ENV:
    st.info(
        "☁️ **Cloud Environment Metrics:** This live deployment monitors the **hosted Linux cloud container**, "
        "not your personal computer. Clone and run `streamlit run app.py` locally to monitor your own PC."
    )

# --- MAIN DASHBOARD TABS ---
tab_overview, tab_bottlenecks, tab_leaks, tab_processes, tab_history, tab_stress = st.tabs([
    "📊 Overview & Telemetry",
    "⚠️ Bottlenecks & Anomalies",
    "🔍 Memory Leaks",
    "📋 Process Explorer",
    "📈 Historical Trends",
    "🧪 Workload Lab"
])


# ==========================================
# TAB 1: OVERVIEW & TELEMETRY
# ==========================================
with tab_overview:
    @st.fragment(run_every=f"{refresh_sec}s" if auto_refresh else None)
    def render_overview():
        f_metric = db.get_latest_system_metric() or latest_metric
        f_recents = db.get_recent_system_metrics(limit=60)
        f_snapshots = db.get_recent_snapshots(limit=1)
        f_snapshot = f_snapshots[0] if f_snapshots else latest_snapshot
        f_procs = db.get_latest_processes(limit=getattr(config, "TOP_PROCESSES_COUNT", 35))

        # 1. Hero Health Score Section
        health_score = float(f_snapshot["health_score"]) if f_snapshot else 85.0
        cpu_sub = float(f_snapshot["cpu_subscore"]) if f_snapshot else 85.0
        mem_sub = float(f_snapshot["memory_subscore"]) if f_snapshot else 85.0
        disk_sub = float(f_snapshot["disk_subscore"]) if f_snapshot else 90.0
        proc_sub = float(f_snapshot["process_subscore"]) if f_snapshot else 90.0
        workload_type = f_snapshot["workload_type"] if f_snapshot else "Idle"
        primary_bn = f_snapshot["primary_bottleneck"] if f_snapshot else "NONE"
        summary_text = f_snapshot["summary_text"] if f_snapshot else "System operating normally."

        # Top Row: Health Gauge + Subscore Breakdown + Workload Badge
        col_gauge, col_subscores = st.columns([1.2, 1.8])

        with col_gauge:
            # Plotly Radial Gauge
            gauge_color = "#10b981" if health_score >= 80 else ("#f59e0b" if health_score >= 60 else "#ef4444")
            fig_gauge = go.Figure(go.Indicator(
                mode="gauge+number",
                value=health_score,
                number={'suffix': "/100", 'font': {'size': 44, 'color': '#ffffff', 'family': 'JetBrains Mono'}},
                title={'text': "System Health Score", 'font': {'size': 18, 'color': '#94a3b8'}},
                gauge={
                    'axis': {'range': [0, 100], 'tickwidth': 1, 'tickcolor': "#475569"},
                    'bar': {'color': gauge_color, 'thickness': 0.28},
                    'bgcolor': "rgba(255,255,255,0.05)",
                    'borderwidth': 0,
                    'steps': [
                        {'range': [0, 60], 'color': "rgba(239, 68, 68, 0.15)"},
                        {'range': [60, 80], 'color': "rgba(245, 158, 11, 0.15)"},
                        {'range': [80, 100], 'color': "rgba(16, 185, 129, 0.15)"}
                    ],
                    'threshold': {
                        'line': {'color': "#ffffff", 'width': 3},
                        'thickness': 0.75,
                        'value': health_score
                    }
                }
            ))
            fig_gauge.update_layout(
                height=260,
                margin=dict(l=25, r=25, t=40, b=15),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)"
            )
            st.plotly_chart(fig_gauge, width="stretch")
            st.caption("ℹ️ **Composite Health Index (0-100):** Real-time hardware stability index weighted across CPU (30%), RAM (30%), Storage I/O (20%), and Process concurrency (20%). Scores ≥80 indicate optimal state; <60 signals active degradation.")

        with col_subscores:
            st.markdown("#### Diagnostics & Workload Status")
            
            # Workload Badge Pill
            badge_class = {
                "CPU-intensive": "badge-cpu",
                "Memory-intensive": "badge-memory",
                "Disk-intensive": "badge-disk",
                "Network-intensive": "badge-net",
                "Mixed": "badge-mixed",
                "Idle": "badge-idle"
            }.get(workload_type, "badge-idle")
            
            st.markdown(f'<span class="badge-pill {badge_class}">⚡ Workload: {workload_type}</span>', unsafe_allow_html=True)
            st.caption(f"**Executive Summary:** {summary_text}")

            # Subscore Progress Bars
            st.markdown(f"**CPU Health:** `{cpu_sub:.1f}%`")
            st.progress(max(0.0, min(1.0, cpu_sub / 100.0)))

            st.markdown(f"**Memory Health:** `{mem_sub:.1f}%`")
            st.progress(max(0.0, min(1.0, mem_sub / 100.0)))

            col_p1, col_p2 = st.columns(2)
            with col_p1:
                st.markdown(f"**Disk Health:** `{disk_sub:.1f}%`")
                st.progress(max(0.0, min(1.0, disk_sub / 100.0)))
            with col_p2:
                st.markdown(f"**Process Health:** `{proc_sub:.1f}%`")
                st.progress(max(0.0, min(1.0, proc_sub / 100.0)))

        # 1.5 Root-Cause Explanation & Remediation Card
        sys_cpu_val = float(f_metric.get("cpu_percent", 0.0)) if f_metric else 0.0
        sys_mem_val = float(f_metric.get("memory_percent", 0.0)) if f_metric else 0.0

        if (primary_bn not in ["NONE", ""]) or sys_cpu_val >= 80.0 or sys_mem_val >= 85.0:
            bn_analyzer = BottleneckDetector()
            curr_bn = bn_analyzer.analyze(f_metric or {}, f_procs or [])
            diag = RootCauseExplainer.diagnose(curr_bn, f_metric or {}, f_procs or [])

            if diag.urgency in ["MODERATE", "HIGH", "CRITICAL"] and diag.bottleneck_type != "NONE":
                border_color = "rgba(239, 68, 68, 0.45)" if diag.urgency == "CRITICAL" else ("rgba(249, 115, 22, 0.45)" if diag.urgency == "HIGH" else "rgba(59, 130, 246, 0.45)")
                badge_bg = "rgba(239, 68, 68, 0.2)" if diag.urgency == "CRITICAL" else ("rgba(249, 115, 22, 0.2)" if diag.urgency == "HIGH" else "rgba(59, 130, 246, 0.2)")
                badge_color = "#fca5a5" if diag.urgency == "CRITICAL" else ("#fdba74" if diag.urgency == "HIGH" else "#93c5fd")
                header_color = "#f87171" if diag.urgency == "CRITICAL" else ("#fb923c" if diag.urgency == "HIGH" else "#60a5fa")

                st.markdown(f"""
                <div style="background: rgba(15, 23, 42, 0.75); border: 1px solid {border_color}; border-radius: 12px; padding: 16px 20px; margin-top: 14px; margin-bottom: 14px; backdrop-filter: blur(8px);">
                    <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px;">
                        <div style="font-size: 1.05rem; font-weight: 700; color: {header_color};">
                            🔍 Root-Cause Diagnosis: {diag.primary_driver}
                        </div>
                        <span style="font-size: 0.8rem; background: {badge_bg}; color: {badge_color}; padding: 3px 10px; border-radius: 9999px; font-weight: 600;">
                            {diag.urgency} PRIORITY
                        </span>
                    </div>
                    <div style="color: #e2e8f0; font-size: 0.92rem; line-height: 1.5; margin-bottom: 10px;">
                        {diag.why_it_happened}
                    </div>
                    <div style="font-size: 0.85rem; color: #94a3b8; margin-bottom: 8px;">
                        💡 <strong>Actionable Remediation:</strong> {diag.recommended_action}
                    </div>
                </div>
                """, unsafe_allow_html=True)

                if diag.target_pid:
                    is_prot, prot_reason = ProcessManager.is_protected(diag.target_pid, diag.target_name)

                    if is_prot:
                        st.markdown(f"""
                        <div style="background: rgba(30, 41, 59, 0.6); border: 1px solid rgba(56, 189, 248, 0.3); border-radius: 8px; padding: 8px 14px; margin-bottom: 12px; font-size: 0.88rem; color: #38bdf8;">
                            🛡️ <strong>Protected System Process:</strong> {prot_reason} (Termination and throttling disabled for safety).
                        </div>
                        """, unsafe_allow_html=True)
                        if st.button(f"🧹 Trim Working Set (RAM) for {diag.target_name}", key="ov_trim_action_prot"):
                            succ, msg = ProcessManager.trim_working_set(diag.target_pid)
                            if succ:
                                st.success(msg)
                                time.sleep(1)
                                st.rerun()
                            else:
                                st.error(msg)
                    else:
                        r_col1, r_col2, r_col3 = st.columns([1.5, 1.5, 3])
                        with r_col1:
                            if st.button(f"🛑 Terminate {diag.target_name} (PID {diag.target_pid})", key="ov_kill_action", type="primary"):
                                succ, msg = ProcessManager.terminate_process(diag.target_pid)
                                if succ:
                                    st.success(msg)
                                    time.sleep(1)
                                    st.rerun()
                                else:
                                    st.error(msg)
                        with r_col2:
                            if st.button(f"📉 Throttle to Below Normal", key="ov_throttle_action"):
                                succ, msg = ProcessManager.set_priority(diag.target_pid, "below_normal")
                                if succ:
                                    st.success(msg)
                                    time.sleep(1)
                                    st.rerun()
                                else:
                                    st.error(msg)
                        with r_col3:
                            if st.button(f"🧹 Trim Working Set (RAM)", key="ov_trim_action"):
                                succ, msg = ProcessManager.trim_working_set(diag.target_pid)
                                if succ:
                                    st.success(msg)
                                    time.sleep(1)
                                    st.rerun()
                                else:
                                    st.error(msg)

        st.divider()

        # 2. Real-Time KPI Cards Row
        if f_metric:
            k1, k2, k3, k4, k5, k6 = st.columns(6)

            cpu_val = float(f_metric["cpu_percent"])
            mem_val = float(f_metric["memory_percent"])
            mem_used = float(f_metric["memory_used_mb"])
            mem_avail = float(f_metric["memory_available_mb"])
            swap_val = float(f_metric["swap_percent"])
            disk_r = float(f_metric["disk_read_mbs"])
            disk_w = float(f_metric["disk_write_mbs"])
            net_s = float(f_metric["net_sent_mbs"])
            net_r = float(f_metric["net_recv_mbs"])
            threads = int(f_metric["thread_count"])
            procs = int(f_metric["process_count"])

            with k1:
                st.markdown(f"""
                <div class="metric-card" title="Overall processor utilization across all logical cores.">
                    <div class="metric-label">CPU Usage</div>
                    <div class="metric-val">{cpu_val:.1f}%</div>
                    <div class="metric-sub">{f_metric.get('cpu_freq_mhz', 0):.0f} MHz</div>
                </div>
                """, unsafe_allow_html=True)

            with k2:
                st.markdown(f"""
                <div class="metric-card" title="Committed physical memory working set.">
                    <div class="metric-label">RAM Usage</div>
                    <div class="metric-val">{mem_val:.1f}%</div>
                    <div class="metric-sub">{mem_used:.0f} MB / {(mem_used+mem_avail):.0f} MB</div>
                </div>
                """, unsafe_allow_html=True)

            with k3:
                st.markdown(f"""
                <div class="metric-card" title="Secondary disk pagefile allocation. Values >20% indicate memory pressure.">
                    <div class="metric-label">Swap Activity</div>
                    <div class="metric-val">{swap_val:.1f}%</div>
                    <div class="metric-sub">{f_metric.get('swap_used_mb', 0):.0f} MB used</div>
                </div>
                """, unsafe_allow_html=True)

            with k4:
                st.markdown(f"""
                <div class="metric-card" title="Active storage bus read and write throughput.">
                    <div class="metric-label">Disk I/O</div>
                    <div class="metric-val">{(disk_r + disk_w):.1f} <span style="font-size:1rem;">MB/s</span></div>
                    <div class="metric-sub">R: {disk_r:.1f} • W: {disk_w:.1f}</div>
                </div>
                """, unsafe_allow_html=True)

            with k5:
                st.markdown(f"""
                <div class="metric-card" title="Network interface bandwidth across all network adapters.">
                    <div class="metric-label">Network I/O</div>
                    <div class="metric-val">{(net_s + net_r):.1f} <span style="font-size:1rem;">MB/s</span></div>
                    <div class="metric-sub">▲ {net_s:.2f} • ▼ {net_r:.2f}</div>
                </div>
                """, unsafe_allow_html=True)

            with k6:
                st.markdown(f"""
                <div class="metric-card" title="Total active processes and threads scheduled in the OS kernel.">
                    <div class="metric-label">Processes / Threads</div>
                    <div class="metric-val">{procs}</div>
                    <div class="metric-sub">{threads} active threads</div>
                </div>
                """, unsafe_allow_html=True)

            st.caption("💡 **Subsystem Thresholds:** **CPU:** 5-40% nominal (>85% bottleneck) • **RAM:** <80% nominal (>85% starvation hazard) • **Swap:** <10% nominal (>20% paging thrash) • **Disk:** <30 MB/s nominal (>50 MB/s bus queueing) • **Threads:** <2,500 nominal (>2,500 scheduler switching overhead).")

        # 3. Live Telemetry Charts
        if f_recents and len(f_recents) > 1:
            df_sys = pd.DataFrame(f_recents)
            df_sys["time_dt"] = pd.to_datetime(df_sys["timestamp"], unit='s')

            c_left, c_right = st.columns(2)

            with c_left:
                st.markdown("##### 📈 CPU Load & Multi-Core Distribution")
                fig_cpu = go.Figure()
                fig_cpu.add_trace(go.Scatter(
                    x=df_sys["time_dt"], y=df_sys["cpu_percent"],
                    mode='lines', name='Overall CPU %',
                    line=dict(color='#6366f1', width=2.5),
                    fill='tozeroy', fillcolor='rgba(99, 102, 241, 0.12)'
                ))
                fig_cpu.update_layout(
                    height=260,
                    margin=dict(l=20, r=20, t=25, b=20),
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(15, 23, 42, 0.4)",
                    yaxis=dict(range=[0, 100], gridcolor="rgba(255,255,255,0.06)", title="%"),
                    xaxis=dict(gridcolor="rgba(255,255,255,0.06)"),
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
                )
                st.plotly_chart(fig_cpu, width="stretch")
                st.caption("ℹ️ **CPU Telemetry:** Tracks aggregate processor utilization and core distribution. Use to detect single-thread bottlenecks (one core pegged at 100% while others idle) versus distributed multi-threaded system saturation.")

            with c_right:
                st.markdown("##### 🧠 Memory & Swap Timeline")
                fig_mem = go.Figure()
                fig_mem.add_trace(go.Scatter(
                    x=df_sys["time_dt"], y=df_sys["memory_percent"],
                    mode='lines', name='RAM %',
                    line=dict(color='#38bdf8', width=2),
                    fill='tozeroy', fillcolor='rgba(56, 189, 248, 0.15)'
                ))
                fig_mem.add_trace(go.Scatter(
                    x=df_sys["time_dt"], y=df_sys["swap_percent"],
                    mode='lines', name='Swap %',
                    line=dict(color='#f59e0b', width=1.5, dash='dot')
                ))
                fig_mem.update_layout(
                    height=260,
                    margin=dict(l=20, r=20, t=25, b=20),
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(15, 23, 42, 0.4)",
                    yaxis=dict(range=[0, 100], gridcolor="rgba(255,255,255,0.06)", title="%"),
                    xaxis=dict(gridcolor="rgba(255,255,255,0.06)"),
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
                )
                st.plotly_chart(fig_mem, width="stretch")
                st.caption("ℹ️ **Memory & Swap:** Tracks physical RAM commitment alongside disk pagefile activity. Memory starvation occurs when RAM approaches 90% and Swap begins climbing, triggering noticeable UI lag and disk thrashing.")

            # Second row of charts: Disk & Network
            c_io1, c_io2 = st.columns(2)
            with c_io1:
                st.markdown("##### 💽 Disk Throughput (MB/s)")
                fig_disk = go.Figure()
                fig_disk.add_trace(go.Scatter(
                    x=df_sys["time_dt"], y=df_sys["disk_read_mbs"],
                    mode='lines', name='Read MB/s', line=dict(color='#34d399', width=2)
                ))
                fig_disk.add_trace(go.Scatter(
                    x=df_sys["time_dt"], y=df_sys["disk_write_mbs"],
                    mode='lines', name='Write MB/s', line=dict(color='#f43f5e', width=2)
                ))
                fig_disk.update_layout(
                    height=240,
                    margin=dict(l=20, r=20, t=25, b=20),
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(15, 23, 42, 0.4)",
                    yaxis=dict(gridcolor="rgba(255,255,255,0.06)", title="MB/s"),
                    xaxis=dict(gridcolor="rgba(255,255,255,0.06)"),
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
                )
                st.plotly_chart(fig_disk, width="stretch")
                st.caption("ℹ️ **Storage Throughput:** Measures real-time read vs write transfer rates. Throughput >50 MB/s indicates heavy disk operations, database commits, or file transfers saturating storage bandwidth.")

            with c_io2:
                st.markdown("##### 🌐 Network Throughput (MB/s)")
                fig_net = go.Figure()
                fig_net.add_trace(go.Scatter(
                    x=df_sys["time_dt"], y=df_sys["net_recv_mbs"],
                    mode='lines', name='Inbound MB/s', line=dict(color='#818cf8', width=2)
                ))
                fig_net.add_trace(go.Scatter(
                    x=df_sys["time_dt"], y=df_sys["net_sent_mbs"],
                    mode='lines', name='Outbound MB/s', line=dict(color='#a78bfa', width=2)
                ))
                fig_net.update_layout(
                    height=240,
                    margin=dict(l=20, r=20, t=25, b=20),
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(15, 23, 42, 0.4)",
                    yaxis=dict(gridcolor="rgba(255,255,255,0.06)", title="MB/s"),
                    xaxis=dict(gridcolor="rgba(255,255,255,0.06)"),
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
                )
                st.plotly_chart(fig_net, width="stretch")
                st.caption("ℹ️ **Network Activity:** Compares incoming vs outgoing interface bandwidth. Detects unthrottled streaming, background OS updates, or abnormal outbound bandwidth spikes.")

    render_overview()


# ==========================================
# TAB 2: BOTTLENECKS & ANOMALIES
# ==========================================
with tab_bottlenecks:
    st.markdown("### ⚠️ Bottleneck Detection & Anomaly Logs")
    
    # 1. Bottleneck Evaluation Banner
    if latest_snapshot:
        bn_type = latest_snapshot["primary_bottleneck"]
        
        # Safely parse secondary bottlenecks (could be list from memory or JSON string from DB)
        sec_raw = latest_snapshot.get("secondary_bottlenecks")
        if isinstance(sec_raw, list):
            sec_bns = sec_raw
        elif isinstance(sec_raw, str):
            try:
                sec_bns = json.loads(sec_raw or "[]")
            except Exception:
                sec_bns = []
        else:
            sec_bns = []

        # Safely parse active issues (could be list or JSON string from DB)
        issues_raw = latest_snapshot.get("active_issues_json") or latest_snapshot.get("active_issues")
        if isinstance(issues_raw, list):
            issues = issues_raw
        elif isinstance(issues_raw, str):
            try:
                issues = json.loads(issues_raw or "[]")
            except Exception:
                issues = []
        else:
            issues = []

        if bn_type == "NONE":
            st.markdown("""
            <div class="bn-banner-normal">
                ✅ <strong>No Primary Bottleneck Detected:</strong> All OS subsystem queues, thread counts, and memory headroom are within safe limits.
            </div>
            """, unsafe_allow_html=True)
        else:
            banner_style = "bn-banner-critical" if "CRITICAL" in latest_snapshot["summary_text"] else "bn-banner-warning"
            st.markdown(f"""
            <div class="{banner_style}">
                🚨 <strong>Primary Bottleneck: {bn_type.replace('_', ' ').title()}</strong><br>
                <span>{latest_snapshot['summary_text']}</span>
            </div>
            """, unsafe_allow_html=True)

        if issues:
            st.markdown("##### 📌 Detected Issues Breakdown:")
            for issue in issues:
                st.markdown(f"- ⚠️ {issue}")

        if sec_bns:
            st.markdown(f"**Secondary Resource Pressures:** {', '.join([b.replace('_', ' ').title() for b in sec_bns])}")

        # Deep Root-Cause Analysis and Actionable Remediation
        if bn_type != "NONE":
            bn_analyzer = BottleneckDetector()
            curr_bn = bn_analyzer.analyze(latest_metric or {}, latest_procs or [])
            diag = RootCauseExplainer.diagnose(curr_bn, latest_metric or {}, latest_procs or [])

            st.markdown("#### 🔬 Root-Cause & Remediation Center")
            st.markdown(f"""
            <div style="background: rgba(15, 23, 42, 0.7); border: 1px solid rgba(99, 102, 241, 0.35); border-radius: 12px; padding: 18px 22px; margin-bottom: 16px;">
                <div style="font-size: 1.15rem; font-weight: 700; color: #818cf8; margin-bottom: 6px;">
                    🎯 Primary Contention Driver: {diag.primary_driver}
                </div>
                <div style="color: #cbd5e1; font-size: 0.95rem; line-height: 1.55; margin-bottom: 12px;">
                    {diag.why_it_happened}
                </div>
                <div style="font-weight: 600; color: #f1f5f9; margin-bottom: 6px;">Contributing Telemetry Factors:</div>
            </div>
            """, unsafe_allow_html=True)

            for factor in diag.contributing_factors:
                st.markdown(f"• {factor}")

            st.markdown(f"**Action Recommendation:** `{diag.recommended_action}`")

            if diag.target_pid:
                is_prot, prot_reason = ProcessManager.is_protected(diag.target_pid, diag.target_name)
                
                st.markdown("##### ⚡ Resolve Bottleneck Now:")
                if is_prot:
                    st.markdown(f"""
                    <div style="background: rgba(30, 41, 59, 0.6); border: 1px solid rgba(56, 189, 248, 0.3); border-radius: 8px; padding: 10px 14px; margin-bottom: 12px; font-size: 0.88rem; color: #38bdf8;">
                        🛡️ <strong>Protected Process:</strong> {prot_reason} (Termination and throttling disabled for system stability).
                    </div>
                    """, unsafe_allow_html=True)
                    if st.button(f"🧹 Trim Working Set (Reclaim RAM) for {diag.target_name}", key="bn_trim_prot_btn"):
                        ok, msg = ProcessManager.trim_working_set(diag.target_pid)
                        if ok:
                            st.success(msg)
                            time.sleep(1)
                            st.rerun()
                        else:
                            st.error(msg)
                else:
                    act_col1, act_col2, act_col3 = st.columns([1.5, 1.5, 2])
                    with act_col1:
                        if st.button(f"🛑 End Task '{diag.target_name}' (PID {diag.target_pid})", key="bn_kill_btn", type="primary"):
                            ok, msg = ProcessManager.terminate_process(diag.target_pid)
                            if ok:
                                st.success(msg)
                                time.sleep(1)
                                st.rerun()
                            else:
                                st.error(msg)
                    with act_col2:
                        if st.button("📉 Throttle CPU Priority", key="bn_throttle_btn"):
                            ok, msg = ProcessManager.set_priority(diag.target_pid, "below_normal")
                            if ok:
                                st.success(msg)
                                time.sleep(1)
                                st.rerun()
                            else:
                                st.error(msg)
                    with act_col3:
                        if st.button("🧹 Trim Working Set (Reclaim RAM)", key="bn_trim_btn"):
                            ok, msg = ProcessManager.trim_working_set(diag.target_pid)
                            if ok:
                                st.success(msg)
                                time.sleep(1)
                                st.rerun()
                            else:
                                st.error(msg)

    st.divider()

    # 2. Anomaly Events Log Table (Simplified & Filterable)
    st.markdown("#### 🚨 Anomaly Detection & Incident Stream")
    
    with st.expander("ℹ️ How Anomaly Detection Works & Why Alerts Occur", expanded=False):
        st.markdown("""
        The system continuously cross-evaluates hardware telemetry against two complementary anomaly engines:
        1. **Statistical Outlier Detection (Z-Score & IQR):** Computes rolling mean and standard deviation over 60 samples. Triggers when instantaneous values jump **> 3.0σ (standard deviations)** or exceed **2.0x interquartile range (IQR)** above baseline.
        2. **Unsupervised Multivariate Outlier Detection (Isolation Forest):** Evaluates multi-dimensional feature correlations (CPU, RAM, Pagefile, Disk Read/Write, Network Sent/Recv, and Threads). Detects anomalous states where individual metrics appear normal but their combined interaction is statistically abnormal.
        3. **Alert Debouncing (30s Cooldown):** Repetitive transient alerts on the same subsystem are automatically suppressed to eliminate log clutter.
        """)

    anomalies = db.get_recent_anomalies(limit=60)
    if anomalies:
        df_anom = pd.DataFrame(anomalies)
        df_anom["Datetime"] = pd.to_datetime(df_anom["timestamp"], unit='s').dt.strftime('%Y-%m-%d %H:%M:%S')

        # High-level Incident Summary Cards
        crit_high_count = len(df_anom[df_anom["severity"].isin(["CRITICAL", "HIGH"])])
        med_count = len(df_anom[df_anom["severity"] == "MEDIUM"])
        top_metric = df_anom["metric_name"].value_counts().index[0] if not df_anom.empty else "None"
        clean_top_metric = top_metric.replace('_', ' ').title()

        col_a1, col_a2, col_a3, col_a4 = st.columns(4)
        col_a1.metric("Recent Incident Count", f"{len(df_anom)}")
        col_a2.metric("Critical / High Severity", f"{crit_high_count}", delta=f"{crit_high_count} urgent" if crit_high_count > 0 else "0", delta_color="inverse")
        col_a3.metric("Medium Severity", f"{med_count}")
        col_a4.metric("Most Affected Subsystem", clean_top_metric)

        # Filter Controls
        f_col1, f_col2 = st.columns([1.5, 2.5])
        with f_col1:
            sev_choice = st.selectbox("Filter Severity:", ["All Severities", "CRITICAL", "HIGH", "MEDIUM"], key="anom_sev_filter")
        with f_col2:
            search_choice = st.text_input("Search Anomalies:", placeholder="e.g. cpu, disk, thread...", key="anom_search_filter")

        filtered_anom = df_anom
        if sev_choice != "All Severities":
            filtered_anom = filtered_anom[filtered_anom["severity"] == sev_choice]
        if search_choice.strip():
            q = search_choice.strip().lower()
            filtered_anom = filtered_anom[
                filtered_anom["metric_name"].str.lower().str.contains(q) |
                filtered_anom["description"].str.lower().str.contains(q) |
                filtered_anom["detector_type"].str.lower().str.contains(q)
            ]

        # Clean Table Display
        show_cols = ["Datetime", "detector_type", "metric_name", "severity", "anomaly_score", "detected_value", "baseline_value", "description"]
        st.dataframe(
            filtered_anom[show_cols].rename(columns={
                "Datetime": "Timestamp",
                "detector_type": "Detection Engine",
                "metric_name": "Subsystem / Metric",
                "severity": "Severity",
                "anomaly_score": "Deviation Score",
                "detected_value": "Detected Value",
                "baseline_value": "Rolling Baseline",
                "description": "Diagnostic Details"
            }),
            width="stretch",
            hide_index=True
        )
    else:
        st.info("✅ **No active anomalies detected:** Hardware telemetry is operating within expected statistical limits.")


# ==========================================
# TAB 3: MEMORY LEAK INSPECTOR
# ==========================================
with tab_leaks:
    @st.fragment(run_every=f"{refresh_sec}s" if (auto_refresh or WorkloadManager.is_running()) else None)
    def render_leaks():
        st.markdown("### 🔍 Memory Leak Detection Engine")
        st.caption("Applies Ordinary Least Squares (OLS) Linear Regression across process RSS histories to detect monotonic growth (R² ≥ 0.75, positive slope).")

        sim_status = WorkloadManager.get_status()
        is_leak_sim = sim_status["is_running"] and (sim_status.get("mode") == "memory_leak")

        if is_leak_sim:
            phase_label = "Actively Allocating (+6 MB/s)" if sim_status.get("phase") == "leaking" else "Holding Memory for Inspection"
            st.markdown(f"""
            <div style="background: rgba(245, 158, 11, 0.15); border: 1px solid rgba(245, 158, 11, 0.4); border-radius: 10px; padding: 12px 18px; margin-bottom: 14px;">
                <div style="font-weight: 700; color: #fbbf24; font-size: 1.0rem; margin-bottom: 4px;">
                    💧 Linear Memory Leak Simulation Running in Background (PID: {sim_status['pid']})
                </div>
                <div style="color: #cbd5e1; font-size: 0.88rem;">
                    <strong>Phase:</strong> {phase_label} | <strong>Elapsed:</strong> {sim_status['elapsed_seconds']}s / {sim_status['total_duration']}s | <strong>Remaining:</strong> {sim_status['remaining_seconds']}s
                </div>
            </div>
            """, unsafe_allow_html=True)

        col_l1, col_l2 = st.columns([1, 3])
        with col_l1:
            if st.button("🔎 Run Full Process Leak Scan"):
                leak_detector = MemoryLeakDetector()
                with st.spinner("Analyzing process telemetry trends..."):
                    found_leaks = leak_detector.detect_leaks_from_db(db, window_seconds=600.0, require_active=True)
                    st.session_state["cached_ui_leaks"] = found_leaks
                if found_leaks:
                    st.success(f"Found {len(found_leaks)} potential memory leak candidate(s)!")
                else:
                    st.info("No linear memory leaks detected across currently running processes.")

        # If a memory leak simulation is actively running, perform fast auto-discovery
        if is_leak_sim:
            bg_leaks = monitor_svc.get_cached_leaks() if hasattr(monitor_svc, "get_cached_leaks") else []
            if bg_leaks:
                leaks = bg_leaks
                st.session_state["cached_ui_leaks"] = leaks
            else:
                leak_detector = MemoryLeakDetector()
                leaks = leak_detector.detect_leaks_from_db(db, window_seconds=300.0, require_active=True)
                if leaks:
                    st.session_state["cached_ui_leaks"] = leaks
                else:
                    leaks = st.session_state.get("cached_ui_leaks", [])
        else:
            leaks = st.session_state.get("cached_ui_leaks")
            if leaks is None:
                bg_leaks = monitor_svc.get_cached_leaks() if hasattr(monitor_svc, "get_cached_leaks") else []
                if bg_leaks:
                    leaks = bg_leaks
                    st.session_state["cached_ui_leaks"] = leaks
                else:
                    leak_detector = MemoryLeakDetector()
                    leaks = leak_detector.detect_leaks_from_db(db, window_seconds=300.0, require_active=True)
                    st.session_state["cached_ui_leaks"] = leaks

        # Always filter out any leak candidate whose process has exited or terminated
        if leaks:
            leaks = [l for l in leaks if psutil.pid_exists(l.pid)]
            st.session_state["cached_ui_leaks"] = leaks

        if leaks:
            leak_data = [l.to_dict() for l in leaks]
            df_leaks = pd.DataFrame(leak_data)

            st.dataframe(
                df_leaks[["pid", "name", "confidence", "growth_rate_mb_per_min", "r2_score", "initial_rss_mb", "latest_rss_mb", "total_growth_mb", "duration_seconds"]],
                width="stretch",
                hide_index=True
            )

            # Drill-down chart for selected PID
            selected_leak_pid = st.selectbox("Inspect Memory Trajectory for Process:", [l.pid for l in leaks], format_func=lambda x: f"PID {x} - {[l.name for l in leaks if l.pid == x][0]}")
            
            proc_history = db.get_process_history(pid=selected_leak_pid, limit=100)
            if proc_history:
                df_ph = pd.DataFrame(proc_history)
                df_ph["time_dt"] = pd.to_datetime(df_ph["timestamp"], unit='s')
                
                fig_leak_trend = px.line(
                    df_ph, x="time_dt", y="memory_rss_mb",
                    title=f"PID {selected_leak_pid} Resident Memory Growth (MB)",
                    labels={"time_dt": "Time", "memory_rss_mb": "RSS Memory (MB)"},
                    color_discrete_sequence=["#ef4444"]
                )
                fig_leak_trend.update_layout(
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(15, 23, 42, 0.4)",
                    yaxis=dict(gridcolor="rgba(255,255,255,0.06)"),
                    xaxis=dict(gridcolor="rgba(255,255,255,0.06)")
                )
                st.plotly_chart(fig_leak_trend, width="stretch")
                st.caption("ℹ️ **Linear Regression Trajectory:** Fits ordinary least squares (OLS) regression over process Resident Memory (RSS) histories. A high linearity fit (R² ≥ 0.75) and positive growth slope over multiple cycles distinguishes genuine memory leaks from normal heap allocations with garbage collection.")
            
            # Leak Diagnostics & Remediation Action Bar
            cand = next((l for l in leaks if l.pid == selected_leak_pid), None)
            if cand:
                latest_sys = db.get_latest_system_metric() or latest_metric
                leak_diag = RootCauseExplainer.explain_memory_leak(cand, latest_sys or {})
                
                st.markdown(f"""
                <div style="background: rgba(30, 41, 59, 0.7); border: 1px solid rgba(245, 158, 11, 0.4); border-radius: 10px; padding: 14px 18px; margin-top: 14px; margin-bottom: 14px;">
                    <div style="font-weight: 700; color: #fbbf24; font-size: 1.05rem; margin-bottom: 4px;">
                        💧 Root-Cause Memory Leak Analysis: {cand.name} (PID {cand.pid})
                    </div>
                    <div style="color: #cbd5e1; font-size: 0.92rem; line-height: 1.45; margin-bottom: 8px;">
                        {leak_diag['explanation']}
                    </div>
                    <div style="color: #fca5a5; font-size: 0.88rem; font-weight: 600;">
                        ⏳ {leak_diag['exhaustion_warning']}
                    </div>
                </div>
                """, unsafe_allow_html=True)

                is_prot, prot_reason = ProcessManager.is_protected(selected_leak_pid, cand.name)
                if is_prot:
                    st.warning(f"🛡️ {prot_reason} Cannot terminate protected process.")
                else:
                    l_act1, l_act2, l_act3 = st.columns([1.5, 1.5, 2])
                    with l_act1:
                        if st.button(f"🛑 End Leaking Process", key="leak_kill_btn", type="primary"):
                            if selected_leak_pid == WorkloadManager.get_active_pid():
                                WorkloadManager.stop_workload()
                            ok, msg = ProcessManager.terminate_process(selected_leak_pid)
                            if ok:
                                if "cached_ui_leaks" in st.session_state and st.session_state["cached_ui_leaks"]:
                                    st.session_state["cached_ui_leaks"] = [
                                        l for l in st.session_state["cached_ui_leaks"] if l.pid != selected_leak_pid
                                    ]
                                if hasattr(monitor_svc, "remove_cached_leak"):
                                    monitor_svc.remove_cached_leak(selected_leak_pid)
                                st.success(f"{msg} (Process terminated & removed from leak candidates)")
                                time.sleep(0.5)
                                st.rerun()
                            else:
                                st.error(msg)
                    with l_act2:
                        if st.button("🧹 Force Working Set Trim", key="leak_trim_btn"):
                            ok, msg = ProcessManager.trim_working_set(selected_leak_pid)
                            if ok:
                                st.success(msg)
                                time.sleep(0.5)
                                st.rerun()
                            else:
                                st.error(msg)
                    with l_act3:
                        if st.button("🔄 Terminate & Restart Process", key="leak_restart_btn"):
                            if selected_leak_pid == WorkloadManager.get_active_pid():
                                WorkloadManager.stop_workload()
                            ok, msg, new_pid = ProcessManager.restart_process(selected_leak_pid)
                            if ok:
                                if "cached_ui_leaks" in st.session_state and st.session_state["cached_ui_leaks"]:
                                    st.session_state["cached_ui_leaks"] = [
                                        l for l in st.session_state["cached_ui_leaks"] if l.pid != selected_leak_pid
                                    ]
                                if hasattr(monitor_svc, "remove_cached_leak"):
                                    monitor_svc.remove_cached_leak(selected_leak_pid)
                                st.success(f"{msg}")
                                time.sleep(0.5)
                                st.rerun()
                            else:
                                st.error(msg)
        elif is_leak_sim:
            st.info(f"⏳ **Collecting Baseline Telemetry:** Background process PID `{sim_status['pid']}` is actively leaking heap memory (+6 MB/s). Gathering {min(10, int(sim_status['elapsed_seconds']))}/10 observation samples for OLS regression. The leak curve will appear automatically!")
        else:
            st.markdown("""
            > [!TIP]
            > **No memory leaks currently detected.**
            > To test this live, switch to the **Workload Lab** tab and launch a synthetic memory leak simulation!
            """)

    render_leaks()


# ==========================================
# TAB 4: PROCESS EXPLORER
# ==========================================
with tab_processes:
    st.markdown("### 📋 Active Process Explorer")
    st.caption("ℹ️ **Process Telemetry Guide:** **RSS (Resident Set Size)** = physical RAM actively allocated to process working set. **VMS (Virtual Memory Size)** = total virtual memory space reserved. **Threads** = concurrent execution threads. High thread pools (>100) or high CPU pegging are candidates for CPU priority throttling.")

    if latest_procs:
        df_procs = pd.DataFrame(latest_procs)
        
        col_f1, col_f2, col_f3 = st.columns([2.5, 1.2, 0.8])
        with col_f1:
            search_query = st.text_input("🔍 Search by Process Name or PID:", placeholder="e.g. python, chrome, 1234")
        with col_f2:
            sort_by = st.selectbox("Sort By:", ["CPU %", "RSS Memory (MB)", "Virtual Memory (MB)", "Threads"])
        with col_f3:
            st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
            if st.button("🔄 Refresh", key="pe_refresh_list_btn", width="stretch"):
                st.rerun()

        sort_col_map = {
            "CPU %": "cpu_percent",
            "RSS Memory (MB)": "memory_rss_mb",
            "Virtual Memory (MB)": "memory_vms_mb",
            "Threads": "num_threads"
        }

        # Filter
        filtered_df = df_procs
        if search_query:
            query = search_query.strip().lower()
            filtered_df = filtered_df[
                filtered_df["name"].str.lower().str.contains(query) |
                filtered_df["pid"].astype(str).str.contains(query)
            ]

        # Sort
        filtered_df = filtered_df.sort_values(by=sort_col_map[sort_by], ascending=False)

        st.dataframe(
            filtered_df[["pid", "name", "cpu_percent", "memory_rss_mb", "memory_vms_mb", "memory_percent", "num_threads", "status", "read_mbs", "write_mbs"]].rename(columns={
                "pid": "PID",
                "name": "Process Name",
                "cpu_percent": "CPU %",
                "memory_rss_mb": "RSS (MB)",
                "memory_vms_mb": "VMS (MB)",
                "memory_percent": "RAM %",
                "num_threads": "Threads",
                "status": "Status",
                "read_mbs": "Read (MB/s)",
                "write_mbs": "Write (MB/s)"
            }),
            width="stretch",
            hide_index=True
        )

        # PID Details Inspector
        st.divider()
        st.markdown("#### 🔬 Detailed Process Inspector")
        sel_pid = st.number_input("Enter PID to Inspect:", min_value=1, value=int(filtered_df.iloc[0]["pid"]) if not filtered_df.empty else 1, step=1)
        
        from monitor.process_collector import ProcessCollector
        proc_details = ProcessCollector.get_process_details(int(sel_pid))
        if proc_details:
            d1, d2, d3, d4 = st.columns(4)
            d1.markdown(f"**Name:** `{proc_details['name']}`")
            d2.markdown(f"**User:** `{proc_details['username']}`")
            d3.markdown(f"**Status:** `{proc_details['status']}`")
            d4.markdown(f"**Threads:** `{proc_details['num_threads']}`")
            st.code(f"Command Line: {proc_details['cmdline']}", language="bash")

            # Process Actions Row
            is_prot, prot_reason = ProcessManager.is_protected(int(sel_pid), proc_details['name'])
            
            st.markdown("##### ⚙️ Process Actions:")
            if is_prot:
                st.warning(f"🛡️ {prot_reason} (Process termination disabled for system safety).")
            else:
                p_c1, p_c2, p_c3, p_c4 = st.columns(4)
                with p_c1:
                    if st.button("🛑 End Task (Graceful)", key="pe_term_btn", type="primary", width="stretch"):
                        ok, msg = ProcessManager.terminate_process(int(sel_pid), force=False)
                        if ok:
                            st.success(msg)
                            time.sleep(1)
                            st.rerun()
                        else:
                            st.error(msg)
                with p_c2:
                    if st.button("⚠️ Force Kill", key="pe_kill_btn", width="stretch"):
                        ok, msg = ProcessManager.terminate_process(int(sel_pid), force=True)
                        if ok:
                            st.success(msg)
                            time.sleep(1)
                            st.rerun()
                        else:
                            st.error(msg)
                with p_c3:
                    if st.button("🧹 Trim Working Set", key="pe_trim_btn", width="stretch"):
                        ok, msg = ProcessManager.trim_working_set(int(sel_pid))
                        if ok:
                            st.success(msg)
                            time.sleep(1)
                            st.rerun()
                        else:
                            st.error(msg)
                with p_c4:
                    if st.button("🔄 Restart Process", key="pe_restart_btn", width="stretch"):
                        ok, msg, new_pid = ProcessManager.restart_process(int(sel_pid))
                        if ok:
                            st.success(f"{msg}")
                            time.sleep(1)
                            st.rerun()
                        else:
                            st.error(msg)

                # Priority Adjuster
                st.markdown("##### 📉 Adjust Execution Priority:")
                prio_col1, prio_col2 = st.columns([2, 1])
                with prio_col1:
                    target_prio = st.selectbox(
                        "Target Priority Level:",
                        ["below_normal", "idle", "normal", "above_normal", "high"],
                        index=0,
                        key="pe_target_prio"
                    )
                with prio_col2:
                    if st.button("Apply Priority", key="pe_apply_prio_btn", width="stretch"):
                        ok, msg = ProcessManager.set_priority(int(sel_pid), target_prio)
                        if ok:
                            st.success(msg)
                            time.sleep(1)
                            st.rerun()
                        else:
                            st.error(msg)
        else:
            st.caption("Process not found or already terminated.")

        # --- Process Creation / Launch Tool ---
        st.divider()
        with st.expander("➕ Launch / Create New Process", expanded=False):
            st.markdown("Launch a new application, command, or script with configurable initial OS priority.")
            c_launch1, c_launch2 = st.columns([3, 1])
            with c_launch1:
                cmd_input = st.text_input("Command or Executable:", placeholder="e.g. notepad.exe, calc.exe, ping 127.0.0.1", key="launch_cmd_input")
            with c_launch2:
                init_prio = st.selectbox("Initial Priority:", ["normal", "below_normal", "idle", "above_normal"], key="launch_init_prio")

            if st.button("🚀 Launch Process", type="primary", key="execute_launch_btn"):
                if cmd_input.strip():
                    ok, msg, new_pid = ProcessManager.launch_process(cmd_input.strip(), priority=init_prio)
                    if ok:
                        st.success(f"{msg}")
                        monitor_svc.collect_and_store_cycle()
                        time.sleep(1)
                        st.rerun()
                    else:
                        st.error(msg)
                else:
                    st.warning("Please enter a command to execute.")


# ==========================================
# TAB 5: HISTORICAL TRENDS
# ==========================================
with tab_history:
    st.markdown("### 📈 Historical Performance Analytics")
    st.caption("ℹ️ **Historical Telemetry Analysis:** Evaluates long-term baseline trends and workload state transitions. Useful for capacity planning, detecting slow performance regressions, and evaluating whether peak usage patterns align with business activities.")
    
    range_option = st.selectbox("Select Historical Horizon:", ["Last 15 Minutes", "Last 1 Hour", "Last 6 Hours", "All Available Data"])
    
    horizon_seconds = {
        "Last 15 Minutes": 15 * 60,
        "Last 1 Hour": 60 * 60,
        "Last 6 Hours": 6 * 3600,
        "All Available Data": 48 * 3600
    }[range_option]

    cutoff_time = time.time() - horizon_seconds
    hist_metrics = db.get_recent_system_metrics(limit=500, since_timestamp=cutoff_time)
    hist_snapshots = db.get_recent_snapshots(limit=200)

    if hist_metrics:
        df_hist = pd.DataFrame(hist_metrics)
        df_hist["time_dt"] = pd.to_datetime(df_hist["timestamp"], unit='s')

        # Stat cards
        h1, h2, h3, h4 = st.columns(4)
        h1.metric("Average CPU", f"{df_hist['cpu_percent'].mean():.1f}%", f"Peak {df_hist['cpu_percent'].max():.1f}%")
        h2.metric("Average RAM", f"{df_hist['memory_percent'].mean():.1f}%", f"Peak {df_hist['memory_percent'].max():.1f}%")
        h3.metric("Peak Disk I/O", f"{(df_hist['disk_read_mbs'] + df_hist['disk_write_mbs']).max():.1f} MB/s")
        h4.metric("Samples Recorded", f"{len(df_hist)}")

        # Health Score Trend
        if hist_snapshots:
            df_snap = pd.DataFrame(hist_snapshots)
            df_snap["time_dt"] = pd.to_datetime(df_snap["timestamp"], unit='s')
            df_snap = df_snap[df_snap["timestamp"] >= cutoff_time].sort_values("timestamp")

            if not df_snap.empty:
                fig_health_trend = px.line(
                    df_snap, x="time_dt", y="health_score",
                    title="Health Score Trajectory Over Time",
                    labels={"time_dt": "Time", "health_score": "Health Score (0-100)"},
                    color_discrete_sequence=["#10b981"]
                )
                fig_health_trend.update_layout(
                    height=280,
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(15, 23, 42, 0.4)",
                    yaxis=dict(range=[0, 100], gridcolor="rgba(255,255,255,0.06)"),
                    xaxis=dict(gridcolor="rgba(255,255,255,0.06)")
                )
                st.plotly_chart(fig_health_trend, width="stretch")
                st.caption("ℹ️ **Health Trajectory:** Tracks system stability index across the selected time horizon. Dips identify contention events; flat lines at 85-100 indicate sustained nominal operations.")

                # Workload distribution chart
                c_wl1, c_wl2 = st.columns(2)
                with c_wl1:
                    wl_counts = df_snap["workload_type"].value_counts().reset_index()
                    wl_counts.columns = ["Workload Type", "Count"]
                    fig_wl_pie = px.pie(
                        wl_counts, values="Count", names="Workload Type",
                        title="Workload Classification Distribution",
                        hole=0.45,
                        color_discrete_sequence=px.colors.qualitative.Pastel
                    )
                    fig_wl_pie.update_layout(paper_bgcolor="rgba(0,0,0,0)")
                    st.plotly_chart(fig_wl_pie, width="stretch")
                    st.caption("ℹ️ **Workload Distribution:** Proportional breakdown of system behavior (CPU, Memory, Disk, Network, or Idle) across the historical window.")

                with c_wl2:
                    bn_counts = df_snap["primary_bottleneck"].value_counts().reset_index()
                    bn_counts.columns = ["Bottleneck", "Count"]
                    fig_bn_bar = px.bar(
                        bn_counts, x="Bottleneck", y="Count",
                        title="Bottleneck Frequency Breakdown",
                        color="Bottleneck",
                        color_discrete_sequence=px.colors.qualitative.Safe
                    )
                    fig_bn_bar.update_layout(
                        paper_bgcolor="rgba(0,0,0,0)",
                        plot_bgcolor="rgba(15, 23, 42, 0.4)",
                        yaxis=dict(gridcolor="rgba(255,255,255,0.06)"),
                        xaxis=dict(gridcolor="rgba(255,255,255,0.06)")
                    )
                    st.plotly_chart(fig_bn_bar, width="stretch")
                    st.caption("ℹ️ **Bottleneck Frequency:** Frequency distribution of identified resource constraints to guide hardware upgrades or optimization priorities.")
    else:
        st.info("Insufficient historical telemetry for this time horizon. More data will accumulate as the monitor runs.")


# ==========================================
# TAB 6: WORKLOAD LAB (LIVE TESTING)
# ==========================================
with tab_stress:
    @st.fragment(run_every=f"{refresh_sec}s" if (auto_refresh or WorkloadManager.is_running()) else None)
    def render_workload_lab():
        st.markdown("### 🧪 Workload Simulator & Stress Lab")
        st.caption("Generate synthetic workloads to verify real-time classification, bottleneck identification, memory leak detection, and anomaly logging.")

        sim_col1, sim_col2 = st.columns([1.5, 2.5])

        sim_status = WorkloadManager.get_status()
        is_sim_running = sim_status["is_running"]

        mode_names = {
            "cpu": "🔥 CPU Stress (Multi-Core Burn)",
            "memory_leak": "💧 Linear Memory Leak (+3MB/step)",
            "disk": "💽 Disk I/O Saturation (50+ MB/s)",
            "anomaly": "⚡ Instantaneous Spike Burst"
        }

        with sim_col1:
            st.markdown("##### 🚀 Workload Simulation Control")

            if is_sim_running:
                active_mode = sim_status.get("mode") or "workload"
                active_mode_label = mode_names.get(active_mode, active_mode)
                phase = sim_status.get("phase", "active")
                phase_badge = "💧 Leaking Memory (+6 MB/s)" if phase == "leaking" else ("⏸️ Holding Memory in RAM" if phase == "holding" else "⚡ Active Stress")

                st.markdown(f"""
                <div style="background: rgba(16, 185, 129, 0.12); border: 1px solid rgba(16, 185, 129, 0.35); border-radius: 10px; padding: 14px 18px; margin-bottom: 12px;">
                    <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 4px;">
                        <span style="font-weight: 700; color: #34d399; font-size: 0.95rem;">
                            🟢 Background Process Running
                        </span>
                        <span style="font-size: 0.8rem; background: rgba(52, 211, 153, 0.2); color: #34d399; padding: 2px 8px; border-radius: 9999px; font-weight: 600;">
                            PID {sim_status['pid']}
                        </span>
                    </div>
                    <div style="color: #f8fafc; font-size: 1.05rem; font-weight: 600; margin-bottom: 6px;">
                        {active_mode_label}
                    </div>
                    <div style="color: #94a3b8; font-size: 0.82rem;">
                        <strong>Phase:</strong> {phase_badge}
                    </div>
                    <div style="color: #94a3b8; font-size: 0.82rem; margin-top: 2px;">
                        <strong>Elapsed:</strong> {sim_status['elapsed_seconds']}s / {sim_status['total_duration']}s &nbsp;|&nbsp; <strong>Remaining:</strong> {sim_status['remaining_seconds']}s
                    </div>
                </div>
                """, unsafe_allow_html=True)

                st.progress(sim_status["progress"])

                # Real-Time Process Telemetry Cards
                live_m = sim_status.get("live_metrics")
                if live_m:
                    st.markdown(f"""
                    <div style="display: flex; gap: 8px; margin-top: 8px; margin-bottom: 12px; font-family: 'JetBrains Mono', monospace; font-size: 0.82rem; color: #cbd5e1;">
                        <div style="flex: 1; background: rgba(15,23,42,0.65); padding: 8px 10px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.06); text-align: center;">
                            <div style="font-size: 0.72rem; color: #94a3b8;">CPU LOAD</div>
                            <strong>{live_m.get('cpu_percent', 0.0)}%</strong>
                        </div>
                        <div style="flex: 1; background: rgba(15,23,42,0.65); padding: 8px 10px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.06); text-align: center;">
                            <div style="font-size: 0.72rem; color: #94a3b8;">RSS MEMORY</div>
                            <strong>{live_m.get('rss_mb', 0.0)} MB</strong>
                        </div>
                        <div style="flex: 1; background: rgba(15,23,42,0.65); padding: 8px 10px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.06); text-align: center;">
                            <div style="font-size: 0.72rem; color: #94a3b8;">THREADS</div>
                            <strong>{live_m.get('num_threads', 1)}</strong>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)

                if st.button("🛑 Stop Simulation", type="secondary", width="stretch"):
                    ok, stop_msg = WorkloadManager.stop_workload()
                    if ok:
                        st.success(stop_msg)
                    else:
                        st.error(stop_msg)
                    time.sleep(0.5)
                    st.rerun()

                st.info("💡 **Background Execution Active:** This simulation is running independently in the OS. You can switch to other tabs (such as **💧 Memory Leaks** or **📊 Overview**) and it will continue running without interruption!")

            else:
                if sim_status.get("status") in ("COMPLETED", "STOPPED"):
                    last_pid = sim_status.get("pid")
                    last_mode = sim_status.get("mode", "simulation")
                    status_verb = "completed successfully" if sim_status.get("status") == "COMPLETED" else "was stopped"
                    st.success(f"Previous {last_mode} simulation {status_verb} (PID: {last_pid}).")

                sim_mode = st.selectbox(
                    "Select Scenario:",
                    ["cpu", "memory_leak", "disk", "anomaly"],
                    format_func=lambda x: mode_names[x]
                )
                sim_duration = st.slider("Duration (seconds):", min_value=5, max_value=60, value=20, step=5)

                sim_hold = 15
                if sim_mode == "memory_leak":
                    sim_hold = st.slider(
                        "Hold memory after leak (seconds):",
                        min_value=0, max_value=60, value=15, step=5,
                        help="Keeps allocated memory resident in RAM after the growth phase finishes so you have time to switch to the Memory Leaks tab and inspect or remediate."
                    )

                if st.button("▶️ Launch Background Workload", type="primary", width="stretch"):
                    ok, msg, pid = WorkloadManager.start_workload(
                        mode=sim_mode,
                        duration=sim_duration,
                        hold=sim_hold
                    )
                    if ok:
                        st.success(f"🚀 Started {sim_mode} simulation in background (PID {pid})!")
                        monitor_svc.collect_and_store_cycle()
                        time.sleep(0.3)
                        st.rerun()
                    else:
                        st.error(msg)

            with st.expander("📄 Simulator Log Output", expanded=is_sim_running):
                logs = WorkloadManager.get_recent_logs(20)
                st.code(logs or "No logs available.")

        with sim_col2:
            st.markdown("##### 📖 Expected Observable Effects")
            selected_mode = sim_status.get("mode") if is_sim_running else sim_mode
            effects = {
                "cpu": """
                - **Workload Classification:** Transitions to `CPU-intensive`.
                - **Bottleneck Detection:** Flags `CPU_BOUND` with culprit worker thread.
                - **Health Score:** Health score drops based on CPU saturation severity.
                """,
                "memory_leak": """
                - **Memory Leak Detector:** Registers high R² ≥ 0.95 regression score and steady positive slope.
                - **Anomaly Event:** Generates a `memory_leak` high-severity alert.
                - **Memory Tab:** Shows the rising RSS curve in the Leak Inspector drilldown.
                """,
                "disk": """
                - **Workload Classification:** Transitions to `Disk-intensive`.
                - **Bottleneck Detection:** Flags `DISK_IO_BOTTLENECK` when throughput exceeds 50 MB/s.
                - **Disk Timeline:** Displays synchronized read/write MB/s throughput peaks.
                """,
                "anomaly": """
                - **Anomaly Detector:** Unsupervised Isolation Forest / Z-score flags multi-metric deviation.
                - **Anomaly Events Log:** Records timestamped anomaly event with severity rating.
                """
            }.get(selected_mode, "")
            st.markdown(effects)

    render_workload_lab()


# --- AUTO-REFRESH STATUS ---
if auto_refresh:
    st.caption(f"⚡ Live Telemetry stream active (updating every {refresh_sec}s via native Streamlit fragment)")
