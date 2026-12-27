"""Machine-learning gesture classification and benchmark evaluation pipeline."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support
from sklearn.model_selection import train_test_split
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

from ember.features.extractor import HandFeatureExtractor
from ember.gestures import GesturePrediction, GestureType
from ember.recognition.base import GestureClassifier
from ember.recognition.rule_based import RuleBasedGestureClassifier


def build_sklearn_pipeline(model_type: str, random_state: int = 42) -> Pipeline:
    """Create a scikit-learn preprocessing + classifier pipeline."""
    kind = model_type.lower().strip()
    if kind == "random_forest":
        clf: Any = RandomForestClassifier(
            n_estimators=180,
            max_depth=18,
            min_samples_leaf=2,
            random_state=random_state,
            n_jobs=1,
        )
    elif kind == "svm":
        clf = CalibratedClassifierCV(
            SVC(
                C=6.0,
                kernel="rbf",
                gamma="scale",
                random_state=random_state,
            ),
            cv=3,
            ensemble=False,
        )
    elif kind == "mlp":
        clf = MLPClassifier(
            hidden_layer_sizes=(128, 64),
            activation="relu",
            alpha=1e-3,
            learning_rate_init=1e-3,
            max_iter=350,
            early_stopping=True,
            validation_fraction=0.12,
            random_state=random_state,
        )
    else:
        raise ValueError(
            f"Unsupported model_type '{model_type}'. Expected one of: random_forest, svm, mlp."
        )

    return Pipeline(
        [
            ("scaler", StandardScaler()),
            ("classifier", clf),
        ]
    )


class MLGestureClassifier(GestureClassifier):
    """Scikit-learn gesture classifier backed by engineered landmark features."""

    def __init__(
        self,
        model_type: str = "svm",
        extractor: Optional[HandFeatureExtractor] = None,
        min_confidence: float = 0.55,
        random_state: int = 42,
    ) -> None:
        self.model_type = model_type
        self.name = f"ml_{model_type}"
        self.extractor = extractor or HandFeatureExtractor()
        self.min_confidence = float(min_confidence)
        self.random_state = int(random_state)
        self.pipeline: Pipeline = build_sklearn_pipeline(model_type, random_state=random_state)
        self.classes_: List[GestureType] = []
        self._is_fitted: bool = False

    def fit(self, features: np.ndarray, labels: Sequence[str]) -> "MLGestureClassifier":
        """Train the scikit-learn pipeline on feature matrix ``X`` and gesture labels ``y``."""
        X = np.asarray(features, dtype=np.float32)
        y = np.asarray([str(lbl) for lbl in labels])
        self.pipeline.fit(X, y)
        raw_classes = list(self.pipeline.classes_)
        self.classes_ = [GestureType(c) for c in raw_classes]
        self._is_fitted = True
        return self

    def predict_from_features(self, feature_vector: np.ndarray) -> GesturePrediction:
        """Run inference on a precomputed 1D feature vector."""
        if not self._is_fitted:
            raise RuntimeError("MLGestureClassifier must be fitted or loaded before prediction.")

        X = np.asarray(feature_vector, dtype=np.float32).reshape(1, -1)
        probs = self.pipeline.predict_proba(X)[0]
        probabilities = {cls: float(prob) for cls, prob in zip(self.classes_, probs)}
        best_idx = int(np.argmax(probs))
        best_gesture = self.classes_[best_idx]
        best_conf = float(probs[best_idx])

        if best_conf < self.min_confidence:
            return GesturePrediction(
                gesture=GestureType.UNKNOWN,
                confidence=best_conf,
                probabilities=probabilities,
                source=self.name,
            )

        return GesturePrediction(
            gesture=best_gesture,
            confidence=best_conf,
            probabilities=probabilities,
            source=self.name,
        )

    def predict_from_landmarks(
        self,
        landmarks_norm: np.ndarray,
        handedness: str = "Right",
    ) -> GesturePrediction:
        feats = self.extractor.extract(landmarks_norm, handedness=handedness)
        return self.predict_from_features(feats)

    def save(self, path: Path | str) -> Path:
        """Persist trained model, metadata, and feature schema to disk."""
        if not self._is_fitted:
            raise RuntimeError("Cannot save an unfitted MLGestureClassifier.")
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "model_type": self.model_type,
            "min_confidence": self.min_confidence,
            "random_state": self.random_state,
            "mirror_left": self.extractor.mirror_left,
            "feature_names": self.extractor.feature_names,
            "classes": [c.value for c in self.classes_],
            "pipeline": self.pipeline,
        }
        joblib.dump(payload, target)
        return target

    @classmethod
    def load(cls, path: Path | str) -> "MLGestureClassifier":
        """Load a previously persisted ``MLGestureClassifier`` artifact."""
        payload = joblib.load(Path(path))
        extractor = HandFeatureExtractor(mirror_left=bool(payload.get("mirror_left", True)))
        instance = cls(
            model_type=str(payload["model_type"]),
            extractor=extractor,
            min_confidence=float(payload.get("min_confidence", 0.55)),
            random_state=int(payload.get("random_state", 42)),
        )
        instance.pipeline = payload["pipeline"]
        instance.classes_ = [GestureType(c) for c in payload["classes"]]
        instance._is_fitted = True
        return instance


@dataclass
class BenchmarkOutput:
    """Structured results from comparing rule-based and ML classifiers."""

    metrics_df: pd.DataFrame
    best_model_name: str
    best_classifier: MLGestureClassifier
    confusion_df: pd.DataFrame
    class_labels: List[str]


def _measure_single_sample_latency_ms(
    predict_fn: Any,
    samples: List[Tuple[np.ndarray, str]],
    max_samples: int = 120,
) -> Tuple[float, float]:
    """Measure per-sample inference latency (mean & P95 in milliseconds)."""
    subset = samples[:max_samples]
    # Warm-up pass
    if subset:
        predict_fn(subset[0][0], subset[0][1])

    latencies_ms: List[float] = []
    for lms, handedness in subset:
        t0 = time.perf_counter()
        predict_fn(lms, handedness)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    arr = np.asarray(latencies_ms, dtype=np.float64)
    return float(np.mean(arr)), float(np.percentile(arr, 95))


def benchmark_classifiers(
    landmarks_list: Sequence[np.ndarray],
    handedness_list: Sequence[str],
    labels: Sequence[str],
    test_size: float = 0.25,
    random_state: int = 42,
    model_types: Sequence[str] = ("random_forest", "svm", "mlp"),
) -> BenchmarkOutput:
    """Train and benchmark rule-based vs ML models on accuracy, F1, and latency."""
    extractor = HandFeatureExtractor()
    X = np.vstack(
        [extractor.extract(lms, handedness=h) for lms, h in zip(landmarks_list, handedness_list)]
    )
    y = np.asarray([str(lbl) for lbl in labels])
    indices = np.arange(len(y))

    train_idx, test_idx = train_test_split(
        indices,
        test_size=test_size,
        stratify=y,
        random_state=random_state,
    )

    X_train, y_train = X[train_idx], y[train_idx]
    X_test, y_test = X[test_idx], y[test_idx]
    test_raw_samples = [(landmarks_list[i], handedness_list[i]) for i in test_idx]
    class_labels = sorted(set(y.tolist()))

    rows: List[Dict[str, Any]] = []
    best_score = -1.0
    best_model_name = ""
    best_classifier: Optional[MLGestureClassifier] = None
    best_preds: Optional[np.ndarray] = None

    # 1. Rule-based baseline evaluation
    rule_clf = RuleBasedGestureClassifier(extractor=extractor, min_confidence=0.45)
    rule_preds = np.array(
        [rule_clf.predict_from_landmarks(lms, h).gesture.value for lms, h in test_raw_samples]
    )
    mean_ms, p95_ms = _measure_single_sample_latency_ms(
        rule_clf.predict_from_landmarks, test_raw_samples
    )
    acc = float(accuracy_score(y_test, rule_preds))
    prec, rec, f1, _ = precision_recall_fscore_support(
        y_test, rule_preds, labels=class_labels, average="macro", zero_division=0
    )
    rows.append(
        {
            "model": "rule_based",
            "accuracy": acc,
            "precision_macro": float(prec),
            "recall_macro": float(rec),
            "f1_macro": float(f1),
            "train_time_s": 0.0,
            "latency_mean_ms": mean_ms,
            "latency_p95_ms": p95_ms,
        }
    )

    # 2. Supervised ML classifiers
    for model_type in model_types:
        clf = MLGestureClassifier(
            model_type=model_type,
            extractor=extractor,
            min_confidence=0.50,
            random_state=random_state,
        )
        t_start = time.perf_counter()
        clf.fit(X_train, y_train)
        train_time_s = time.perf_counter() - t_start

        preds = clf.pipeline.predict(X_test)
        mean_ms, p95_ms = _measure_single_sample_latency_ms(
            clf.predict_from_landmarks, test_raw_samples
        )
        acc = float(accuracy_score(y_test, preds))
        prec, rec, f1, _ = precision_recall_fscore_support(
            y_test, preds, labels=class_labels, average="macro", zero_division=0
        )

        rows.append(
            {
                "model": model_type,
                "accuracy": acc,
                "precision_macro": float(prec),
                "recall_macro": float(rec),
                "f1_macro": float(f1),
                "train_time_s": float(train_time_s),
                "latency_mean_ms": mean_ms,
                "latency_p95_ms": p95_ms,
            }
        )

        # Prefer highest F1, breaking ties by lower mean latency
        composite = float(f1) - 1e-4 * mean_ms
        if composite > best_score:
            best_score = composite
            best_model_name = model_type
            best_classifier = clf
            best_preds = preds

    assert best_classifier is not None and best_preds is not None
    cm = confusion_matrix(y_test, best_preds, labels=class_labels)
    confusion_df = pd.DataFrame(cm, index=class_labels, columns=class_labels)
    metrics_df = pd.DataFrame(rows).sort_values(by="f1_macro", ascending=False).reset_index(drop=True)

    return BenchmarkOutput(
        metrics_df=metrics_df,
        best_model_name=best_model_name,
        best_classifier=best_classifier,
        confusion_df=confusion_df,
        class_labels=class_labels,
    )
