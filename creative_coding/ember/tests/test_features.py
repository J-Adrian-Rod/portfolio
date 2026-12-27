"""Tests for geometric landmark normalization and 90-feature extraction."""

from __future__ import annotations

import numpy as np

from ember.features.extractor import HandFeatureExtractor
from ember.gestures import GestureType
from ember.recognition.dataset import synthesize_hand_landmarks


def test_feature_vector_shape_and_names() -> None:
    extractor = HandFeatureExtractor()
    lms = synthesize_hand_landmarks(GestureType.OPEN_PALM, rng=np.random.default_rng(1), noise_std=0.0)
    vec = extractor.extract(lms, handedness="Right")
    named = extractor.extract_named(lms, handedness="Right")

    assert vec.shape == (90,)
    assert vec.dtype == np.float32
    assert len(extractor.feature_names) == 90
    assert len(named) == 90
    assert np.all(np.isfinite(vec))


def test_translation_and_scale_invariance() -> None:
    extractor = HandFeatureExtractor()
    base = synthesize_hand_landmarks(
        GestureType.PEACE_SIGN,
        rng=np.random.default_rng(7),
        center_norm=(0.45, 0.55),
        palm_scale=0.14,
        noise_std=0.0,
    )
    shifted_scaled = base.copy() * 1.85 + np.array([0.22, -0.17, 0.09], dtype=np.float32)

    f_base = extractor.extract(base, handedness="Right")
    f_mod = extractor.extract(shifted_scaled, handedness="Right")

    np.testing.assert_allclose(f_base, f_mod, atol=1e-4)


def test_left_right_handedness_mirroring() -> None:
    extractor = HandFeatureExtractor(mirror_left=True)
    right = synthesize_hand_landmarks(
        GestureType.POINTING,
        rng=np.random.default_rng(11),
        handedness="Right",
        center_norm=(0.5, 0.5),
        noise_std=0.0,
    )
    left = synthesize_hand_landmarks(
        GestureType.POINTING,
        rng=np.random.default_rng(11),
        handedness="Left",
        center_norm=(0.5, 0.5),
        noise_std=0.0,
    )

    f_right = extractor.extract(right, handedness="Right")
    f_left = extractor.extract(left, handedness="Left")
    np.testing.assert_allclose(f_right, f_left, atol=1e-4)


def test_finger_extension_scores_reflect_anatomy() -> None:
    extractor = HandFeatureExtractor()

    fist = synthesize_hand_landmarks(GestureType.CLOSED_FIST, rng=np.random.default_rng(3), noise_std=0.0)
    palm = synthesize_hand_landmarks(GestureType.OPEN_PALM, rng=np.random.default_rng(3), noise_std=0.0)
    point = synthesize_hand_landmarks(GestureType.POINTING, rng=np.random.default_rng(3), noise_std=0.0)

    ext_fist = extractor.compute_finger_extensions(fist)
    ext_palm = extractor.compute_finger_extensions(palm)
    ext_point = extractor.compute_finger_extensions(point)

    assert all(ext_fist[f] < 0.35 for f in ("index", "middle", "ring", "pinky"))
    assert all(ext_palm[f] > 0.75 for f in ("thumb", "index", "middle", "ring", "pinky"))
    assert ext_point["index"] > 0.80
    assert ext_point["middle"] < 0.35 and ext_point["ring"] < 0.35
