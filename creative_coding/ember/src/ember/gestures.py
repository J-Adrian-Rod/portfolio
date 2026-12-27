"""Core domain models for gestures, hand observations, and predictions."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Tuple

import numpy as np


class GestureType(str, Enum):
    """Canonical gesture vocabulary for Project EMBER.

    Milestone 1 implements the core 4 single-hand static gestures (CLOSED_FIST,
    PEACE_SIGN, OPEN_PALM, POINTING) end-to-end while defining the remaining 4
    planned gestures in the shared schema so classifiers, temporal stabilizers,
    and VFX effects plug in without breaking interfaces.
    """

    UNKNOWN = "unknown"

    # Core 4 — Milestone 1 (active)
    CLOSED_FIST = "closed_fist"
    PEACE_SIGN = "peace_sign"
    OPEN_PALM = "open_palm"
    POINTING = "pointing"

    # Planned Extension 4 — Phase 4 roadmap slots
    PINCHING = "pinching"
    THUMBS_UP = "thumbs_up"
    TWO_HAND_PORTAL = "two_hand_portal"
    PUNCH_MOTION = "punch_motion"


CORE_GESTURES: Tuple[GestureType, ...] = (
    GestureType.CLOSED_FIST,
    GestureType.PEACE_SIGN,
    GestureType.OPEN_PALM,
    GestureType.POINTING,
)

EXTENSION_GESTURES: Tuple[GestureType, ...] = (
    GestureType.PINCHING,
    GestureType.THUMBS_UP,
    GestureType.TWO_HAND_PORTAL,
    GestureType.PUNCH_MOTION,
)

ALL_LIBRARY_GESTURES: Tuple[GestureType, ...] = CORE_GESTURES + EXTENSION_GESTURES


@dataclass(frozen=True)
class GestureMetadata:
    """Display and VFX metadata for a registered gesture."""

    gesture: GestureType
    display_name: str
    effect_name: str
    description: str
    anchor_landmark: int
    accent_bgr: Tuple[int, int, int]
    is_core: bool = True
    requires_two_hands: bool = False
    is_dynamic: bool = False


@dataclass
class HandObservation:
    """Per-frame geometric observation of a single detected hand.

    Attributes:
        hand_id: Stable per-frame/tracked identifier (e.g. ``"Right"`` or ``"Left"``).
        handedness: MediaPipe handedness label (``"Left"`` or ``"Right"``).
        landmarks_norm: Array of shape ``(21, 3)`` in normalized image space
            (``x, y`` in ``[0, 1]``, ``z`` relative depth).
        landmarks_px: Array of shape ``(21, 2)`` in pixel coordinates ``(x, y)``.
        palm_center_px: Pixel coordinates ``(x, y)`` of the palm center.
        palm_scale_px: Characteristic hand size in pixels (wrist to middle MCP).
        orientation_rad: Hand roll angle in radians from wrist to middle MCP.
        velocity_px_per_sec: Estimated 2D velocity ``(vx, vy)`` of the palm in px/s.
        detection_score: Hand detector confidence in ``[0, 1]``.
        timestamp: Frame timestamp in seconds.
    """

    hand_id: str
    handedness: str
    landmarks_norm: np.ndarray
    landmarks_px: np.ndarray
    palm_center_px: Tuple[float, float]
    palm_scale_px: float
    orientation_rad: float
    velocity_px_per_sec: Tuple[float, float] = (0.0, 0.0)
    detection_score: float = 1.0
    timestamp: float = 0.0

    def landmark_px(self, index: int) -> Tuple[float, float]:
        """Return pixel coordinates ``(x, y)`` for a single MediaPipe landmark."""
        pt = self.landmarks_px[index]
        return float(pt[0]), float(pt[1])

    @property
    def speed_px_per_sec(self) -> float:
        """Euclidean speed of the palm center in pixels per second."""
        vx, vy = self.velocity_px_per_sec
        return float(np.hypot(vx, vy))


@dataclass
class GesturePrediction:
    """Output of a gesture classifier or temporal stabilizer."""

    gesture: GestureType
    confidence: float
    probabilities: Dict[GestureType, float] = field(default_factory=dict)
    source: str = "rule_based"
    is_stable: bool = True
