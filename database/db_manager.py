"""
SQLite Database Manager for storing system metrics, process logs, anomalies, and health snapshots.
"""
import sqlite3
import json
import time
import threading
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Any, Optional
import config

class DatabaseManager:
    """Manages SQLite database connections, schema migrations, and high-throughput queries."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = str(db_path or config.DATABASE_PATH)
        self._local = threading.local()
        self.init_db()

    def get_connection(self) -> sqlite3.Connection:
        """
        Returns a high-performance, thread-local connection with row factory
        and WAL mode enabled once per thread.
        """
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.db_path, timeout=30.0, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = NORMAL;")
            conn.execute("PRAGMA busy_timeout = 30000;")
            conn.execute("PRAGMA wal_autocheckpoint = 1000;")
            self._local.conn = conn
        return conn

    def close(self):
        """Closes the thread-local database connection if active."""
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
            self._local.conn = None

    def init_db(self):
        """Initializes database schema and indexes."""
        conn = self.get_connection()
        cursor = conn.cursor()
        
        # 1. System Metrics Table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS system_metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL NOT NULL,
                datetime_str TEXT NOT NULL,
                cpu_percent REAL NOT NULL,
                cpu_cores_json TEXT,
                cpu_freq_mhz REAL,
                memory_percent REAL NOT NULL,
                memory_used_mb REAL NOT NULL,
                memory_available_mb REAL NOT NULL,
                swap_percent REAL NOT NULL,
                swap_used_mb REAL NOT NULL,
                disk_read_mbs REAL NOT NULL,
                disk_write_mbs REAL NOT NULL,
                disk_usage_percent REAL NOT NULL,
                net_sent_mbs REAL NOT NULL,
                net_recv_mbs REAL NOT NULL,
                process_count INTEGER NOT NULL,
                thread_count INTEGER NOT NULL
            );
        """)

        # 2. Process Metrics Table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS process_metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL NOT NULL,
                pid INTEGER NOT NULL,
                name TEXT NOT NULL,
                cpu_percent REAL NOT NULL,
                memory_rss_mb REAL NOT NULL,
                memory_vms_mb REAL NOT NULL,
                memory_percent REAL NOT NULL,
                num_threads INTEGER NOT NULL,
                status TEXT NOT NULL,
                read_mbs REAL DEFAULT 0.0,
                write_mbs REAL DEFAULT 0.0
            );
        """)

        # 3. Anomaly Events Table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS anomaly_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL NOT NULL,
                detector_type TEXT NOT NULL,
                metric_name TEXT NOT NULL,
                anomaly_score REAL NOT NULL,
                detected_value REAL NOT NULL,
                baseline_value REAL,
                severity TEXT NOT NULL,
                description TEXT NOT NULL
            );
        """)

        # 4. System Analysis & Health Snapshots
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS analysis_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL NOT NULL,
                health_score REAL NOT NULL,
                cpu_subscore REAL NOT NULL,
                memory_subscore REAL NOT NULL,
                disk_subscore REAL NOT NULL,
                process_subscore REAL NOT NULL,
                workload_type TEXT NOT NULL,
                primary_bottleneck TEXT NOT NULL,
                secondary_bottlenecks TEXT,
                active_issues_json TEXT,
                summary_text TEXT
            );
        """)

        # Optimized Indexes
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_sys_metrics_time ON system_metrics(timestamp);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_proc_metrics_time ON process_metrics(timestamp);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_proc_metrics_pid_time ON process_metrics(pid, timestamp);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_anomaly_time ON anomaly_events(timestamp);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_analysis_time ON analysis_snapshots(timestamp);")
        
        conn.commit()

        if getattr(config, "PRUNE_ON_STARTUP", True):
            try:
                self.prune_old_records()
            except Exception:
                pass

    def insert_system_metrics(self, m: Dict[str, Any]) -> int:
        """Inserts a single system metric sample."""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO system_metrics (
                timestamp, datetime_str, cpu_percent, cpu_cores_json, cpu_freq_mhz,
                memory_percent, memory_used_mb, memory_available_mb, swap_percent,
                swap_used_mb, disk_read_mbs, disk_write_mbs, disk_usage_percent,
                net_sent_mbs, net_recv_mbs, process_count, thread_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            m["timestamp"],
            m.get("datetime_str", datetime.fromtimestamp(m["timestamp"]).strftime("%Y-%m-%d %H:%M:%S")),
            m["cpu_percent"],
            json.dumps(m.get("cpu_cores", [])),
            m.get("cpu_freq_mhz", 0.0),
            m["memory_percent"],
            m["memory_used_mb"],
            m["memory_available_mb"],
            m["swap_percent"],
            m.get("swap_used_mb", 0.0),
            m.get("disk_read_mbs", 0.0),
            m.get("disk_write_mbs", 0.0),
            m.get("disk_usage_percent", 0.0),
            m.get("net_sent_mbs", 0.0),
            m.get("net_recv_mbs", 0.0),
            m.get("process_count", 0),
            m.get("thread_count", 0)
        ))
        conn.commit()
        return cursor.lastrowid

    def insert_process_metrics_batch(self, proc_list: List[Dict[str, Any]]):
        """Batch inserts process telemetry for performance."""
        if not proc_list:
            return
        conn = self.get_connection()
        cursor = conn.cursor()
        rows = [
            (
                p["timestamp"],
                p["pid"],
                p["name"],
                p["cpu_percent"],
                p["memory_rss_mb"],
                p["memory_vms_mb"],
                p["memory_percent"],
                p["num_threads"],
                p.get("status", "running"),
                p.get("read_mbs", 0.0),
                p.get("write_mbs", 0.0)
            )
            for p in proc_list
        ]
        cursor.executemany("""
            INSERT INTO process_metrics (
                timestamp, pid, name, cpu_percent, memory_rss_mb,
                memory_vms_mb, memory_percent, num_threads, status,
                read_mbs, write_mbs
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, rows)
        conn.commit()

    def insert_anomaly_event(self, event: Dict[str, Any]) -> int:
        """Records a detected anomaly."""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO anomaly_events (
                timestamp, detector_type, metric_name, anomaly_score,
                detected_value, baseline_value, severity, description
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            event["timestamp"],
            event["detector_type"],
            event["metric_name"],
            event["anomaly_score"],
            event["detected_value"],
            event.get("baseline_value"),
            event["severity"],
            event["description"]
        ))
        conn.commit()
        return cursor.lastrowid

    def insert_analysis_snapshot(self, s: Dict[str, Any]) -> int:
        """Stores a comprehensive system health & workload snapshot."""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO analysis_snapshots (
                timestamp, health_score, cpu_subscore, memory_subscore,
                disk_subscore, process_subscore, workload_type,
                primary_bottleneck, secondary_bottlenecks,
                active_issues_json, summary_text
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            s["timestamp"],
            s["health_score"],
            s["cpu_subscore"],
            s["memory_subscore"],
            s["disk_subscore"],
            s["process_subscore"],
            s["workload_type"],
            s["primary_bottleneck"],
            json.dumps(s.get("secondary_bottlenecks", [])),
            json.dumps(s.get("active_issues", [])),
            s.get("summary_text", "")
        ))
        conn.commit()
        return cursor.lastrowid

    def get_recent_system_metrics(self, limit: int = 120, since_timestamp: Optional[float] = None) -> List[Dict[str, Any]]:
        """Retrieves recent system metrics ordered chronologically."""
        conn = self.get_connection()
        cursor = conn.cursor()
        if since_timestamp is not None:
            cursor.execute("""
                SELECT * FROM system_metrics
                WHERE timestamp >= ?
                ORDER BY timestamp ASC
                LIMIT ?
            """, (since_timestamp, limit))
        else:
            cursor.execute("""
                SELECT * FROM (
                    SELECT * FROM system_metrics
                    ORDER BY timestamp DESC
                    LIMIT ?
                ) ORDER BY timestamp ASC
            """, (limit,))
        
        rows = cursor.fetchall()
        return [dict(r) for r in rows]

    def get_latest_system_metric(self) -> Optional[Dict[str, Any]]:
        """Retrieves the single latest system metric record."""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM system_metrics
            ORDER BY timestamp DESC
            LIMIT 1
        """)
        row = cursor.fetchone()
        return dict(row) if row else None

    def get_latest_processes(self, limit: int = 30) -> List[Dict[str, Any]]:
        """Retrieves top processes from the most recent collection timestamp."""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT MAX(timestamp) as latest_t FROM process_metrics")
        row = cursor.fetchone()
        if not row or not row["latest_t"]:
            return []
        latest_t = row["latest_t"]
        
        cursor.execute("""
            SELECT * FROM process_metrics
            WHERE timestamp = ?
            ORDER BY cpu_percent DESC, memory_rss_mb DESC
            LIMIT ?
        """, (latest_t, limit))
        return [dict(r) for r in cursor.fetchall()]

    def get_process_history(self, pid: int, limit: int = 100) -> List[Dict[str, Any]]:
        """Retrieves metric history for a specific PID."""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM (
                SELECT * FROM process_metrics
                WHERE pid = ?
                ORDER BY timestamp DESC
                LIMIT ?
            ) ORDER BY timestamp ASC
        """, (pid, limit))
        return [dict(r) for r in cursor.fetchall()]

    def get_tracked_pids_in_window(self, window_seconds: float = 300.0) -> List[int]:
        """Returns unique PIDs recorded within the specified past time window."""
        cutoff = time.time() - window_seconds
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT pid, COUNT(*) as sample_count
            FROM process_metrics
            WHERE timestamp >= ?
            GROUP BY pid
            HAVING sample_count >= 5
        """, (cutoff,))
        return [row["pid"] for row in cursor.fetchall()]

    def get_recent_anomalies(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Retrieves recent anomaly events."""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM anomaly_events
            ORDER BY timestamp DESC
            LIMIT ?
        """, (limit,))
        return [dict(r) for r in cursor.fetchall()]

    def get_recent_snapshots(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Retrieves recent health and analysis snapshots."""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM analysis_snapshots
            ORDER BY timestamp DESC
            LIMIT ?
        """, (limit,))
        return [dict(r) for r in cursor.fetchall()]

    def prune_old_records(self, retention_hours: Optional[int] = None):
        """Cleans up data older than the retention window to maintain database efficiency."""
        hours = retention_hours or config.METRICS_HISTORY_RETENTION_HOURS
        cutoff = time.time() - (hours * 3600)
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM system_metrics WHERE timestamp < ?", (cutoff,))
        cursor.execute("DELETE FROM process_metrics WHERE timestamp < ?", (cutoff,))
        cursor.execute("DELETE FROM anomaly_events WHERE timestamp < ?", (cutoff,))
        cursor.execute("DELETE FROM analysis_snapshots WHERE timestamp < ?", (cutoff,))
        conn.commit()
        try:
            conn.execute("PRAGMA wal_checkpoint(PASSIVE);")
        except Exception:
            pass
