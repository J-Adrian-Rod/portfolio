"""Base interface for Project EMBER gesture classifiers."""

from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np

from ember.gestures import GesturePrediction, HandObservation


class GestureClassifier(ABC):
    """Abstract base class shared by rule-based and ML gesture classifiers."""

    name: str = "base"

    @abstractmethod
    def predict_from_landmarks(
        self,
        landmarks_norm: np.ndarray,
        handedness: str = "Right",
    ) -> GesturePrediction:
        """Predict a gesture directly from normalized ``(21, 3)`` hand landmarks."""

    def predict(self, observation: HandObservation) -> GesturePrediction:
        """Predict a gesture from a tracked ``HandObservation``."""
        return self.predict_from_landmarks(
            landmarks_norm=observation.landmarks_norm,
            handedness=observation.handedness,
        )
