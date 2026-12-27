"""Temporal smoothing, debouncing, and multi-hand/motion extension hooks."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

from ember.gestures import GesturePrediction, GestureType, HandObservation


@dataclass
class _HandTemporalState:
    ema_probs: Dict[GestureType, float] = field(default_factory=dict)
    active_gesture: GestureType = GestureType.UNKNOWN
    candidate_gesture: GestureType = GestureType.UNKNOWN
    candidate_frames: int = 0
    absent_frames: int = 0
    last_seen_time: float = 0.0


class TemporalGestureStabilizer:
    """Stabilize frame-by-frame gesture predictions with EMA + hysteresis.

    Prevents accidental VFX triggers during fast hand transitions by requiring:
    1. Exponentially smoothed probability to exceed ``min_confidence``.
    2. ``enter_frames`` consecutive agreeing frames before activating a new gesture.
    3. ``exit_frames`` consecutive non-matching frames before releasing an active gesture.

    Also provides Phase 4 extension hooks for two-hand interactions (Portal)
    and high-velocity dynamic motions (Punch / Shockwave).
    """

    def __init__(
        self,
        ema_alpha: float = 0.45,
        enter_frames: int = 3,
        exit_frames: int = 4,
        min_confidence: float = 0.58,
        enable_extension_hooks: bool = False,
        punch_speed_threshold_px_s: float = 1150.0,
    ) -> None:
        self.ema_alpha = float(np.clip(ema_alpha, 0.05, 1.0))
        self.enter_frames = max(1, int(enter_frames))
        self.exit_frames = max(1, int(exit_frames))
        self.min_confidence = float(min_confidence)
        self.enable_extension_hooks = bool(enable_extension_hooks)
        self.punch_speed_threshold_px_s = float(punch_speed_threshold_px_s)
        self._states: Dict[str, _HandTemporalState] = {}

    def update(
        self,
        hand_id: str,
        raw_prediction: GesturePrediction,
        observation: Optional[HandObservation] = None,
        timestamp: float = 0.0,
    ) -> GesturePrediction:
        """Update temporal filter for a single hand and return stabilized prediction."""
        state = self._states.setdefault(hand_id, _HandTemporalState())
        state.last_seen_time = float(timestamp)

        # Update exponential moving average over class probabilities
        all_keys = set(state.ema_probs.keys()) | set(raw_prediction.probabilities.keys())
        if raw_prediction.gesture != GestureType.UNKNOWN:
            all_keys.add(raw_prediction.gesture)

        alpha = self.ema_alpha
        for key in all_keys:
            obs_p = raw_prediction.probabilities.get(
                key,
                raw_prediction.confidence if key == raw_prediction.gesture else 0.0,
            )
            prev_p = state.ema_probs.get(key, obs_p)
            state.ema_probs[key] = float(alpha * obs_p + (1.0 - alpha) * prev_p)

        # Identify best smoothed candidate
        if state.ema_probs:
            top_gesture = max(state.ema_probs, key=lambda g: state.ema_probs[g])
            top_conf = state.ema_probs[top_gesture]
        else:
            top_gesture = raw_prediction.gesture
            top_conf = raw_prediction.confidence

        candidate = (
            top_gesture
            if (raw_prediction.gesture != GestureType.UNKNOWN and top_conf >= self.min_confidence)
            else GestureType.UNKNOWN
        )

        # Hysteresis state transitions
        if candidate == state.active_gesture:
            state.candidate_gesture = candidate
            state.candidate_frames = 0
            state.absent_frames = 0
        elif candidate == GestureType.UNKNOWN:
            state.absent_frames += 1
            state.candidate_frames = 0
            if state.absent_frames >= self.exit_frames:
                state.active_gesture = GestureType.UNKNOWN
                state.absent_frames = 0
        else:
            state.absent_frames = 0
            if candidate == state.candidate_gesture:
                state.candidate_frames += 1
            else:
                state.candidate_gesture = candidate
                state.candidate_frames = 1

            if state.candidate_frames >= self.enter_frames:
                state.active_gesture = candidate
                state.candidate_frames = 0

        # Optional Phase 4 dynamic gesture hook (Punch -> Shockwave)
        active = state.active_gesture
        if (
            self.enable_extension_hooks
            and observation is not None
            and active == GestureType.CLOSED_FIST
            and observation.speed_px_per_sec >= self.punch_speed_threshold_px_s
        ):
            active = GestureType.PUNCH_MOTION

        active_conf = state.ema_probs.get(active, top_conf)
        return GesturePrediction(
            gesture=active,
            confidence=float(active_conf),
            probabilities=dict(state.ema_probs),
            source=f"{raw_prediction.source}+temporal",
            is_stable=(active != GestureType.UNKNOWN),
        )

    def detect_two_hand_interaction(
        self,
        observations: List[HandObservation],
        predictions: Dict[str, GesturePrediction],
    ) -> Optional[Tuple[GestureType, Tuple[float, float], float]]:
        """Extension hook for two-hand spells such as Two Open Hands -> Portal.

        Returns ``(GestureType.TWO_HAND_PORTAL, midpoint_px, separation_px)``
        when ``enable_extension_hooks=True`` and two open palms are held apart.
        """
        if not self.enable_extension_hooks or len(observations) < 2:
            return None

        open_hands = [
            obs
            for obs in observations
            if predictions.get(obs.hand_id) is not None
            and predictions[obs.hand_id].gesture == GestureType.OPEN_PALM
        ]
        if len(open_hands) < 2:
            return None

        h1, h2 = open_hands[0], open_hands[1]
        p1 = np.array(h1.palm_center_px, dtype=np.float32)
        p2 = np.array(h2.palm_center_px, dtype=np.float32)
        dist = float(np.linalg.norm(p1 - p2))
        avg_scale = 0.5 * (h1.palm_scale_px + h2.palm_scale_px)
        if dist >= 1.6 * avg_scale:
            mid = (float(0.5 * (p1[0] + p2[0])), float(0.5 * (p1[1] + p2[1])))
            return GestureType.TWO_HAND_PORTAL, mid, dist
        return None

    def reset(self, hand_id: Optional[str] = None) -> None:
        """Clear temporal state for one hand or all tracked hands."""
        if hand_id is None:
            self._states.clear()
        else:
            self._states.pop(hand_id, None)
