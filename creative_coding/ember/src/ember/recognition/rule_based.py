"""Explainable rule-based geometric gesture classifier (baseline)."""

from __future__ import annotations

from typing import Dict, Optional

import numpy as np

from ember.features.extractor import HandFeatureExtractor
from ember.gestures import GesturePrediction, GestureType
from ember.recognition.base import GestureClassifier
from ember.tracking.landmarks import INDEX_TIP, MIDDLE_TIP, THUMB_TIP


class RuleBasedGestureClassifier(GestureClassifier):
    """Deterministic geometric baseline using finger extension and tip spreads.

    Scores each supported gesture continuously in ``[0, 1]`` from anatomically
    interpretable finger extension ratios and joint angles, then selects the
    highest-scoring gesture above ``min_confidence``.
    """

    name = "rule_based"

    def __init__(
        self,
        extractor: Optional[HandFeatureExtractor] = None,
        min_confidence: float = 0.52,
        enable_extensions: bool = False,
    ) -> None:
        self.extractor = extractor or HandFeatureExtractor()
        self.min_confidence = float(min_confidence)
        self.enable_extensions = bool(enable_extensions)

    def predict_from_landmarks(
        self,
        landmarks_norm: np.ndarray,
        handedness: str = "Right",
    ) -> GesturePrediction:
        norm = self.extractor.normalize_landmarks(landmarks_norm, handedness=handedness)
        ext = self.extractor.compute_finger_extensions(norm, handedness="Right")

        thumb = ext["thumb"]
        index = ext["index"]
        middle = ext["middle"]
        ring = ext["ring"]
        pinky = ext["pinky"]

        # Geometric spread helpers (palm-scale normalized)
        index_middle_spread = float(np.linalg.norm(norm[INDEX_TIP] - norm[MIDDLE_TIP]))
        thumb_index_dist = float(np.linalg.norm(norm[THUMB_TIP] - norm[INDEX_TIP]))

        # Core 4 continuous match scores in [0, 1]
        fist_score = (
            0.24 * (1.0 - index)
            + 0.24 * (1.0 - middle)
            + 0.22 * (1.0 - ring)
            + 0.20 * (1.0 - pinky)
            + 0.10 * (1.0 - thumb)
        )

        # Peace sign: index + middle extended, ring + pinky curled, V-spread bonus
        v_spread_score = float(np.clip((index_middle_spread - 0.14) / 0.35, 0.0, 1.0))
        peace_score = (
            0.27 * index
            + 0.27 * middle
            + 0.18 * (1.0 - ring)
            + 0.18 * (1.0 - pinky)
            + 0.10 * v_spread_score
        )

        # Open palm: all five digits extended
        palm_score = (
            0.16 * thumb
            + 0.22 * index
            + 0.22 * middle
            + 0.20 * ring
            + 0.20 * pinky
        )

        # Pointing: index extended, middle/ring/pinky curled
        pointing_score = (
            0.34 * index
            + 0.24 * (1.0 - middle)
            + 0.21 * (1.0 - ring)
            + 0.21 * (1.0 - pinky)
        )

        raw_scores: Dict[GestureType, float] = {
            GestureType.CLOSED_FIST: float(np.clip(fist_score, 0.0, 1.0)),
            GestureType.PEACE_SIGN: float(np.clip(peace_score, 0.0, 1.0)),
            GestureType.OPEN_PALM: float(np.clip(palm_score, 0.0, 1.0)),
            GestureType.POINTING: float(np.clip(pointing_score, 0.0, 1.0)),
        }

        if self.enable_extensions:
            # Pinching: thumb and index tips touching, remaining fingers relatively relaxed/open
            pinch_contact = float(np.clip(1.0 - (thumb_index_dist - 0.12) / 0.35, 0.0, 1.0))
            pinch_score = 0.55 * pinch_contact + 0.15 * middle + 0.15 * ring + 0.15 * pinky

            # Thumbs up: thumb extended and pointing upward (negative y in image space), others curled
            thumb_upward = float(np.clip((-norm[THUMB_TIP, 1] - 0.45) / 0.55, 0.0, 1.0))
            thumbs_up_score = (
                0.28 * thumb
                + 0.20 * thumb_upward
                + 0.14 * (1.0 - index)
                + 0.14 * (1.0 - middle)
                + 0.12 * (1.0 - ring)
                + 0.12 * (1.0 - pinky)
            )
            raw_scores[GestureType.PINCHING] = float(np.clip(pinch_score, 0.0, 1.0))
            raw_scores[GestureType.THUMBS_UP] = float(np.clip(thumbs_up_score, 0.0, 1.0))

        # Sharpened softmax for calibrated probability estimates while preserving raw confidence
        keys = list(raw_scores.keys())
        vals = np.array([raw_scores[k] for k in keys], dtype=np.float64)
        logits = (vals - np.max(vals)) * 8.0
        exp_vals = np.exp(logits)
        probs_arr = exp_vals / np.sum(exp_vals)
        probabilities = {k: float(p) for k, p in zip(keys, probs_arr)}

        best_gesture = max(raw_scores, key=lambda g: raw_scores[g])
        best_raw = raw_scores[best_gesture]
        best_prob = probabilities[best_gesture]
        confidence = float(0.55 * best_raw + 0.45 * best_prob)

        if best_raw < self.min_confidence or confidence < self.min_confidence:
            return GesturePrediction(
                gesture=GestureType.UNKNOWN,
                confidence=confidence,
                probabilities=probabilities,
                source=self.name,
            )

        return GesturePrediction(
            gesture=best_gesture,
            confidence=confidence,
            probabilities=probabilities,
            source=self.name,
        )
