"""Real-time hand detection, tracking, smoothing, and kinematics via MediaPipe."""

from __future__ import annotations

import time
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from ember.gestures import HandObservation
from ember.tracking.landmarks import (
    compute_hand_orientation,
    compute_palm_center,
    compute_palm_scale,
    landmarks_norm_to_px,
)

HAND_LANDMARKER_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
)
DEFAULT_MODEL_CACHE = Path.home() / ".cache" / "ember" / "hand_landmarker.task"


def observation_from_landmarks(
    landmarks_norm: np.ndarray,
    frame_width: int,
    frame_height: int,
    handedness: str = "Right",
    hand_id: Optional[str] = None,
    detection_score: float = 1.0,
    timestamp: float = 0.0,
    velocity_px_per_sec: Tuple[float, float] = (0.0, 0.0),
) -> HandObservation:
    """Build a ``HandObservation`` directly from normalized ``(21, 3)`` landmarks.

    This factory is shared by the live MediaPipe tracker, offline dataset
    replay, automated tests, and headless VFX demo rendering.
    """
    lm_norm = np.asarray(landmarks_norm, dtype=np.float32).reshape(21, 3)
    lm_px = landmarks_norm_to_px(lm_norm, frame_width, frame_height)
    palm_center = compute_palm_center(lm_px)
    palm_scale = compute_palm_scale(lm_px)
    orientation = compute_hand_orientation(lm_px)
    return HandObservation(
        hand_id=hand_id or handedness,
        handedness=handedness,
        landmarks_norm=lm_norm,
        landmarks_px=lm_px,
        palm_center_px=palm_center,
        palm_scale_px=palm_scale,
        orientation_rad=orientation,
        velocity_px_per_sec=velocity_px_per_sec,
        detection_score=float(detection_score),
        timestamp=float(timestamp),
    )


class _HandKinematicsState:
    """Internal per-hand temporal smoother for landmarks and palm velocity."""

    def __init__(self, landmarks_norm: np.ndarray, palm_px: Tuple[float, float], timestamp: float) -> None:
        self.landmarks_norm = landmarks_norm.copy()
        self.palm_px = palm_px
        self.velocity = (0.0, 0.0)
        self.timestamp = timestamp


class HandTracker:
    """MediaPipe hand tracker supporting both Solutions and Tasks APIs.

    MediaPipe 0.10.x transitioned from ``mp.solutions.hands`` to
    ``mp.tasks.vision.HandLandmarker``. ``HandTracker`` detects whichever API
    is available in the installed MediaPipe wheel and provides a unified
    ``process(frame_bgr, timestamp)`` interface with exponential smoothing and
    per-hand velocity estimation.
    """

    def __init__(
        self,
        max_num_hands: int = 2,
        min_detection_confidence: float = 0.65,
        min_tracking_confidence: float = 0.55,
        smoothing_alpha: float = 0.65,
        model_path: Optional[Path] = None,
        auto_download_model: bool = True,
    ) -> None:
        self.max_num_hands = max_num_hands
        self.min_detection_confidence = min_detection_confidence
        self.min_tracking_confidence = min_tracking_confidence
        self.smoothing_alpha = float(np.clip(smoothing_alpha, 0.05, 1.0))
        self.model_path = Path(model_path) if model_path is not None else DEFAULT_MODEL_CACHE
        self.auto_download_model = auto_download_model

        self._backend: str = "uninitialized"
        self._solutions_hands = None
        self._tasks_landmarker = None
        self._states: Dict[str, _HandKinematicsState] = {}
        self._last_timestamp_ms: int = -1

        self._initialize_backend()

    @property
    def backend(self) -> str:
        """Return active MediaPipe backend name (``solutions`` or ``tasks``)."""
        return self._backend

    def _initialize_backend(self) -> None:
        import mediapipe as mp

        if hasattr(mp, "solutions") and hasattr(mp.solutions, "hands"):
            self._solutions_hands = mp.solutions.hands.Hands(
                static_image_mode=False,
                max_num_hands=self.max_num_hands,
                model_complexity=1,
                min_detection_confidence=self.min_detection_confidence,
                min_tracking_confidence=self.min_tracking_confidence,
            )
            self._backend = "solutions"
            return

        # Fallback to MediaPipe Tasks API (MediaPipe >= 0.10.30)
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision

        model_file = self._ensure_task_model()
        base_options = mp_python.BaseOptions(model_asset_path=str(model_file))
        options = vision.HandLandmarkerOptions(
            base_options=base_options,
            running_mode=vision.RunningMode.VIDEO,
            num_hands=self.max_num_hands,
            min_hand_detection_confidence=self.min_detection_confidence,
            min_hand_presence_confidence=self.min_tracking_confidence,
            min_tracking_confidence=self.min_tracking_confidence,
        )
        self._tasks_landmarker = vision.HandLandmarker.create_from_options(options)
        self._backend = "tasks"

    def _ensure_task_model(self) -> Path:
        if self.model_path.exists() and self.model_path.stat().st_size > 0:
            return self.model_path
        if not self.auto_download_model:
            raise FileNotFoundError(
                f"MediaPipe HandLandmarker model not found at {self.model_path}. "
                f"Download it from {HAND_LANDMARKER_MODEL_URL}."
            )
        self.model_path.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(HAND_LANDMARKER_MODEL_URL, str(self.model_path))
        return self.model_path

    def process(
        self,
        frame_bgr: np.ndarray,
        timestamp: Optional[float] = None,
    ) -> List[HandObservation]:
        """Detect and track hands in an OpenCV BGR frame."""
        now = time.monotonic() if timestamp is None else float(timestamp)
        frame_h, frame_w = frame_bgr.shape[:2]
        frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)

        raw_hands = self._detect_raw(frame_rgb, now)
        observations: List[HandObservation] = []
        seen_ids = set()

        for idx, (landmarks_norm, handedness, score) in enumerate(raw_hands):
            hand_id = handedness if handedness not in seen_ids else f"{handedness}_{idx}"
            seen_ids.add(hand_id)

            smoothed_norm, velocity = self._update_kinematics(
                hand_id=hand_id,
                landmarks_norm=landmarks_norm,
                frame_w=frame_w,
                frame_h=frame_h,
                timestamp=now,
            )
            observations.append(
                observation_from_landmarks(
                    landmarks_norm=smoothed_norm,
                    frame_width=frame_w,
                    frame_height=frame_h,
                    handedness=handedness,
                    hand_id=hand_id,
                    detection_score=score,
                    timestamp=now,
                    velocity_px_per_sec=velocity,
                )
            )

        # Prune stale hands absent for > 0.75 s
        stale_ids = [
            hid
            for hid, st in self._states.items()
            if hid not in seen_ids and (now - st.timestamp) > 0.75
        ]
        for hid in stale_ids:
            del self._states[hid]

        return observations

    def _detect_raw(
        self,
        frame_rgb: np.ndarray,
        timestamp: float,
    ) -> List[Tuple[np.ndarray, str, float]]:
        detections: List[Tuple[np.ndarray, str, float]] = []

        if self._backend == "solutions" and self._solutions_hands is not None:
            results = self._solutions_hands.process(frame_rgb)
            if not results.multi_hand_landmarks:
                return detections

            handedness_list = results.multi_handedness or []
            for idx, hand_lms in enumerate(results.multi_hand_landmarks):
                arr = np.array(
                    [[lm.x, lm.y, lm.z] for lm in hand_lms.landmark],
                    dtype=np.float32,
                )
                label = "Right"
                score = 1.0
                if idx < len(handedness_list) and handedness_list[idx].classification:
                    cls = handedness_list[idx].classification[0]
                    label = cls.label or "Right"
                    score = float(cls.score)
                detections.append((arr, label, score))
            return detections

        if self._backend == "tasks" and self._tasks_landmarker is not None:
            import mediapipe as mp

            ts_ms = int(timestamp * 1000.0)
            if ts_ms <= self._last_timestamp_ms:
                ts_ms = self._last_timestamp_ms + 1
            self._last_timestamp_ms = ts_ms

            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=frame_rgb)
            result = self._tasks_landmarker.detect_for_video(mp_image, ts_ms)
            if not result.hand_landmarks:
                return detections

            for idx, hand_lms in enumerate(result.hand_landmarks):
                arr = np.array([[lm.x, lm.y, lm.z] for lm in hand_lms], dtype=np.float32)
                label = "Right"
                score = 1.0
                if idx < len(result.handedness) and result.handedness[idx]:
                    cat = result.handedness[idx][0]
                    label = cat.category_name or "Right"
                    score = float(cat.score)
                detections.append((arr, label, score))

        return detections

    def _update_kinematics(
        self,
        hand_id: str,
        landmarks_norm: np.ndarray,
        frame_w: int,
        frame_h: int,
        timestamp: float,
    ) -> Tuple[np.ndarray, Tuple[float, float]]:
        prev = self._states.get(hand_id)
        if prev is None:
            lm_px = landmarks_norm_to_px(landmarks_norm, frame_w, frame_h)
            palm_px = compute_palm_center(lm_px)
            self._states[hand_id] = _HandKinematicsState(landmarks_norm, palm_px, timestamp)
            return landmarks_norm, (0.0, 0.0)

        alpha = self.smoothing_alpha
        smoothed = alpha * landmarks_norm + (1.0 - alpha) * prev.landmarks_norm
        lm_px = landmarks_norm_to_px(smoothed, frame_w, frame_h)
        palm_px = compute_palm_center(lm_px)

        dt = max(timestamp - prev.timestamp, 1e-4)
        inst_vx = (palm_px[0] - prev.palm_px[0]) / dt
        inst_vy = (palm_px[1] - prev.palm_px[1]) / dt

        vel_alpha = 0.45
        vx = vel_alpha * inst_vx + (1.0 - vel_alpha) * prev.velocity[0]
        vy = vel_alpha * inst_vy + (1.0 - vel_alpha) * prev.velocity[1]

        prev.landmarks_norm = smoothed
        prev.palm_px = palm_px
        prev.velocity = (float(vx), float(vy))
        prev.timestamp = timestamp
        return smoothed, prev.velocity

    def close(self) -> None:
        """Release underlying MediaPipe resources."""
        if self._solutions_hands is not None:
            self._solutions_hands.close()
            self._solutions_hands = None
        if self._tasks_landmarker is not None:
            self._tasks_landmarker.close()
            self._tasks_landmarker = None

    def __enter__(self) -> "HandTracker":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()
