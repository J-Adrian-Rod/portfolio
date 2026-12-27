"""Base interface for hand-anchored real-time visual effects."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional, Tuple

import numpy as np

from ember.gestures import GestureType, HandObservation


class BaseEffect(ABC):
    """Abstract base class for procedural gesture-driven visual effects.

    Every effect smoothly ramps ``intensity`` up while its gesture is active
    and gracefully dissipates when the gesture ends or the hand leaves frame.
    """

    gesture: GestureType = GestureType.UNKNOWN

    def __init__(
        self,
        fade_in_rate: float = 5.5,
        fade_out_rate: float = 2.6,
        seed: Optional[int] = None,
    ) -> None:
        self.fade_in_rate = float(fade_in_rate)
        self.fade_out_rate = float(fade_out_rate)
        self.intensity: float = 0.0
        self.elapsed: float = 0.0
        self.anchor_px: Tuple[float, float] = (0.0, 0.0)
        self.scale_px: float = 90.0
        self.orientation_rad: float = -np.pi / 2.0
        self.velocity_px_per_sec: Tuple[float, float] = (0.0, 0.0)
        self.rng = np.random.default_rng(seed)

    def _select_anchor(self, observation: HandObservation) -> Tuple[float, float]:
        """Return anchor pixel coordinate for this effect (defaults to palm center)."""
        return observation.palm_center_px

    def update(
        self,
        dt: float,
        observation: Optional[HandObservation],
        is_active: bool,
        confidence: float = 1.0,
    ) -> None:
        """Advance effect intensity and physics by ``dt`` seconds."""
        dt = float(np.clip(dt, 1e-4, 0.1))
        self.elapsed += dt

        if observation is not None:
            self.anchor_px = self._select_anchor(observation)
            self.scale_px = max(25.0, float(observation.palm_scale_px))
            self.orientation_rad = float(observation.orientation_rad)
            self.velocity_px_per_sec = observation.velocity_px_per_sec

        target = float(np.clip(confidence, 0.4, 1.0)) if (is_active and observation is not None) else 0.0
        rate = self.fade_in_rate if target > self.intensity else self.fade_out_rate
        step = min(1.0, rate * dt)
        self.intensity = float(self.intensity + (target - self.intensity) * step)
        if not is_active and self.intensity < 0.015:
            self.intensity = 0.0

        self._step_effect(dt=dt, is_active=is_active and observation is not None)

    @abstractmethod
    def _step_effect(self, dt: float, is_active: bool) -> None:
        """Update internal particles, trails, or wave phases."""

    @abstractmethod
    def render(self, glow_canvas: np.ndarray, direct_frame: np.ndarray) -> None:
        """Draw effect onto ``glow_canvas`` (additive bloom) and/or ``direct_frame``."""

    @property
    def is_alive(self) -> bool:
        """Return True while the effect still has visible intensity or particles."""
        return self.intensity > 0.015
