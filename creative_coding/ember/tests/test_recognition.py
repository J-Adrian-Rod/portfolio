"""Tests for rule-based, ML, temporal stabilization, and dataset CSV I/O."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from ember.gestures import CORE_GESTURES, GesturePrediction, GestureType
from ember.recognition.dataset import (
    generate_synthetic_dataset,
    load_dataset_csv,
    save_dataset_csv,
    synthesize_hand_landmarks,
)
from ember.recognition.ml_classifier import MLGestureClassifier, benchmark_classifiers
from ember.recognition.rule_based import RuleBasedGestureClassifier
from ember.recognition.temporal import TemporalGestureStabilizer
from ember.tracking.hand_tracker import observation_from_landmarks


def test_rule_based_classifies_core_four_gestures() -> None:
    clf = RuleBasedGestureClassifier()
    for idx, gesture in enumerate(CORE_GESTURES):
        for handedness in ("Right", "Left"):
            lms = synthesize_hand_landmarks(
                gesture,
                rng=np.random.default_rng(100 + idx),
                handedness=handedness,
                noise_std=0.002,
            )
            pred = clf.predict_from_landmarks(lms, handedness=handedness)
            assert pred.gesture == gesture
            assert pred.confidence >= 0.65


def test_ml_classifier_train_save_load_roundtrip(tmp_path: Path) -> None:
    lms_list, handedness_list, labels = generate_synthetic_dataset(samples_per_class=40, seed=13)
    bench = benchmark_classifiers(
        landmarks_list=lms_list,
        handedness_list=handedness_list,
        labels=labels,
        random_state=13,
        model_types=("random_forest", "svm"),
    )

    assert set(bench.metrics_df["model"]) == {"rule_based", "random_forest", "svm"}
    assert float(bench.metrics_df["accuracy"].max()) >= 0.95

    model_file = tmp_path / "ember_model.joblib"
    bench.best_classifier.save(model_file)
    reloaded = MLGestureClassifier.load(model_file)

    sample = synthesize_hand_landmarks(GestureType.CLOSED_FIST, rng=np.random.default_rng(99))
    pred = reloaded.predict_from_landmarks(sample, handedness="Right")
    assert pred.gesture == GestureType.CLOSED_FIST
    assert pred.confidence >= 0.60


def test_dataset_csv_roundtrip(tmp_path: Path) -> None:
    lms_list, handedness_list, labels = generate_synthetic_dataset(samples_per_class=6, seed=5)
    csv_path = tmp_path / "gestures.csv"
    save_dataset_csv(csv_path, lms_list, handedness_list, labels)
    loaded_lms, loaded_hand, loaded_labels = load_dataset_csv(csv_path)

    assert len(loaded_lms) == len(lms_list)
    assert loaded_hand == handedness_list
    assert loaded_labels == labels
    np.testing.assert_allclose(loaded_lms[0], lms_list[0], atol=1e-5)


def test_temporal_stabilizer_debounces_spurious_single_frame_spike() -> None:
    stabilizer = TemporalGestureStabilizer(ema_alpha=0.6, enter_frames=3, exit_frames=3, min_confidence=0.55)

    def make_pred(g: GestureType, conf: float = 0.92) -> GesturePrediction:
        probs = {c: 0.02 for c in CORE_GESTURES}
        if g in probs:
            probs[g] = conf
        return GesturePrediction(gesture=g, confidence=conf, probabilities=probs)

    # Single spike frame must NOT activate Closed Fist
    p1 = stabilizer.update("Right", make_pred(GestureType.CLOSED_FIST), timestamp=0.03)
    assert p1.gesture == GestureType.UNKNOWN

    # Sustained frames activate Closed Fist cleanly
    stabilizer.update("Right", make_pred(GestureType.CLOSED_FIST), timestamp=0.06)
    p3 = stabilizer.update("Right", make_pred(GestureType.CLOSED_FIST), timestamp=0.09)
    assert p3.gesture == GestureType.CLOSED_FIST

    # Single-frame glitch back to UNKNOWN must NOT drop the active gesture
    p4 = stabilizer.update("Right", GesturePrediction(GestureType.UNKNOWN, 0.1, {}), timestamp=0.12)
    assert p4.gesture == GestureType.CLOSED_FIST


def test_two_hand_portal_extension_hook() -> None:
    stabilizer = TemporalGestureStabilizer(enable_extension_hooks=True)
    left_lms = synthesize_hand_landmarks(GestureType.OPEN_PALM, handedness="Left", center_norm=(0.25, 0.55))
    right_lms = synthesize_hand_landmarks(GestureType.OPEN_PALM, handedness="Right", center_norm=(0.75, 0.55))

    obs_l = observation_from_landmarks(left_lms, 640, 480, handedness="Left", hand_id="Left")
    obs_r = observation_from_landmarks(right_lms, 640, 480, handedness="Right", hand_id="Right")
    preds = {
        "Left": GesturePrediction(GestureType.OPEN_PALM, 0.95),
        "Right": GesturePrediction(GestureType.OPEN_PALM, 0.95),
    }

    event = stabilizer.detect_two_hand_interaction([obs_l, obs_r], preds)
    assert event is not None
    gesture, midpoint, separation = event
    assert gesture == GestureType.TWO_HAND_PORTAL
    assert 200.0 < midpoint[0] < 440.0
    assert separation > 150.0
