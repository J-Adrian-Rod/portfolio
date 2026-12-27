"""End-to-end real-time pipeline for Project EMBER."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

from ember.config import GESTURE_CATALOG, EmberConfig
from ember.gestures import GesturePrediction, GestureType, HandObservation
from ember.recognition.base import GestureClassifier
from ember.recognition.rule_based import RuleBasedGestureClassifier
from ember.recognition.temporal import TemporalGestureStabilizer
from ember.tracking.hand_tracker import HandTracker
from ember.tracking.landmarks import draw_hand_skeleton
from ember.vfx.engine import VFXEngine
from ember.vfx.registry import create_default_registry


@dataclass
class FrameResult:
    """Outputs produced by a single pass of ``EmberPipeline``."""

    frame_bgr: np.ndarray
    observations: List[HandObservation]
    raw_predictions: Dict[str, GesturePrediction]
    predictions: Dict[str, GesturePrediction]
    two_hand_event: Optional[Tuple[GestureType, Tuple[float, float], float]] = None
    fps: float = 0.0
    latency_ms: float = 0.0
    extra: Dict[str, float] = field(default_factory=dict)


class EmberPipeline:
    """Unified real-time pipeline: Camera -> Track -> Classify -> Stabilize -> VFX."""

    def __init__(
        self,
        config: Optional[EmberConfig] = None,
        tracker: Optional[HandTracker] = None,
        classifier: Optional[GestureClassifier] = None,
        stabilizer: Optional[TemporalGestureStabilizer] = None,
        vfx_engine: Optional[VFXEngine] = None,
        lazy_tracker: bool = False,
    ) -> None:
        self.config = config or EmberConfig()
        self.tracker = tracker
        self._owns_tracker = tracker is None and not lazy_tracker
        if self._owns_tracker:
            self.tracker = HandTracker(
                max_num_hands=self.config.max_num_hands,
                min_detection_confidence=self.config.min_detection_confidence,
                min_tracking_confidence=self.config.min_tracking_confidence,
                smoothing_alpha=self.config.landmark_smoothing_alpha,
            )

        self.classifier = classifier or RuleBasedGestureClassifier(
            min_confidence=self.config.min_gesture_confidence * 0.9,
            enable_extensions=self.config.enable_extension_hooks,
        )
        self.stabilizer = stabilizer or TemporalGestureStabilizer(
            ema_alpha=self.config.ema_alpha,
            enter_frames=self.config.enter_frames,
            exit_frames=self.config.exit_frames,
            min_confidence=self.config.min_gesture_confidence,
            enable_extension_hooks=self.config.enable_extension_hooks,
        )
        self.vfx_engine = vfx_engine or VFXEngine(
            registry=create_default_registry(
                fade_in_rate=self.config.effect_fade_in_rate,
                fade_out_rate=self.config.effect_fade_out_rate,
            )
        )
        self._last_timestamp: Optional[float] = None
        self._fps_ema: float = 30.0

    def process_frame(
        self,
        frame_bgr: np.ndarray,
        timestamp: Optional[float] = None,
    ) -> FrameResult:
        """Run full MediaPipe hand tracking, classification, and VFX on a live frame."""
        if self.tracker is None:
            self.tracker = HandTracker(
                max_num_hands=self.config.max_num_hands,
                min_detection_confidence=self.config.min_detection_confidence,
                min_tracking_confidence=self.config.min_tracking_confidence,
                smoothing_alpha=self.config.landmark_smoothing_alpha,
            )
            self._owns_tracker = True

        t0 = time.perf_counter()
        now = time.monotonic() if timestamp is None else float(timestamp)
        observations = self.tracker.process(frame_bgr, timestamp=now)
        result = self.process_observations(frame_bgr, observations, timestamp=now)
        result.latency_ms = (time.perf_counter() - t0) * 1000.0
        return result

    def process_observations(
        self,
        frame_bgr: np.ndarray,
        observations: List[HandObservation],
        timestamp: Optional[float] = None,
    ) -> FrameResult:
        """Run classification, temporal smoothing, and VFX using precomputed observations."""
        t0 = time.perf_counter()
        now = time.monotonic() if timestamp is None else float(timestamp)
        dt = 1.0 / 30.0 if self._last_timestamp is None else max(now - self._last_timestamp, 1e-4)
        self._last_timestamp = now

        inst_fps = 1.0 / dt
        self._fps_ema = 0.2 * inst_fps + 0.8 * self._fps_ema

        output = frame_bgr.copy()
        raw_preds: Dict[str, GesturePrediction] = {}
        stable_preds: Dict[str, GesturePrediction] = {}

        for obs in observations:
            raw_pred = self.classifier.predict(obs)
            stable_pred = self.stabilizer.update(
                hand_id=obs.hand_id,
                raw_prediction=raw_pred,
                observation=obs,
                timestamp=now,
            )
            raw_preds[obs.hand_id] = raw_pred
            stable_preds[obs.hand_id] = stable_pred

        two_hand_event = self.stabilizer.detect_two_hand_interaction(observations, stable_preds)

        # Render hand skeleton underneath luminous additive VFX
        if self.config.draw_landmarks:
            for obs in observations:
                pred = stable_preds.get(obs.hand_id)
                accent = (
                    GESTURE_CATALOG[pred.gesture].accent_bgr
                    if (pred is not None and pred.gesture in GESTURE_CATALOG)
                    else (200, 215, 235)
                )
                draw_hand_skeleton(output, obs, accent_bgr=accent, alpha=0.82)

        self.vfx_engine.update_and_render(
            frame_bgr=output,
            observations=observations,
            predictions=stable_preds,
            dt=dt,
        )

        if self.config.draw_hud:
            VFXEngine.draw_hud(
                frame_bgr=output,
                observations=observations,
                predictions=stable_preds,
                fps=self._fps_ema,
                classifier_name=self.classifier.name,
            )

        return FrameResult(
            frame_bgr=output,
            observations=observations,
            raw_predictions=raw_preds,
            predictions=stable_preds,
            two_hand_event=two_hand_event,
            fps=self._fps_ema,
            latency_ms=(time.perf_counter() - t0) * 1000.0,
        )

    def close(self) -> None:
        if self._owns_tracker and self.tracker is not None:
            self.tracker.close()
            self.tracker = None

    def __enter__(self) -> "EmberPipeline":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()
