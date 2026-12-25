# ⚡ Intelligent OS Health & Performance Analytics System

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.32%2B-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![Plotly](https://img.shields.io/badge/Plotly-5.18%2B-3F4F75?logo=plotly&logoColor=white)](https://plotly.com/)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-1.3%2B-F7931E?logo=scikit-learn&logoColor=white)](https://scikit-learn.org/)
[![SQLite](https://img.shields.io/badge/SQLite-WAL%20Mode-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)

An interactive, real-time operating system telemetry, anomaly detection, and root-cause analytics dashboard built with **Python**, **Streamlit**, **Plotly**, **scikit-learn**, and **SQLite (WAL)**.

> **Live Demo:** *Deployment link will be added here once hosted on Streamlit Community Cloud.*

---

## ✨ Key Features

- **📊 Overview & Telemetry** — Composite radial health score (0–100), real-time KPI cards (CPU, RAM, Swap, Disk I/O, Network, Threads), workload badge classification, and live timeline charts.
- **⚠️ Bottlenecks & Anomalies** — Automated root-cause diagnosis pinpointing the exact subsystem and culprit process, combining **Isolation Forest**, **Z-score**, and **IQR** anomaly detection with debounced alerting.
- **🔍 Memory Leaks** — Ordinary Least Squares (OLS) linear regression on per-process RSS history to detect persistent heap growth (`R² ≥ 0.75`), growth slope (MB/min), and time-to-exhaustion estimates.
- **📋 Process Explorer** — Live searchable/sortable process table with inspector, priority throttling, working-set memory trimming (Windows), and safe process termination guarded against killing critical OS processes or the monitor itself.
- **📈 Historical Trends** — Configurable lookback window (15m to 48h) with health trajectory, workload distribution, and bottleneck frequency analytics.
- **🧪 Workload Lab** — Built-in synthetic stress generator (CPU burn, memory leak, disk I/O saturation, multi-metric anomaly spike) to test live detection and remediation responses.
- **⚡ Low-Latency Pipeline** — Decoupled background collector daemon writing to SQLite in WAL mode with live pipeline latency diagnostics in the sidebar.

---

## 🏗️ Project Structure

```text
os-health-analytics/
├── app.py                        # Main Streamlit & Plotly dashboard
├── config.py                     # Thresholds, timing & ML configuration (env-overridable)
├── conftest.py                   # Pytest fixtures & path setup
├── pytest.ini                    # Pytest configuration
├── requirements.txt              # Python dependencies
├── .streamlit/
│   └── config.toml               # Streamlit dark theme & server settings
├── analytics/
│   ├── anomaly_detector.py       # Isolation Forest + Z-score + IQR anomaly detection
│   ├── bottleneck_detector.py    # CPU/RAM/Swap/Disk/Thread bottleneck rules
│   ├── health_scorer.py          # Weighted 0–100 composite OS health scoring
│   ├── memory_leak_detector.py   # OLS regression-based process memory leak detector
│   ├── root_cause_explainer.py   # Culprit identification & remediation recommendations
│   └── workload_classifier.py    # Idle / CPU / Memory / Disk / Network / Mixed classifier
├── database/
│   └── db_manager.py             # Thread-safe SQLite (WAL) storage & retention manager
├── monitor/
│   ├── background_service.py     # Decoupled telemetry & analytics daemon
│   ├── process_collector.py      # Per-process resource snapshot collector
│   ├── process_manager.py        # Safe process controls & OS guardrails
│   ├── system_collector.py       # Host CPU, memory, swap, disk, network & thread metrics
│   └── workload_manager.py       # Subprocess lifecycle manager for Workload Lab
├── tools/
│   └── workload_simulator.py     # CLI synthetic load generator
└── tests/
    ├── test_analytics.py
    ├── test_performance_and_latency.py
    ├── test_process_manager.py
    ├── test_root_cause_explainer.py
    └── test_workload_manager.py
```

---

## 🚀 Getting Started (Local)

### 1. Clone the repository
```bash
git clone https://github.com/<your-username>/os-health-analytics.git
cd os-health-analytics
```

### 2. Install dependencies
```bash
python -m pip install -r requirements.txt
```

### 3. Run the Streamlit dashboard
```bash
streamlit run app.py
```
The dashboard opens at `http://localhost:8501`. The background telemetry service (`MonitorService`) starts automatically and creates `os_monitor.db` locally.

---

## 🧪 Additional Commands

### Run Automated Tests
```bash
python -m pytest tests/
```

### Run Headless Telemetry Daemon (No UI)
```bash
python -m monitor.background_service
```

### Run Synthetic Workload Simulator (CLI)
```bash
python tools/workload_simulator.py --mode cpu --duration 15
python tools/workload_simulator.py --mode memory_leak --duration 20
python tools/workload_simulator.py --mode disk --duration 15
python tools/workload_simulator.py --mode anomaly --duration 10
```

---

## ☁️ Deploying on Streamlit Community Cloud

1. Push this repository to GitHub.
2. Go to [share.streamlit.io](https://share.streamlit.io/) and sign in with GitHub.
3. Click **New app**, select:
   - **Repository:** `<your-username>/os-health-analytics`
   - **Branch:** `main`
   - **Main file path:** `app.py`
4. Click **Deploy**.

> **Note on cloud hosting:** Streamlit Community Cloud runs on Linux containers. All Windows-specific calls (such as `Toolhelp32` thread counting and `EmptyWorkingSet` memory trimming) automatically fall back gracefully on Linux. On a hosted deployment, the dashboard monitors the live container environment in real time.

---

## ⚙️ Configuration

All key thresholds and intervals in `config.py` can be customized via environment variables:

| Variable | Default | Description |
| :--- | :--- | :--- |
| `OSCP_DATABASE_PATH` | `os_monitor.db` | Path to the SQLite telemetry database |
| `OSCP_COLLECTION_INTERVAL` | `1.0` | Telemetry polling interval (seconds) |
| `OSCP_DASHBOARD_REFRESH_INTERVAL` | `1.0` | Default UI auto-refresh interval (seconds) |
| `OSCP_TOP_PROCESSES_COUNT` | `35` | Number of top processes recorded per cycle |
| `OSCP_RETENTION_HOURS` | `48` | Historical data retention window (hours) |
| `OSCP_ISOLATION_ESTIMATORS` | `35` | Trees in the Isolation Forest anomaly detector |
