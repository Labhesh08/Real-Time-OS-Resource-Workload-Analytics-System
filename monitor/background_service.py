"""
Background monitoring daemon that coordinates system & process telemetry collection,
database storage, and asynchronous real-time analytics evaluation across dedicated worker threads.
"""
import time
import queue
import threading
import logging
import psutil
from typing import Optional, Dict, Any, List, Tuple
from database.db_manager import DatabaseManager
from monitor.system_collector import SystemCollector
from monitor.process_collector import ProcessCollector
import config

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("MonitorService")


class MonitorService:
    """
    Decoupled background service gathering OS telemetry and executing analytics.
    
    Architecture:
    - Worker Thread 1 (Telemetry Collector): Fast 1s loop gathering psutil metrics and writing to SQLite WAL.
    - Worker Thread 2 (Analytics Engine): Asynchronous worker processing ML, Anomaly Detection,
      Bottleneck Analysis, and Health Scoring without blocking the telemetry loop.
    """

    def __init__(self, sample_interval: Optional[float] = None, db_manager: Optional[DatabaseManager] = None):
        self.interval = sample_interval or config.COLLECTION_INTERVAL
        self.db = db_manager or DatabaseManager()
        self.sys_collector = SystemCollector()
        self.proc_collector = ProcessCollector(top_n=config.TOP_PROCESSES_COUNT)
        
        self._stop_event = threading.Event()
        self._telemetry_thread: Optional[threading.Thread] = None
        self._analytics_thread: Optional[threading.Thread] = None
        
        # Thread-safe handoff queue between Telemetry Worker and Analytics Worker
        self._analytics_queue: queue.Queue = queue.Queue(maxsize=10)
        
        self._cached_proc_metrics: List[Dict[str, Any]] = []
        self._last_proc_collect_time = 0.0
        self._iteration_count = 0
        self._cached_leaks: List[Any] = []
        self._last_leak_alert_time: Dict[int, float] = {}
        self._lock = threading.Lock()

        # Telemetry Latency & Diagnostic Metrics
        self._last_collection_time = time.time()
        self._collection_duration_ms = 0.0
        self._db_write_duration_ms = 0.0
        self._analytics_duration_ms = 0.0
        self._telemetry_interval_s = self.interval
        self._last_analytics_time = time.time()
        self._latest_snapshot_cache: Optional[Dict[str, Any]] = None

    def get_latency_diagnostics(self) -> Dict[str, Any]:
        """Returns instantaneous latency and performance metrics across pipeline stages."""
        with self._lock:
            telemetry_age = max(0.0, time.time() - self._last_collection_time)
            return {
                "collection_timestamp": self._last_collection_time,
                "database_timestamp": self._last_collection_time,
                "analytics_timestamp": self._last_analytics_time,
                "dashboard_data_timestamp": time.time(),
                "collection_duration_ms": round(self._collection_duration_ms, 2),
                "database_write_duration_ms": round(self._db_write_duration_ms, 2),
                "analytics_duration_ms": round(self._analytics_duration_ms, 2),
                "telemetry_interval_s": round(self._telemetry_interval_s, 2),
                "telemetry_age_s": round(telemetry_age, 2),
                "configured_interval_s": self.interval
            }

    def get_cached_leaks(self) -> List[Any]:
        """Returns the latest memory leak candidates detected by background analytics, excluding exited processes."""
        with self._lock:
            # Filter out any candidates whose processes have exited
            active_leaks = []
            for leak in self._cached_leaks:
                try:
                    if psutil.pid_exists(leak.pid):
                        p = psutil.Process(leak.pid)
                        if p.is_running() and p.status() != psutil.STATUS_ZOMBIE:
                            active_leaks.append(leak)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            self._cached_leaks = active_leaks
            return list(self._cached_leaks)

    def remove_cached_leak(self, pid: int):
        """Removes a terminated or remediated PID from the cached leak list."""
        with self._lock:
            self._cached_leaks = [l for l in self._cached_leaks if l.pid != pid]

    def collect_and_store_telemetry(self, force_procs: bool = False) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        """
        Gathers system and process telemetry and persists to SQLite.
        Returns (sys_metrics, proc_metrics).
        """
        # 1. Collect Telemetry
        t_collect_start = time.perf_counter()
        sys_metrics = self.sys_collector.collect()
        
        now = time.time()
        # Collect process telemetry every 2 seconds, or every 1 second during an active workload simulation
        from monitor.workload_manager import WorkloadManager
        sim_active = WorkloadManager.is_running()
        proc_interval = 1.0 if sim_active else 2.0

        if force_procs or sim_active or not self._cached_proc_metrics or (now - self._last_proc_collect_time >= proc_interval):
            proc_metrics = self.proc_collector.collect_top_processes()
            self._cached_proc_metrics = proc_metrics
            self._last_proc_collect_time = now
            did_collect_procs = True
        else:
            proc_metrics = self._cached_proc_metrics
            did_collect_procs = False

        t_collect_end = time.perf_counter()
        col_duration = (t_collect_end - t_collect_start) * 1000.0

        # 2. Write to SQLite WAL
        t_db_start = time.perf_counter()
        self.db.insert_system_metrics(sys_metrics)
        if did_collect_procs and proc_metrics:
            self.db.insert_process_metrics_batch(proc_metrics)
        t_db_end = time.perf_counter()
        db_duration = (t_db_end - t_db_start) * 1000.0

        # Update diagnostic latency metrics
        with self._lock:
            if self._last_collection_time > 0:
                self._telemetry_interval_s = now - self._last_collection_time
            self._last_collection_time = now
            self._collection_duration_ms = col_duration
            self._db_write_duration_ms = db_duration

        return sys_metrics, proc_metrics

    def process_analytics(self, sys_metrics: Dict[str, Any], proc_metrics: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """
        Executes ML anomaly detection, bottleneck identification, memory regression,
        and health scoring asynchronously.
        """
        t_ana_start = time.perf_counter()
        try:
            from analytics.anomaly_detector import AnomalyDetector
            from analytics.bottleneck_detector import BottleneckDetector
            from analytics.workload_classifier import WorkloadClassifier
            from analytics.memory_leak_detector import MemoryLeakDetector
            from analytics.health_scorer import HealthScorer
            from monitor.workload_manager import WorkloadManager

            recent_sys = self.db.get_recent_system_metrics(limit=config.ANOMALY_WINDOW_SIZE)
            
            # Anomaly detection (ML Isolation Forest + Statistical Z-Score / IQR)
            detector = AnomalyDetector()
            anomalies = detector.detect_anomalies(recent_sys)
            for anomaly in anomalies:
                self.db.insert_anomaly_event(anomaly)

            # Periodic Memory Leak Detection: scan every 4 cycles during memory_leak simulation, else default cadence
            leak_scan_interval = 4 if WorkloadManager.get_active_mode() == "memory_leak" else getattr(config, "LEAK_SCAN_INTERVAL_CYCLES", 20)
            if self._iteration_count > 0 and self._iteration_count % leak_scan_interval == 0:
                try:
                    leak_engine = MemoryLeakDetector()
                    self._cached_leaks = leak_engine.detect_leaks_from_db(self.db, window_seconds=300.0)
                    for leak in self._cached_leaks:
                        last_alert = self._last_leak_alert_time.get(leak.pid, 0.0)
                        if sys_metrics["timestamp"] - last_alert >= 20.0:
                            self._last_leak_alert_time[leak.pid] = sys_metrics["timestamp"]
                            self.db.insert_anomaly_event({
                                "timestamp": sys_metrics["timestamp"],
                                "detector_type": "memory_leak",
                                "metric_name": f"{leak.name} (PID {leak.pid})",
                                "anomaly_score": leak.r2_score,
                                "detected_value": leak.growth_rate_mb_per_min,
                                "baseline_value": leak.initial_rss_mb,
                                "severity": "CRITICAL" if leak.confidence == "HIGH_CONFIDENCE" else "HIGH",
                                "description": leak.description
                            })
                except Exception as leak_err:
                    logger.debug(f"Memory leak scan note: {leak_err}")

            # Bottleneck detection
            bottleneck_engine = BottleneckDetector()
            bottleneck_result = bottleneck_engine.analyze(sys_metrics, proc_metrics)

            # Workload classification
            classifier = WorkloadClassifier()
            workload_type, confidence = classifier.classify(sys_metrics)

            # Health scoring
            scorer = HealthScorer()
            health_snapshot = scorer.compute_health(
                sys_metrics=sys_metrics,
                bottleneck_result=bottleneck_result,
                anomalies=anomalies,
                workload_type=workload_type,
                has_leaks=len(self._cached_leaks) > 0
            )
            self.db.insert_analysis_snapshot(health_snapshot)

            with self._lock:
                self._latest_snapshot_cache = health_snapshot
                self._last_analytics_time = time.time()
                self._analytics_duration_ms = (time.perf_counter() - t_ana_start) * 1000.0

            return health_snapshot

        except Exception as e:
            logger.debug(f"Analytics evaluation note: {e}")
            with self._lock:
                self._analytics_duration_ms = (time.perf_counter() - t_ana_start) * 1000.0
            return None

    def collect_and_store_cycle(self):
        """Executes a single synchronous monitoring and analytics cycle."""
        try:
            sys_metrics, proc_metrics = self.collect_and_store_telemetry(force_procs=True)
            self.process_analytics(sys_metrics, proc_metrics)
            
            self._iteration_count += 1
            if self._iteration_count % getattr(config, "DB_PRUNE_INTERVAL_CYCLES", 100) == 0:
                self.db.prune_old_records()
        except Exception as err:
            logger.error(f"Error in monitor collection cycle: {err}", exc_info=True)

    def _telemetry_loop(self):
        """Fast telemetry collection worker thread maintaining precise 1s cadence."""
        logger.info(f"Telemetry Collector thread started (Cadence: {self.interval}s).")
        while not self._stop_event.is_set():
            t_start = time.perf_counter()
            try:
                sys_metrics, proc_metrics = self.collect_and_store_telemetry()
                
                # Non-blocking enqueue for analytics worker
                try:
                    self._analytics_queue.put_nowait((sys_metrics, proc_metrics, self._iteration_count))
                except queue.Full:
                    # If analytics is busy, discard oldest frame to prevent queue lag
                    try:
                        self._analytics_queue.get_nowait()
                    except queue.Empty:
                        pass
                    self._analytics_queue.put_nowait((sys_metrics, proc_metrics, self._iteration_count))

                self._iteration_count += 1
                if self._iteration_count % getattr(config, "DB_PRUNE_INTERVAL_CYCLES", 500) == 0:
                    self.db.prune_old_records()

            except Exception as err:
                logger.error(f"Error in telemetry loop: {err}", exc_info=True)

            # Account for elapsed execution time to ensure exact sampling interval
            elapsed = time.perf_counter() - t_start
            sleep_time = max(0.0, self.interval - elapsed)
            self._stop_event.wait(timeout=sleep_time)

        logger.info("Telemetry Collector thread stopped.")

    def _analytics_loop(self):
        """Decoupled analytics worker thread running ML and diagnostic routines."""
        logger.info("Analytics Engine worker thread started.")
        while not self._stop_event.is_set():
            try:
                item = self._analytics_queue.get(timeout=0.5)
                sys_metrics, proc_metrics, iteration = item
                self.process_analytics(sys_metrics, proc_metrics)
                self._analytics_queue.task_done()
            except queue.Empty:
                continue
            except Exception as err:
                logger.error(f"Error in analytics worker loop: {err}", exc_info=True)
        logger.info("Analytics Engine worker thread stopped.")

    def start(self):
        """Starts both Telemetry Collector and Analytics Engine background threads."""
        if (self._telemetry_thread and self._telemetry_thread.is_alive()) or \
           (self._analytics_thread and self._analytics_thread.is_alive()):
            logger.warning("MonitorService is already running.")
            return

        self._stop_event.clear()
        
        # 1. Start Telemetry Thread
        self._telemetry_thread = threading.Thread(
            target=self._telemetry_loop,
            name="OSCP-TelemetryCollector",
            daemon=True
        )
        self._telemetry_thread.start()

        # 2. Start Analytics Thread
        self._analytics_thread = threading.Thread(
            target=self._analytics_loop,
            name="OSCP-AnalyticsEngine",
            daemon=True
        )
        self._analytics_thread.start()

    def stop(self, timeout: float = 5.0):
        """Signals background threads to stop and waits for completion."""
        self._stop_event.set()
        if self._telemetry_thread and self._telemetry_thread.is_alive():
            self._telemetry_thread.join(timeout=timeout)
        if self._analytics_thread and self._analytics_thread.is_alive():
            self._analytics_thread.join(timeout=timeout)
        if self._telemetry_thread and not self._telemetry_thread.is_alive():
            self._telemetry_thread = None
        if self._analytics_thread and not self._analytics_thread.is_alive():
            self._analytics_thread = None

    @property
    def is_running(self) -> bool:
        """Returns True if the background collector is actively executing."""
        return (self._telemetry_thread is not None and self._telemetry_thread.is_alive())


# Add typing alias for backward compatibility
from typing import Tuple

if __name__ == "__main__":
    import signal
    import sys

    service = MonitorService()
    logger.info("Starting standalone OS Monitor Daemon. Press Ctrl+C to terminate.")
    service.start()

    def handle_sigint(sig, frame):
        logger.info("Shutdown signal received.")
        service.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, handle_sigint)
    while True:
        time.sleep(1.0)
