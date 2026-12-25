"""
Anomaly Detection Engine combining Unsupervised Machine Learning (Isolation Forest / Multivariate Distance)
and Statistical Methods (Rolling Z-Score and Interquartile Range).
"""
import time
import logging
from typing import List, Dict, Any, Optional
import numpy as np
import pandas as pd
import config

logger = logging.getLogger("AnomalyDetector")

# Gracefully import IsolationForest, with a robust pure-NumPy multivariate fallback
# if Windows Application Control blocks compiled C-extensions.
try:
    from sklearn.ensemble import IsolationForest
    SKLEARN_AVAILABLE = True
except Exception as e:
    logger.warning(f"sklearn.ensemble.IsolationForest unavailable ({e}). Using pure-NumPy Multivariate Outlier Engine.")
    SKLEARN_AVAILABLE = False


class NumPyMultivariateIsolationDetector:
    """
    Pure NumPy implementation of unsupervised multivariate outlier detection.
    Computes robust normalized multi-feature deviation distance when sklearn C-extensions are restricted.
    """
    def __init__(self, contamination: float = 0.05):
        self.contamination = contamination
        self.mean_vec = None
        self.std_vec = None
        self.threshold = None

    def fit(self, X: np.ndarray):
        self.mean_vec = np.mean(X, axis=0)
        self.std_vec = np.std(X, axis=0)
        # Avoid division by zero
        self.std_vec[self.std_vec < 1e-4] = 1.0

        # Normalized standardized distances across features
        z_matrix = np.abs((X - self.mean_vec) / self.std_vec)
        # Multi-feature distance (norm)
        distances = np.sqrt(np.sum(z_matrix ** 2, axis=1))
        # Compute threshold based on contamination quantile
        quantile_cut = 1.0 - self.contamination
        self.threshold = float(np.quantile(distances, quantile_cut))
        return self

    def decision_function(self, X: np.ndarray) -> np.ndarray:
        z_matrix = np.abs((X - self.mean_vec) / self.std_vec)
        distances = np.sqrt(np.sum(z_matrix ** 2, axis=1))
        # Return negative scores for anomalies (smaller = more anomalous, matching Isolation Forest)
        return self.threshold - distances

    def predict(self, X: np.ndarray) -> np.ndarray:
        scores = self.decision_function(X)
        preds = np.ones(len(X), dtype=int)
        preds[scores < 0] = -1
        return preds


class AnomalyDetector:
    """Detects multi-metric system anomalies and univariate spikes."""

    # Class-level debounce cache to avoid flooding the database every 2 seconds
    _last_alert_times: Dict[str, float] = {}

    def __init__(
        self,
        contamination: float = config.ISOLATION_FOREST_CONTAMINATION,
        z_threshold: float = config.ZSCORE_ANOMALY_THRESHOLD,
        iqr_multiplier: float = config.IQR_MULTIPLIER,
        debounce_seconds: float = getattr(config, "ANOMALY_DEBOUNCE_SECONDS", 30.0)
    ):
        self.contamination = contamination
        self.z_threshold = z_threshold
        self.iqr_multiplier = iqr_multiplier
        self.debounce_seconds = debounce_seconds

        if SKLEARN_AVAILABLE:
            self.model = IsolationForest(
                n_estimators=config.ISOLATION_FOREST_ESTIMATORS,
                contamination=self.contamination,
                random_state=42
            )
            self.model_type = "IsolationForest (Scikit-Learn)"
        else:
            self.model = NumPyMultivariateIsolationDetector(contamination=self.contamination)
            self.model_type = "MultivariateOutlierDetector (NumPy)"

    def detect_anomalies(self, recent_metrics: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Runs statistical and ML anomaly detection over a sliding window of system metrics.
        Returns a list of anomaly event records for newly flagged samples.
        """
        if not recent_metrics or len(recent_metrics) < 10:
            return []

        df = pd.DataFrame(recent_metrics)
        detected_anomalies: List[Dict[str, Any]] = []

        # 1. Statistical Anomaly Detection (Z-Score & IQR on latest sample)
        stat_anomalies = self._detect_statistical_anomalies(df)
        detected_anomalies.extend(stat_anomalies)

        # 2. Multivariate Machine Learning Anomaly Detection
        ml_anomalies = self._detect_ml_multivariate(df)
        detected_anomalies.extend(ml_anomalies)

        return detected_anomalies

    def _should_debounce(self, metric_key: str, current_time: float) -> bool:
        """Returns True if the anomaly alert for this metric should be debounced."""
        last_time = self._last_alert_times.get(metric_key, 0.0)
        if current_time - last_time < self.debounce_seconds:
            return True
        self._last_alert_times[metric_key] = current_time
        return False

    def _detect_statistical_anomalies(self, df: pd.DataFrame) -> List[Dict[str, Any]]:
        """Checks if the latest sample deviates significantly from rolling statistical baselines."""
        anomalies = []
        latest = df.iloc[-1]
        timestamp = float(latest["timestamp"])

        metrics_to_check = [
            ("cpu_percent", "CPU Usage", "%", 85.0),
            ("memory_percent", "RAM Usage", "%", 90.0),
            ("disk_read_mbs", "Disk Read Throughput", "MB/s", 35.0),
            ("disk_write_mbs", "Disk Write Throughput", "MB/s", 35.0),
            ("net_recv_mbs", "Network Inbound", "MB/s", 20.0),
            ("thread_count", "System Threads", "threads", 2500.0)
        ]

        for col, label, unit, soft_min_threshold in metrics_to_check:
            if col not in df.columns:
                continue

            series = df[col].dropna()
            if len(series) < 10:
                continue

            current_val = float(latest[col])
            mean = float(series.mean())
            std = float(series.std())

            # Check Z-Score
            z_score = 0.0
            if std > 0.01:
                z_score = (current_val - mean) / std

            # Check IQR
            q25 = float(series.quantile(0.25))
            q75 = float(series.quantile(0.75))
            iqr = q75 - q25
            iqr_upper = q75 + (self.iqr_multiplier * iqr)

            # Flag if current exceeds soft minimum threshold AND statistical limits
            if current_val > soft_min_threshold and (z_score >= self.z_threshold or current_val > iqr_upper):
                if self._should_debounce(col, timestamp):
                    continue

                severity = "HIGH" if current_val >= soft_min_threshold * 1.15 or z_score > 3.5 else "MEDIUM"
                anomalies.append({
                    "timestamp": timestamp,
                    "detector_type": "statistical_zscore",
                    "metric_name": col,
                    "anomaly_score": round(float(z_score), 2),
                    "detected_value": round(current_val, 2),
                    "baseline_value": round(mean, 2),
                    "severity": severity,
                    "description": f"{label} spiked to {current_val:.1f} {unit} (baseline: {mean:.1f} {unit}, +{z_score:.1f}σ deviation)"
                })

        return anomalies

    def _detect_ml_multivariate(self, df: pd.DataFrame) -> List[Dict[str, Any]]:
        """Trains multivariate model on multi-dimensional system features to detect correlated anomalies."""
        features = [
            "cpu_percent", "memory_percent", "swap_percent",
            "disk_read_mbs", "disk_write_mbs", "net_sent_mbs", "net_recv_mbs",
            "process_count", "thread_count"
        ]

        # Ensure all columns exist
        available_features = [f for f in features if f in df.columns]
        if len(available_features) < 4 or len(df) < 15:
            return []

        X = df[available_features].fillna(0.0).to_numpy()

        try:
            self.model.fit(X)
            # Scores: negative means more anomalous
            scores = self.model.decision_function(X)
            predictions = self.model.predict(X)  # -1 for anomaly, 1 for normal

            # Inspect latest data point
            latest_idx = len(df) - 1
            latest_score = float(scores[latest_idx])
            latest_pred = int(predictions[latest_idx])

            # Only flag genuine outliers, avoiding marginal borderline noise
            if latest_pred == -1 and latest_score < -0.04:
                latest = df.iloc[latest_idx]
                timestamp = float(latest["timestamp"])

                if self._should_debounce("multivariate_ml", timestamp):
                    return []

                # Determine severity based on distance below boundary
                severity = "CRITICAL" if latest_score < -0.15 else ("HIGH" if latest_score < -0.08 else "MEDIUM")

                # Identify primary contributing feature
                last_vals = df[available_features].iloc[-1]
                means = df[available_features].mean()
                diffs = (last_vals - means).abs()
                top_deviant_feature = str(diffs.idxmax())

                detector_label = "isolation_forest" if SKLEARN_AVAILABLE else "multivariate_ml"
                clean_feat_name = top_deviant_feature.replace('_', ' ').title()

                return [{
                    "timestamp": timestamp,
                    "detector_type": detector_label,
                    "metric_name": top_deviant_feature,
                    "anomaly_score": round(latest_score, 4),
                    "detected_value": round(float(last_vals[top_deviant_feature]), 2),
                    "baseline_value": round(float(means[top_deviant_feature]), 2),
                    "severity": severity,
                    "description": (
                        f"Unsupervised multi-metric outlier detected ({detector_label}). "
                        f"Primary driver: '{clean_feat_name}' ({last_vals[top_deviant_feature]:.1f} vs avg {means[top_deviant_feature]:.1f})."
                    )
                }]
        except Exception as err:
            logger.debug(f"Multivariate anomaly error: {err}")

        return []
