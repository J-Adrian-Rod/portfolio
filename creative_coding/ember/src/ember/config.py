"""Configuration and gesture metadata registry for Project EMBER."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

from ember.gestures import GestureMetadata, GestureType

# Canonical MediaPipe landmark indices referenced in config
WRIST = 0
THUMB_TIP = 4
INDEX_TIP = 8
MIDDLE_MCP = 9

GESTURE_CATALOG: Dict[GestureType, GestureMetadata] = {
    GestureType.CLOSED_FIST: GestureMetadata(
        gesture=GestureType.CLOSED_FIST,
        display_name="Closed Fist",
        effect_name="Fire",
        description="Volumetric flames and rising embers surround the fist.",
        anchor_landmark=MIDDLE_MCP,
        accent_bgr=(35, 115, 255),
        is_core=True,
    ),
    GestureType.PEACE_SIGN: GestureMetadata(
        gesture=GestureType.PEACE_SIGN,
        display_name="Peace Sign",
        effect_name="Harmony",
        description="Blooming petals, harmonic rings, and pastel sparkles.",
        anchor_landmark=MIDDLE_MCP,
        accent_bgr=(215, 130, 255),
        is_core=True,
    ),
    GestureType.OPEN_PALM: GestureMetadata(
        gesture=GestureType.OPEN_PALM,
        display_name="Open Palm",
        effect_name="Energy Shield",
        description="Expanding luminous arcane hex barrier anchored to the palm.",
        anchor_landmark=MIDDLE_MCP,
        accent_bgr=(255, 210, 60),
        is_core=True,
    ),
    GestureType.POINTING: GestureMetadata(
        gesture=GestureType.POINTING,
        display_name="Pointing",
        effect_name="Magic Trail",
        description="Glowing stardust comet ribbon following the index fingertip.",
        anchor_landmark=INDEX_TIP,
        accent_bgr=(255, 185, 90),
        is_core=True,
    ),
    # Planned Phase 4 gesture library slots
    GestureType.PINCHING: GestureMetadata(
        gesture=GestureType.PINCHING,
        display_name="Pinching",
        effect_name="Energy Orb",
        description="A crackling energy orb forms between thumb and index fingertips.",
        anchor_landmark=THUMB_TIP,
        accent_bgr=(255, 135, 45),
        is_core=False,
    ),
    GestureType.THUMBS_UP: GestureMetadata(
        gesture=GestureType.THUMBS_UP,
        display_name="Thumbs Up",
        effect_name="Celebration",
        description="Festive confetti bursts radiate upward.",
        anchor_landmark=THUMB_TIP,
        accent_bgr=(70, 225, 255),
        is_core=False,
    ),
    GestureType.TWO_HAND_PORTAL: GestureMetadata(
        gesture=GestureType.TWO_HAND_PORTAL,
        display_name="Two Open Hands",
        effect_name="Portal",
        description="A swirling spark portal opens between two outstretched palms.",
        anchor_landmark=MIDDLE_MCP,
        accent_bgr=(40, 155, 255),
        is_core=False,
        requires_two_hands=True,
    ),
    GestureType.PUNCH_MOTION: GestureMetadata(
        gesture=GestureType.PUNCH_MOTION,
        display_name="Punching Motion",
        effect_name="Shockwave",
        description="A radial kinetic shockwave pulses outward along the punch vector.",
        anchor_landmark=MIDDLE_MCP,
        accent_bgr=(120, 235, 255),
        is_core=False,
        is_dynamic=True,
    ),
}


@dataclass
class EmberConfig:
    """Runtime hyperparameters for tracking, stabilization, and rendering."""

    # Camera & tracking
    camera_index: int = 0
    frame_width: int = 1280
    frame_height: int = 720
    mirror_camera: bool = True
    max_num_hands: int = 2
    min_detection_confidence: float = 0.65
    min_tracking_confidence: float = 0.55
    landmark_smoothing_alpha: float = 0.65

    # Temporal stabilization (reduces accidental triggers)
    min_gesture_confidence: float = 0.58
    enter_frames: int = 3
    exit_frames: int = 4
    ema_alpha: float = 0.45

    # VFX behavior
    effect_fade_in_rate: float = 5.5
    effect_fade_out_rate: float = 2.6
    draw_landmarks: bool = True
    draw_hud: bool = True
    enable_extension_hooks: bool = False
