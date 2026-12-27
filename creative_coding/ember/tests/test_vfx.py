"""Tests for procedural VFX rendering, dissipation lifecycle, and registry extensibility."""

from __future__ import annotations

import numpy as np

from ember.gestures import CORE_GESTURES, GesturePrediction, GestureType
from ember.recognition.dataset import synthesize_hand_landmarks
from ember.tracking.hand_tracker import observation_from_landmarks
from ember.vfx.base import BaseEffect
from ember.vfx.engine import VFXEngine
from ember.vfx.registry import create_default_registry


class _DummyOrbEffect(BaseEffect):
    gesture = GestureType.PINCHING

    def _step_effect(self, dt: float, is_active: bool) -> None:
        del dt, is_active

    def render(self, glow_canvas: np.ndarray, direct_frame: np.ndarray) -> None:
        del glow_canvas, direct_frame


def test_core_four_effects_render_visible_glow() -> None:
    for idx, gesture in enumerate(CORE_GESTURES):
        engine = VFXEngine(registry=create_default_registry(seed=idx + 10))
        lms = synthesize_hand_landmarks(gesture, rng=np.random.default_rng(idx + 20), noise_std=0.0)
        obs = observation_from_landmarks(lms, 320, 240, handedness="Right", hand_id="Right")
        preds = {"Right": GesturePrediction(gesture=gesture, confidence=0.95)}

        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        # Step several frames so particles & trails populate
        for _ in range(8):
            frame = np.zeros((240, 320, 3), dtype=np.uint8)
            engine.update_and_render(frame, [obs], preds, dt=1.0 / 30.0)

        assert int(frame.sum()) > 10_000, f"Expected visible VFX pixels for {gesture.value}"
        assert engine.active_effect_count == 1


def test_effect_dissipates_smoothly_when_gesture_stops() -> None:
    engine = VFXEngine(registry=create_default_registry(fade_in_rate=10.0, fade_out_rate=4.0, seed=5))
    lms = synthesize_hand_landmarks(GestureType.CLOSED_FIST, rng=np.random.default_rng(5), noise_std=0.0)
    obs = observation_from_landmarks(lms, 320, 240, handedness="Right", hand_id="Right")

    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    for _ in range(10):
        engine.update_and_render(
            frame,
            [obs],
            {"Right": GesturePrediction(GestureType.CLOSED_FIST, 0.95)},
            dt=1.0 / 30.0,
        )
    assert engine.active_effect_count == 1

    # Gesture stops -> effect lingers briefly then cleanly removes itself
    for _ in range(60):
        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        engine.update_and_render(
            frame,
            [obs],
            {"Right": GesturePrediction(GestureType.UNKNOWN, 0.1)},
            dt=1.0 / 20.0,
        )
    assert engine.active_effect_count == 0


def test_effect_registry_extensible_for_phase4_gestures() -> None:
    registry = create_default_registry()
    assert not registry.has(GestureType.PINCHING)
    registry.register(GestureType.PINCHING, _DummyOrbEffect)
    assert registry.has(GestureType.PINCHING)
    effect = registry.create(GestureType.PINCHING)
    assert isinstance(effect, _DummyOrbEffect)
