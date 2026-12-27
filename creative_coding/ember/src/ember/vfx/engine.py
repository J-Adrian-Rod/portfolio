"""Real-time VFX engine managing multi-hand effects, transitions, and HUD overlay."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from ember.config import GESTURE_CATALOG
from ember.gestures import GesturePrediction, GestureType, HandObservation
from ember.vfx.base import BaseEffect
from ember.vfx.particles import composite_additive_bloom
from ember.vfx.registry import EffectRegistry, create_default_registry


class VFXEngine:
    """Orchestrates active and dissipating visual effects across tracked hands.

    Key design detail: Effects are keyed by ``(hand_id, gesture)``. When a guest
    transitions from Closed Fist (Fire) to Open Palm (Energy Shield), the fire
    instance smoothly cools and dissipates while the shield expands simultaneously.
    """

    def __init__(
        self,
        registry: Optional[EffectRegistry] = None,
        bloom_gain: float = 0.72,
    ) -> None:
        self.registry = registry or create_default_registry()
        self.bloom_gain = float(bloom_gain)
        self._active_effects: Dict[Tuple[str, GestureType], BaseEffect] = {}

    @property
    def active_effect_count(self) -> int:
        return len(self._active_effects)

    def update_and_render(
        self,
        frame_bgr: np.ndarray,
        observations: List[HandObservation],
        predictions: Dict[str, GesturePrediction],
        dt: float,
    ) -> np.ndarray:
        """Advance all hand effects by ``dt`` and composite them onto ``frame_bgr``."""
        obs_by_id = {obs.hand_id: obs for obs in observations}
        active_keys = set()

        # Spawn or activate effects for current stabilized hand gestures
        for hand_id, pred in predictions.items():
            if pred.gesture == GestureType.UNKNOWN or not self.registry.has(pred.gesture):
                continue
            key = (hand_id, pred.gesture)
            active_keys.add(key)
            if key not in self._active_effects:
                effect = self.registry.create(pred.gesture)
                if effect is not None:
                    self._active_effects[key] = effect

        # Update all existing effects (both active and dissipating)
        to_remove: List[Tuple[str, GestureType]] = []
        for key, effect in self._active_effects.items():
            hand_id, _ = key
            obs = obs_by_id.get(hand_id)
            is_active = key in active_keys and obs is not None
            conf = predictions[hand_id].confidence if (is_active and hand_id in predictions) else 0.0
            effect.update(dt=dt, observation=obs, is_active=is_active, confidence=conf)
            if not effect.is_alive:
                to_remove.append(key)

        for key in to_remove:
            del self._active_effects[key]

        # Render all alive effects into a shared additive bloom canvas
        if self._active_effects:
            glow_canvas = np.zeros_like(frame_bgr)
            for effect in self._active_effects.values():
                effect.render(glow_canvas=glow_canvas, direct_frame=frame_bgr)
            composite_additive_bloom(
                frame_bgr=frame_bgr,
                glow_layer_bgr=glow_canvas,
                core_gain=0.95,
                bloom_gain=self.bloom_gain,
            )

        return frame_bgr

    @staticmethod
    def draw_hud(
        frame_bgr: np.ndarray,
        observations: List[HandObservation],
        predictions: Dict[str, GesturePrediction],
        fps: float,
        classifier_name: str,
    ) -> np.ndarray:
        """Draw a translucent Imagineering-style telemetry overlay."""
        h, w = frame_bgr.shape[:2]
        panel_w = min(370, w - 24)
        panel_h = 84 + 34 * max(1, len(observations))

        overlay = frame_bgr.copy()
        cv2.rectangle(overlay, (14, 14), (14 + panel_w, 14 + panel_h), (14, 17, 24), -1)
        cv2.rectangle(overlay, (14, 14), (14 + panel_w, 14 + panel_h), (60, 72, 95), 1)
        cv2.addWeighted(overlay, 0.72, frame_bgr, 0.28, 0.0, dst=frame_bgr)

        cv2.putText(
            frame_bgr,
            "PROJECT EMBER",
            (28, 42),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.66,
            (95, 195, 255),
            2,
            cv2.LINE_AA,
        )
        cv2.putText(
            frame_bgr,
            f"{fps:4.1f} FPS  |  {classifier_name}",
            (28, 66),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.46,
            (185, 198, 218),
            1,
            cv2.LINE_AA,
        )

        y = 98
        if not observations:
            cv2.putText(
                frame_bgr,
                "Show a hand: Fist | Peace | Palm | Point",
                (28, y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.46,
                (155, 165, 185),
                1,
                cv2.LINE_AA,
            )
        else:
            for obs in observations:
                pred = predictions.get(obs.hand_id)
                if pred is not None and pred.gesture in GESTURE_CATALOG:
                    meta = GESTURE_CATALOG[pred.gesture]
                    label = f"{obs.handedness}: {meta.display_name} -> {meta.effect_name}"
                    accent = meta.accent_bgr
                    conf = pred.confidence
                else:
                    label = f"{obs.handedness}: Tracking..."
                    accent = (170, 180, 195)
                    conf = pred.confidence if pred is not None else 0.0

                cv2.putText(
                    frame_bgr,
                    f"{label} ({conf * 100:2.0f}%)",
                    (28, y),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.46,
                    accent,
                    1,
                    cv2.LINE_AA,
                )
                y += 32

        # Bottom subtle hotkey hint bar
        cv2.putText(
            frame_bgr,
            "[L] Landmarks  [H] HUD  [Q] Quit",
            (18, h - 16),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.44,
            (165, 175, 192),
            1,
            cv2.LINE_AA,
        )
        return frame_bgr

    def reset(self) -> None:
        self._active_effects.clear()
