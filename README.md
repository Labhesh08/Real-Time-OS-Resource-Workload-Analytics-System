# ⚡ Real-Time OS Resource & Workload Analytics System

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://real-time-os-resource-workload-analytics-system.streamlit.app/)

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.44%2B-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![Plotly](https://img.shields.io/badge/Plotly-5.18%2B-3F4F75?logo=plotly&logoColor=white)](https://plotly.com/)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-1.3%2B-F7931E?logo=scikit-learn&logoColor=white)](https://scikit-learn.org/)
[![SQLite](https://img.shields.io/badge/SQLite-WAL%20Mode-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![Tests](https://img.shields.io/badge/pytest-31%20passed-10B981?logo=pytest&logoColor=white)](#9-actual-results--verification)

> **Official Project Title:** *Real-Time OS Resource & Workload Analytics System* (Intelligent OS Health & Performance Analytics System)  
> **🚀 Live Demo (Streamlit Community Cloud):** [https://real-time-os-resource-workload-analytics-system.streamlit.app/](https://real-time-os-resource-workload-analytics-system.streamlit.app/)

> **☁️ Important Note on Cloud Hosting:** When deployed on Streamlit Community Cloud, all displayed CPU, RAM, swap, disk, network, and process metrics reflect the **hosted Linux cloud container**, **not** the visitor's personal computer. To monitor your own PC in real time, clone and run the application locally.

---

## 1. Project Introduction & Abstract

Modern operating systems multiplex CPU cores, physical RAM, virtual swap space, storage queues, network interfaces, and hundreds of concurrent threads across competing processes. Conventional task managers display instantaneous utilization values but rarely explain *why* contention occurs, *which* process is driving a sustained leak, or *how* current activity deviates from historical baselines.

The **Real-Time OS Resource & Workload Analytics System** is a Python-based observability, diagnostics, and controlled remediation platform. It couples a **decoupled dual-thread background collector** (`psutil` → SQLite in Write-Ahead Logging mode) with an **asynchronous analytics engine** (weighted health scoring, rule-based bottleneck isolation, workload classification, Isolation Forest + statistical Z-score/IQR anomaly detection, Ordinary Least Squares memory-leak regression, and root-cause attribution) presented through an interactive six-tab **Streamlit & Plotly** dashboard.

---

## 2. Problem Statement & Objectives

### Problem Statement
Standard OS monitors report raw point-in-time counters without:
- Historical persistence or rolling baseline context to distinguish normal bursts from true anomalies.
- Automated correlation across CPU, RAM, swap, disk I/O, and thread contention to identify the *primary* bottleneck and culprit process.
- Statistical trend detection for slow, monotonic Resident Set Size (RSS) growth indicative of memory leaks.
- Safe, guardrail-protected remediation workflows linked directly to diagnostic findings.

### Objectives
1. Collect continuous, non-blocking OS and top-process telemetry at a configurable 1-second cadence without stalling the UI thread.
2. Persist time-series metrics, anomalies, and health snapshots efficiently using SQLite WAL mode with automatic retention pruning.
3. Classify active host workloads (`CPU-intensive`, `Memory-intensive`, `Disk-intensive`, `Network-intensive`, `Mixed`, `Idle`).
4. Detect univariate and multivariate anomalies using combined statistical (Z-score, IQR) and unsupervised ML (Isolation Forest with NumPy fallback) techniques.
5. Detect active process memory leaks using OLS linear regression with recency, liveness, and PID-recycling guards.
6. Provide actionable root-cause explanations and safe process controls protected against terminating critical OS subsystems or the monitor itself.
7. Support both full local PC monitoring (Windows/Linux) and safe deployment on Streamlit Community Cloud with explicit environment labeling.

---

## 3. Operating System Concepts

This project directly models and visualizes core operating system principles:

| OS Concept | Implementation in This System |
| :--- | :--- |
| **CPU Scheduling & Core Affinity** | Per-core vs. aggregate utilization monitoring, single-core pegging detection, and process scheduling priority throttling (`nice` on POSIX, priority classes on Windows). |
| **Virtual Memory, RSS & Paging** | Tracks Resident Set Size (`RSS`), Virtual Memory Size (`VMS`), physical RAM pressure, swap/pagefile usage, and Windows working-set trimming (`EmptyWorkingSet`). |
| **I/O Subsystem & Throughput** | Delta-based disk read/write throughput (MB/s), root volume space utilization, per-process I/O counters, and network TX/RX rates. |
| **Concurrency & Thread Contention** | System-wide thread counts (via fast Windows `Toolhelp32Snapshot` with POSIX `psutil` fallback), thread-explosion detection, and decoupled producer–consumer worker threads with a bounded `queue.Queue`. |
| **Process Lifecycle & Guardrails** | Graceful termination (`terminate` with timeout) vs. force kill, restart, launch, self-process protection, critical OS process shielding, and PID-recycling checks during leak analysis. |
| **Persistence & Concurrency Control** | Thread-local SQLite connections in **WAL (Write-Ahead Logging)** mode (`PRAGMA synchronous=NORMAL`, `busy_timeout=30000`, `wal_autocheckpoint=1000`) allowing concurrent writes and dashboard reads. |

---

## 4. Resource Monitoring & Workload Analytics Methodology

1. **Telemetry Acquisition (Worker Thread 1 — `OSCP-TelemetryCollector`):**
   - Collects system-wide CPU (overall + per-core + frequency), RAM, swap, disk usage, delta disk/network I/O, and process/thread counts every `COLLECTION_INTERVAL` (default `1.0s`).
   - Collects top-`N` processes (default `35`) using a two-pass strategy: fast metadata/CPU/RAM sweep across all processes, followed by targeted thread/I/O inspection only for top CPU/RAM consumers (plus any active simulated workload).
   - Writes system metrics and batched process records into SQLite WAL while tracking stage latencies (`collection_duration_ms`, `database_write_duration_ms`, `telemetry_interval_s`).

2. **Asynchronous Analytics (Worker Thread 2 — `OSCP-AnalyticsEngine`):**
   - Receives `(sys_metrics, proc_metrics, iteration)` frames via a non-blocking bounded queue (`maxsize=10`). If busy, the oldest frame is dropped to prevent queue lag.
   - Executes **Anomaly Detection**, periodic **Memory Leak Scanning**, **Bottleneck Analysis**, **Workload Classification**, **Root-Cause Explanation**, and **Composite Health Scoring**.
   - Debounces duplicate anomaly alerts (`ANOMALY_DEBOUNCE_SECONDS = 30.0s`) and periodically prunes records older than `METRICS_HISTORY_RETENTION_HOURS` (default `48h`).

3. **UI Rendering (`app.py`):**
   - Uses `@st.fragment(run_every=...)` for live auto-refreshing panels without full-page reloads.
   - Automatically detects cloud-hosting environments (`STREAMLIT_SHARING_MODE`, `/mount/src`, `/home/appuser`, `OSCP_CLOUD_MODE`) and prominently labels cloud metrics as hosted container telemetry.

---

## 5. Complete Verified Feature Inventory

### Dashboard Tabs (`app.py`)
| Tab | Verified Capabilities |
| :--- | :--- |
| **1. Overview & Telemetry** | Radial Health Score gauge (0–100), weighted pillar subscores (CPU, Memory, Disk, Process), KPI cards, workload badge, live root-cause quick actions, and auto-refreshing CPU / Memory / Disk / Network timeline charts. |
| **2. Bottlenecks & Anomalies** | Active bottleneck severity banner, culprit attribution, root-cause explanation card with safe remediation buttons, and filterable anomaly event stream (`statistical_zscore`, `isolation_forest` / `multivariate_ml`, `memory_leak`). |
| **3. Memory Leaks** | Live OLS linear regression leak table (RSS growth, slope MB/min, `R²`, confidence tier, estimated minutes to RAM exhaustion), RSS trend drilldown chart, and remediation controls. |
| **4. Process Explorer** | Searchable/sortable live process table, single-process inspector (username, cmdline, RSS/VMS, threads, status), graceful terminate, force kill, restart, priority adjustment, working-set trim (Windows), and protected-process guardrails. |
| **5. Historical Trends** | Lookback horizon analytics from stored SQLite snapshots: health score trajectory, workload classification distribution pie chart, and bottleneck frequency breakdown bar chart. |
| **6. Workload Lab** | Detached background stress-testing UI (`cpu`, `memory_leak`, `disk`, `anomaly`) with configurable duration, hold phase (for memory leak inspection), live process metrics, stop control, and log viewer. |

### Sidebar Diagnostics & Controls
- Host OS specs (OS, cores/threads, total RAM, uptime, and **Local vs. Cloud Container** source badge)
- Background collector daemon status (`Start`, `Stop`, manual `Collect` cycle)
- Auto-refresh toggle & interval slider (`1–10s`)
- Live pipeline latency diagnostics card (`Telemetry Interval`, `Collection Duration`, `Database Write`, `Analytics Duration`, `Latest Data Age`)
- Safeguards & Prevention policy indicator (OS-aware) + optional auto-throttle runaway CPU toggle

### CLI & Background Utilities
- Headless daemon: `python -m monitor.background_service`
- Standalone synthetic workload simulator: `tools/workload_simulator.py` (`--mode cpu|memory_leak|disk|anomaly`)

---

## 6. Mathematical Formulations & Algorithms

### 6.1 Composite System Health Score (`analytics/health_scorer.py`)
Given pillar subscores $S_{\text{cpu}}, S_{\text{mem}}, S_{\text{disk}}, S_{\text{proc}} \in [5, 100]$ and configured weights $(w_{\text{cpu}}, w_{\text{mem}}, w_{\text{disk}}, w_{\text{proc}}) = (0.30, 0.30, 0.20, 0.20)$:

$$S_{\text{weighted}} = 0.30 S_{\text{cpu}} + 0.30 S_{\text{mem}} + 0.20 S_{\text{disk}} + 0.20 S_{\text{proc}}$$

$$S_{\text{final}} = \operatorname{clip}\!\left(S_{\text{weighted}} - \min(D_{\text{anomaly}}, 20.0) - \min(0.25\,P_{\text{bottleneck}}, 15.0),\; 5.0,\; 100.0\right)$$

- **Anomaly deductions** per alert: `CRITICAL = 8.0`, `HIGH = 4.0`, `MEDIUM = 1.5` (capped at `20.0`).
- **Status bands:** `Optimal` ($\ge 85$), `Moderate` ($65\text{–}84.9$), `Critical` ($< 65$).
- **CPU subscore** applies piecewise linear decay across $[0,50]$, $(50,80]$, $(80,95]$, and $(95,100]$, plus an `8.0`-point penalty if any core is $\ge 95\%$ while average core load is $< 50\%$.
- **Memory subscore** applies piecewise linear decay across $[0,60]$, $(60,80]$, $(80,92]$, and $(92,100]$, plus swap penalties (`-10` if swap $> 25\%$, `-20` if swap $> 50\%$).

### 6.2 Anomaly Detection (`analytics/anomaly_detector.py`)
Combines three complementary detectors over a sliding window (`ANOMALY_WINDOW_SIZE = 30`, minimum 10–15 samples):

1. **Rolling Z-Score** (flagged when value exceeds a metric-specific soft minimum AND $z \ge 3.0$):
   $$z = \frac{x - \mu}{\sigma}$$
2. **Interquartile Range (IQR)** (with multiplier $k = 2.0$):
   $$\text{IQR} = Q_{75} - Q_{25}, \qquad \text{upper} = Q_{75} + 2.0 \cdot \text{IQR}$$
3. **Multivariate Unsupervised ML:**
   - Primary: `sklearn.ensemble.IsolationForest` (`n_estimators = 35`, `contamination = 0.02`, `random_state = 42`) across 9 normalized system features (`cpu_percent`, `memory_percent`, `swap_percent`, `disk_read_mbs`, `disk_write_mbs`, `net_sent_mbs`, `net_recv_mbs`, `process_count`, `thread_count`).
   - Fallback (if compiled sklearn C-extensions are blocked): pure-NumPy normalized Euclidean outlier distance:
     $$d_i = \sqrt{\sum_{j=1}^{p} \left(\frac{x_{ij} - \mu_j}{\max(\sigma_j, 1.0)}\right)^2}$$
     flagging samples with $d_i > Q_{1 - \text{contamination}}(d)$.
   - An ML alert is emitted only when `prediction == -1` and `decision_score < -0.04`.

### 6.3 Memory Leak Detection via OLS Regression (`analytics/memory_leak_detector.py`)
For each active process with $n \ge 10$ samples, observed duration $\ge 10\text{s}$, and absolute growth $\ge 10.0\text{ MB}$ over relative timestamps $t_i = \tau_i - \tau_0$ and RSS values $y_i$:

$$\hat{\beta}_1 = \frac{n \sum t_i y_i - \sum t_i \sum y_i}{n \sum t_i^2 - \left(\sum t_i\right)^2}, \qquad \hat{\beta}_0 = \frac{\sum y_i - \hat{\beta}_1 \sum t_i}{n}$$

$$R^2 = 1 - \frac{\sum (y_i - (\hat{\beta}_1 t_i + \hat{\beta}_0))^2}{\sum (y_i - \bar{y})^2}$$

- **Leak criteria:** $\hat{\beta}_1 \ge 0.05\text{ MB/s}$ (~$3\text{ MB/min}$) and $R^2 \ge 0.75$.
- **Confidence tiers:**
  - `HIGH_CONFIDENCE`: $R^2 \ge 0.90$ and total growth $\ge 30\text{ MB}$
  - `PROBABLE`: $R^2 \ge 0.80$ and total growth $\ge 15\text{ MB}$
  - `SUSPECTED`: otherwise (meeting minimum criteria)
- **Estimated time to RAM exhaustion:**
  $$T_{\text{exhaustion}} = \frac{\text{RAM}_{\text{available (MB)}}}{60 \cdot \hat{\beta}_1} \quad (\text{minutes})$$
- **Active-process guards:** verifies PID existence, non-zombie status, telemetry recency ($\le 25\text{s}$), and process name match against PID recycling.

### 6.4 Workload Classification (`analytics/workload_classifier.py`)
Computes normalized intensity scores in $[0, 1]$:
- $I_{\text{cpu}} = \min\!\left(\frac{\max(\text{cpu}, 0.85 \cdot \max(\text{cores}))}{100}, 1\right)$
- $I_{\text{mem}} = \min\!\left(\frac{0.8 \cdot \text{ram} + 0.2 \cdot \text{swap}}{100}, 1\right)$
- $I_{\text{disk}} = \min\!\left(\frac{\text{read\_mbs} + \text{write\_mbs}}{35.0}, 1\right)$
- $I_{\text{net}} = \min\!\left(\frac{\text{sent\_mbs} + \text{recv\_mbs}}{18.0}, 1\right)$

Returns `Idle` if $\text{cpu} < 20\%$, total disk $< 2\text{ MB/s}$, and total network $< 1\text{ MB/s}$; `Mixed` if two or more active dimensions are within a margin $< 0.25$; otherwise selects the dominant resource pillar.

### 6.5 Bottleneck Scoring & Root-Cause Attribution
`BottleneckDetector` computes normalized pressure scores across `CPU_BOUND`, `MEMORY_EXHAUSTION`, `DISK_IO_BOTTLENECK`, `THREAD_CONTENTION`, and `RUNAWAY_PROCESS` (filtering out active pressures $< 0.5$ and self-monitor PIDs). `RootCauseExplainer` translates the primary bottleneck into a human-readable explanation, attribution share, urgency tier, and safe recommended action (`KILL_PROCESS`, `LOWER_PRIORITY`, `TRIM_MEMORY`, or `NO_ACTION`).

---

## 7. System Architecture & Workflow

```mermaid
flowchart LR
    OS["Host OS / Cloud Container<br/>(psutil + Windows Toolhelp32)"] --> TC["Telemetry Worker Thread<br/>(OSCP-TelemetryCollector, 1s)"]
    TC -->|"WAL writes"| DB[("SQLite Database<br/>os_monitor.db (WAL)")]
    TC -->|"bounded queue (maxsize=10)"| AE["Analytics Worker Thread<br/>(OSCP-AnalyticsEngine)"]
    DB -->|"rolling window"| AE
    AE --> AD["AnomalyDetector<br/>(IsolationForest / Z-score / IQR)"]
    AE --> LD["MemoryLeakDetector<br/>(OLS Regression)"]
    AE --> BD["BottleneckDetector +<br/>RootCauseExplainer"]
    AE --> WC["WorkloadClassifier"]
    AE --> HS["HealthScorer (0–100)"]
    AD & LD & BD & WC & HS --> DB
    DB -->|"st.fragment live reads"| UI["Streamlit & Plotly Dashboard<br/>(app.py — 6 Tabs)"]
    UI -->|"guarded controls"| PM["ProcessManager"]
    UI -->|"detached subprocess"| WM["WorkloadManager<br/>(workload_simulator.py)"]
```

### Repository Structure
```text
os-resource-workload-analytics/
├── app.py                              # Main Streamlit entry point & 6-tab dashboard
├── config.py                           # Thresholds, intervals & ML parameters (env-overridable)
├── conftest.py                         # Pytest configuration & path fixtures
├── pytest.ini                          # Pytest settings
├── requirements.txt                    # Minimal runtime dependencies
├── .gitignore                          # Excludes caches, runtime DBs, IDE files, local docs
├── .streamlit/
│   └── config.toml                     # Dark theme & headless server configuration
├── analytics/
│   ├── anomaly_detector.py             # IsolationForest (+ NumPy fallback), Z-score & IQR
│   ├── bottleneck_detector.py          # Multi-resource bottleneck pressure engine
│   ├── health_scorer.py                # Weighted 0–100 composite health scoring
│   ├── memory_leak_detector.py         # OLS regression leak detector with liveness guards
│   ├── root_cause_explainer.py         # Attribution & safe remediation recommender
│   └── workload_classifier.py          # Intensity-based workload classification
├── database/
│   └── db_manager.py                   # Thread-local SQLite (WAL) persistence & pruning
├── monitor/
│   ├── background_service.py           # Decoupled dual-thread telemetry & analytics daemon
│   ├── process_collector.py            # Two-pass non-blocking top-process collector
│   ├── process_manager.py              # Protected process controls (terminate/nice/trim)
│   ├── system_collector.py             # Host metrics collector (Windows + Linux fallback)
│   └── workload_manager.py             # Detached background workload subprocess manager
├── tools/
│   └── workload_simulator.py           # CLI stress generator (cpu, memory_leak, disk, anomaly)
└── tests/
    ├── test_analytics.py
    ├── test_performance_and_latency.py
    ├── test_process_manager.py
    ├── test_root_cause_explainer.py
    └── test_workload_manager.py
```

---

## 8. Technology Stack

| Layer | Technology | Minimum Version | Purpose |
| :--- | :--- | :--- | :--- |
| **Language** | Python | `3.10+` | Core runtime |
| **System Telemetry** | `psutil` | `>=5.9.0` | Cross-platform CPU, RAM, swap, disk, network & process metrics |
| **Data Processing** | `pandas`, `numpy` | `>=2.0.0`, `>=1.24.0` | Windowed time-series processing, OLS math & fallback detector |
| **Machine Learning** | `scikit-learn` | `>=1.3.0` | Unsupervised `IsolationForest` multivariate anomaly detection |
| **Persistence** | SQLite (WAL mode) | stdlib `sqlite3` | Thread-local time-series storage with indexed queries & auto-pruning |
| **Visualization & UI** | `streamlit`, `plotly` | `>=1.44.0`, `>=5.18.0` | Interactive dark-themed dashboard with `@st.fragment` live updates |
| **Testing** | `pytest` | dev/test | Automated unit, latency, concurrency & guardrail verification |

---

## 9. Actual Results & Verification

### Automated Test Suite Execution
Executed on Windows 11 / Python `3.12.10` (`pytest 9.1.1`) against the unmodified core modules:

```text
python -m pytest tests/ -v
============================= 31 passed in 21.61s =============================
```

| Test Module | Tests | Status | Verified Coverage |
| :--- | :---: | :---: | :--- |
| `tests/test_analytics.py` | 14 | ✅ PASSED | Bottleneck rules (normal/CPU/RAM/disk), workload classification (all 5 classes), OLS leak detection (positive & negative), health scorer (optimal & degraded), SQLite CRUD |
| `tests/test_performance_and_latency.py` | 7 | ✅ PASSED | Collection interval config, collector timing, non-blocking process fields, SQLite WAL concurrency, latency diagnostics, decoupled worker execution, active guardrails |
| `tests/test_process_manager.py` | 3 | ✅ PASSED | Protected process guardrails, process lifecycle & priority adjustment, invalid command handling |
| `tests/test_root_cause_explainer.py` | 4 | ✅ PASSED | CPU-bound diagnosis, memory-leak explanation, nominal state, self-monitor protection |
| `tests/test_workload_manager.py` | 3 | ✅ PASSED | Background workload lifecycle, memory leak background run, exited process exclusion |
| **Total** | **31** | **✅ 31/31 PASSED** | **Zero failures, zero errors** |

### Tested Runtime Environment
Verified imports and versions in the test environment: `streamlit 1.63.0`, `psutil 7.2.2`, `pandas 3.0.5`, `numpy 2.5.3`, `scikit-learn 1.9.1`, `plotly 7.0.0`.

*(No fabricated benchmark numbers or synthetic screenshots are included. Live telemetry charts, radial health gauges, RSS regression plots, and latency diagnostics populate dynamically from the active host or cloud container upon launch.)*

---

## 10. Installation & Execution Instructions

### Local Setup (Monitors Your Own PC)
```bash
git clone https://github.com/<your-username>/os-resource-workload-analytics.git
cd os-resource-workload-analytics
python -m pip install -r requirements.txt
streamlit run app.py
```
The dashboard launches at `http://localhost:8501`. The background telemetry service starts automatically and initializes `os_monitor.db` locally.

### Optional CLI Commands
```bash
# Run automated test suite
python -m pytest tests/ -v

# Run headless telemetry daemon without web UI
python -m monitor.background_service

# Run synthetic workloads from CLI
python tools/workload_simulator.py --mode cpu --duration 15
python tools/workload_simulator.py --mode memory_leak --duration 20
python tools/workload_simulator.py --mode disk --duration 15
python tools/workload_simulator.py --mode anomaly --duration 10
```

### Environment Variables (`config.py`)
| Variable | Default | Description |
| :--- | :--- | :--- |
| `OSCP_DATABASE_PATH` | `os_monitor.db` | SQLite telemetry database file path |
| `OSCP_COLLECTION_INTERVAL` | `1.0` | Telemetry collection cadence (seconds) |
| `OSCP_DASHBOARD_REFRESH_INTERVAL` | `1.0` | Default UI auto-refresh interval (seconds) |
| `OSCP_TOP_PROCESSES_COUNT` | `35` | Maximum top processes persisted per cycle |
| `OSCP_RETENTION_HOURS` | `48` | Historical telemetry retention window (hours) |
| `OSCP_ISOLATION_ESTIMATORS` | `35` | Number of trees in `IsolationForest` |
| `OSCP_CLOUD_MODE` | *(auto)* | Set `true` to force cloud-environment labeling |

---

## 11. Limitations & Future Scope

### Current Limitations
- **Cloud hosting scope:** Streamlit Community Cloud monitors the ephemeral Linux container, not a visitor's local machine. Local installation is required for personal PC telemetry.
- **Platform-specific APIs:** Working-set memory trimming (`EmptyWorkingSet`) and `Toolhelp32` thread enumeration are Windows-only; on Linux, working-set trimming returns an informative unsupported message and thread count uses a `psutil.pids()` approximation fallback.
- **Privilege restrictions:** Altering priority or terminating elevated/system processes requires administrator/root privileges.
- **Ephemeral cloud storage:** SQLite history on Community Cloud resets when the container restarts.
- **Linux protected PIDs:** `PROTECTED_PIDS` currently explicitly lists Windows kernel PIDs `{0, 4}` (plus self-protection of the active Python/Streamlit monitor runtime).

### Future Scope
- Add Linux-specific critical PID protection (e.g., PID `1` / `systemd`).
- Add accurate Linux thread counting via `/proc` or `p.num_threads()` summation when `Toolhelp32` is unavailable.
- Support optional external time-series backends (Prometheus / InfluxDB / PostgreSQL) for persistent multi-host telemetry.
- Add downloadable CSV/PDF diagnostic incident reports and configurable alert webhooks (Slack/Discord/email).

---

## 12. Verified Contributors

- **Labhesh Prashant Sarode** — Project Author & Maintainer

---

## 13. Live Streamlit Deployment

### Exact Streamlit Community Cloud Settings
| Setting | Value |
| :--- | :--- |
| **Platform** | [Streamlit Community Cloud](https://share.streamlit.io/) |
| **Branch** | `main` |
| **Main file path** | `app.py` |
| **Python dependencies** | `requirements.txt` (`streamlit>=1.44.0`) |
| **Theme & server config** | `.streamlit/config.toml` |
| **Live URL** | [https://real-time-os-resource-workload-analytics-system.streamlit.app/](https://real-time-os-resource-workload-analytics-system.streamlit.app/) |
