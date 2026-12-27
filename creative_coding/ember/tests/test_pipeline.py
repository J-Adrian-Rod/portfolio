"""End-to-end headless pipeline integration tests."""

from __future__ import annotations

import numpy as np

from ember.config import EmberConfig
from ember.gestures import GestureType
from ember.pipeline import EmberPipeline
from ember.recognition.dataset import synthesize_hand_landmarks
from ember.tracking.hand_tracker import observation_from_landmarks


def test_end_to_end_pipeline_transitions_from_fire_to_shield() -> None:
    config = EmberConfig(enter_frames=2, exit_frames=2, draw_landmarks=True, draw_hud=True)
    pipeline = EmberPipeline(config=config, lazy_tracker=True)
    frame = np.full((360, 480, 3), 18, dtype=np.uint8)

    fist_lms = synthesize_hand_landmarks(GestureType.CLOSED_FIST, rng=np.random.default_rng(1), noise_std=0.0)
    palm_lms = synthesize_hand_landmarks(GestureType.OPEN_PALM, rng=np.random.default_rng(2), noise_std=0.0)

    # Activate Fire (Closed Fist)
    last_res = None
    for i in range(4):
        obs = observation_from_landmarks(fist_lms, 480, 360, handedness="Right", hand_id="Right", timestamp=i * 0.033)
        last_res = pipeline.process_observations(frame, [obs], timestamp=i * 0.033)

    assert last_res is not None
    assert last_res.predictions["Right"].gesture == GestureType.CLOSED_FIST
    assert last_res.frame_bgr.shape == frame.shape
    assert float(last_res.frame_bgr.mean()) > float(frame.mean())

    # Transition smoothly to Energy Shield (Open Palm)
    for j in range(4, 10):
        obs = observation_from_landmarks(palm_lms, 480, 360, handedness="Right", hand_id="Right", timestamp=j * 0.033)
        last_res = pipeline.process_observations(frame, [obs], timestamp=j * 0.033)

    assert last_res.predictions["Right"].gesture == GestureType.OPEN_PALM
    assert last_res.latency_ms >= 0.0
