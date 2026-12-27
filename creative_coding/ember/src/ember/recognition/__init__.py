"""Gesture classification, temporal stabilization, and dataset utilities."""

from ember.recognition.base import GestureClassifier
from ember.recognition.dataset import (
    collect_webcam_dataset,
    generate_synthetic_dataset,
    load_dataset_csv,
    save_dataset_csv,
    synthesize_hand_landmarks,
)
from ember.recognition.ml_classifier import (
    BenchmarkOutput,
    MLGestureClassifier,
    benchmark_classifiers,
    build_sklearn_pipeline,
)
from ember.recognition.rule_based import RuleBasedGestureClassifier
from ember.recognition.temporal import TemporalGestureStabilizer

__all__ = [
    "BenchmarkOutput",
    "GestureClassifier",
    "MLGestureClassifier",
    "RuleBasedGestureClassifier",
    "TemporalGestureStabilizer",
    "benchmark_classifiers",
    "build_sklearn_pipeline",
    "collect_webcam_dataset",
    "generate_synthetic_dataset",
    "load_dataset_csv",
    "save_dataset_csv",
    "synthesize_hand_landmarks",
]
