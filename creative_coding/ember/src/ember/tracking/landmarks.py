"""MediaPipe hand landmark geometry, topology, and skeleton rendering."""

from __future__ import annotations

from typing import Dict, List, Tuple

import cv2
import numpy as np

from ember.gestures import HandObservation

# MediaPipe 21 Hand Landmark indices
WRIST = 0
THUMB_CMC = 1
THUMB_MCP = 2
THUMB_IP = 3
THUMB_TIP = 4
INDEX_MCP = 5
INDEX_PIP = 6
INDEX_DIP = 7
INDEX_TIP = 8
MIDDLE_MCP = 9
MIDDLE_PIP = 10
MIDDLE_DIP = 11
MIDDLE_TIP = 12
RING_MCP = 13
RING_PIP = 14
RING_DIP = 15
RING_TIP = 16
PINKY_MCP = 17
PINKY_PIP = 18
PINKY_DIP = 19
PINKY_TIP = 20

LANDMARK_NAMES: Tuple[str, ...] = (
    "wrist",
    "thumb_cmc",
    "thumb_mcp",
    "thumb_ip",
    "thumb_tip",
    "index_mcp",
    "index_pip",
    "index_dip",
    "index_tip",
    "middle_mcp",
    "middle_pip",
    "middle_dip",
    "middle_tip",
    "ring_mcp",
    "ring_pip",
    "ring_dip",
    "ring_tip",
    "pinky_mcp",
    "pinky_pip",
    "pinky_dip",
    "pinky_tip",
)

FINGERTIP_INDICES: Tuple[int, ...] = (
    THUMB_TIP,
    INDEX_TIP,
    MIDDLE_TIP,
    RING_TIP,
    PINKY_TIP,
)

PALM_INDICES: Tuple[int, ...] = (
    WRIST,
    INDEX_MCP,
    MIDDLE_MCP,
    RING_MCP,
    PINKY_MCP,
)

FINGER_CHAINS: Dict[str, Tuple[int, int, int, int, int]] = {
    "thumb": (WRIST, THUMB_CMC, THUMB_MCP, THUMB_IP, THUMB_TIP),
    "index": (WRIST, INDEX_MCP, INDEX_PIP, INDEX_DIP, INDEX_TIP),
    "middle": (WRIST, MIDDLE_MCP, MIDDLE_PIP, MIDDLE_DIP, MIDDLE_TIP),
    "ring": (WRIST, RING_MCP, RING_PIP, RING_DIP, RING_TIP),
    "pinky": (WRIST, PINKY_MCP, PINKY_PIP, PINKY_DIP, PINKY_TIP),
}

# Canonical skeleton edges (independent of MediaPipe version)
HAND_CONNECTIONS: Tuple[Tuple[int, int], ...] = (
    (WRIST, THUMB_CMC),
    (THUMB_CMC, THUMB_MCP),
    (THUMB_MCP, THUMB_IP),
    (THUMB_IP, THUMB_TIP),
    (WRIST, INDEX_MCP),
    (INDEX_MCP, INDEX_PIP),
    (INDEX_PIP, INDEX_DIP),
    (INDEX_DIP, INDEX_TIP),
    (INDEX_MCP, MIDDLE_MCP),
    (MIDDLE_MCP, MIDDLE_PIP),
    (MIDDLE_PIP, MIDDLE_DIP),
    (MIDDLE_DIP, MIDDLE_TIP),
    (MIDDLE_MCP, RING_MCP),
    (RING_MCP, RING_PIP),
    (RING_PIP, RING_DIP),
    (RING_DIP, RING_TIP),
    (RING_MCP, PINKY_MCP),
    (WRIST, PINKY_MCP),
    (PINKY_MCP, PINKY_PIP),
    (PINKY_PIP, PINKY_DIP),
    (PINKY_DIP, PINKY_TIP),
)


def joint_angle_degrees(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> float:
    """Compute interior angle ABC in degrees in ``[0, 180]``.

    A straight finger joint evaluates close to ``180`` degrees; a tightly
    curled joint evaluates closer to ``30-60`` degrees.
    """
    ba = a - b
    bc = c - b
    norm_ba = float(np.linalg.norm(ba))
    norm_bc = float(np.linalg.norm(bc))
    if norm_ba < 1e-8 or norm_bc < 1e-8:
        return 180.0
    cos_theta = float(np.dot(ba, bc) / (norm_ba * norm_bc))
    cos_theta = float(np.clip(cos_theta, -1.0, 1.0))
    return float(np.degrees(np.arccos(cos_theta)))


def compute_palm_center(landmarks_px: np.ndarray) -> Tuple[float, float]:
    """Return the centroid of the five palm anchor landmarks in pixel space."""
    pts = landmarks_px[list(PALM_INDICES)]
    center = np.mean(pts, axis=0)
    return float(center[0]), float(center[1])


def compute_palm_scale(landmarks: np.ndarray) -> float:
    """Return characteristic hand scale as distance from wrist to middle MCP."""
    dist = float(np.linalg.norm(landmarks[MIDDLE_MCP] - landmarks[WRIST]))
    if dist < 1e-6:
        # Fallback to mean distance from wrist to all MCPs
        mcp_dists = [
            float(np.linalg.norm(landmarks[idx] - landmarks[WRIST]))
            for idx in (INDEX_MCP, MIDDLE_MCP, RING_MCP, PINKY_MCP)
        ]
        dist = max(float(np.mean(mcp_dists)), 1e-6)
    return dist


def compute_hand_orientation(landmarks_px: np.ndarray) -> float:
    """Return hand roll angle in radians from wrist to middle MCP.

    An upright hand pointing toward the top of the image has orientation near
    ``-pi / 2`` in standard image coordinates (y downward).
    """
    delta = landmarks_px[MIDDLE_MCP] - landmarks_px[WRIST]
    return float(np.arctan2(delta[1], delta[0]))


def landmarks_norm_to_px(
    landmarks_norm: np.ndarray,
    frame_width: int,
    frame_height: int,
) -> np.ndarray:
    """Project normalized ``(21, 3)`` landmarks onto ``(21, 2)`` pixel coords."""
    pts = np.empty((21, 2), dtype=np.float32)
    pts[:, 0] = landmarks_norm[:, 0] * float(frame_width)
    pts[:, 1] = landmarks_norm[:, 1] * float(frame_height)
    return pts


def draw_hand_skeleton(
    frame: np.ndarray,
    observation: HandObservation,
    accent_bgr: Tuple[int, int, int] = (255, 200, 90),
    alpha: float = 0.85,
) -> np.ndarray:
    """Render a clean, softly glowing 21-landmark hand skeleton onto ``frame``."""
    overlay = frame.copy()
    pts = np.round(observation.landmarks_px).astype(int)

    # Subtle outer bone glow + crisp inner line
    glow_color = tuple(int(min(255, c * 0.75)) for c in accent_bgr)
    for start_idx, end_idx in HAND_CONNECTIONS:
        p1 = tuple(pts[start_idx])
        p2 = tuple(pts[end_idx])
        cv2.line(overlay, p1, p2, glow_color, thickness=4, lineType=cv2.LINE_AA)
        cv2.line(overlay, p1, p2, (240, 245, 255), thickness=1, lineType=cv2.LINE_AA)

    for idx, (x, y) in enumerate(pts):
        is_tip = idx in FINGERTIP_INDICES
        radius = 5 if is_tip else 3
        fill = accent_bgr if is_tip else (235, 240, 250)
        cv2.circle(overlay, (int(x), int(y)), radius + 1, (20, 24, 30), -1, cv2.LINE_AA)
        cv2.circle(overlay, (int(x), int(y)), radius, fill, -1, cv2.LINE_AA)

    cv2.addWeighted(overlay, alpha, frame, 1.0 - alpha, 0.0, dst=frame)
    return frame


def compute_finger_angles(landmarks: np.ndarray) -> Dict[str, List[float]]:
    """Compute the three interior joint angles (degrees) for every finger."""
    angles: Dict[str, List[float]] = {}
    for name, chain in FINGER_CHAINS.items():
        angles[name] = [
            joint_angle_degrees(landmarks[chain[0]], landmarks[chain[1]], landmarks[chain[2]]),
            joint_angle_degrees(landmarks[chain[1]], landmarks[chain[2]], landmarks[chain[3]]),
            joint_angle_degrees(landmarks[chain[2]], landmarks[chain[3]], landmarks[chain[4]]),
        ]
    return angles
