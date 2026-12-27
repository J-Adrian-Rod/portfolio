"""Fast particle primitives and additive bloom compositing for OpenCV BGR frames."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

import cv2
import numpy as np


@dataclass
class Particle:
    """Single 2D visual effect particle with thermal/color lifecycle."""

    x: float
    y: float
    vx: float
    vy: float
    age: float
    lifetime: float
    size: float
    color_bgr: Tuple[int, int, int]
    drag: float = 0.96
    gravity: float = 0.0
    spin: float = 0.0
    angle: float = 0.0
    kind: str = "circle"

    @property
    def progress(self) -> float:
        """Normalized age in ``[0, 1]``."""
        return float(np.clip(self.age / max(self.lifetime, 1e-4), 0.0, 1.0))

    @property
    def alive(self) -> bool:
        return self.age < self.lifetime

    def step(self, dt: float) -> None:
        """Advance position, velocity, and rotation by ``dt`` seconds."""
        self.age += dt
        decay = self.drag ** (dt * 60.0)
        self.vx *= decay
        self.vy = self.vy * decay + self.gravity * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.angle += self.spin * dt


def composite_additive_bloom(
    frame_bgr: np.ndarray,
    glow_layer_bgr: np.ndarray,
    core_gain: float = 0.95,
    bloom_gain: float = 0.72,
    blur_sigma: float = 9.0,
) -> np.ndarray:
    """Additively blend ``glow_layer_bgr`` onto ``frame_bgr`` with soft bloom."""
    if not np.any(glow_layer_bgr):
        return frame_bgr

    # Downsample -> Gaussian blur -> upsample for fast wide bloom
    h, w = glow_layer_bgr.shape[:2]
    small_w = max(1, w // 2)
    small_h = max(1, h // 2)
    down = cv2.resize(glow_layer_bgr, (small_w, small_h), interpolation=cv2.INTER_LINEAR)
    blurred_small = cv2.GaussianBlur(down, (0, 0), sigmaX=blur_sigma, sigmaY=blur_sigma)
    bloom = cv2.resize(blurred_small, (w, h), interpolation=cv2.INTER_LINEAR)

    # Combine crisp core + soft atmospheric halo using saturating float add
    combined = (
        frame_bgr.astype(np.float32)
        + glow_layer_bgr.astype(np.float32) * float(core_gain)
        + bloom.astype(np.float32) * float(bloom_gain)
    )
    np.clip(combined, 0.0, 255.0, out=combined)
    frame_bgr[:] = combined.astype(np.uint8)
    return frame_bgr


def draw_star_flare(
    canvas: np.ndarray,
    center: Tuple[float, float],
    radius: float,
    color_bgr: Tuple[int, int, int],
    intensity: float = 1.0,
) -> None:
    """Draw a 4-point optical star flare at ``center`` onto an additive canvas."""
    cx, cy = int(round(center[0])), int(round(center[1]))
    r = max(2, int(round(radius)))
    if intensity <= 0.02:
        return
    c_main = tuple(int(np.clip(ch * intensity, 0, 255)) for ch in color_bgr)
    c_hot = tuple(int(np.clip(255 * intensity, 0, 255)) for _ in range(3))

    cv2.line(canvas, (cx - r, cy), (cx + r, cy), c_main, thickness=2, lineType=cv2.LINE_AA)
    cv2.line(canvas, (cx, cy - r), (cx, cy + r), c_main, thickness=2, lineType=cv2.LINE_AA)
    diag = max(2, int(r * 0.52))
    cv2.line(
        canvas, (cx - diag, cy - diag), (cx + diag, cy + diag), c_main, thickness=1, lineType=cv2.LINE_AA
    )
    cv2.line(
        canvas, (cx - diag, cy + diag), (cx + diag, cy - diag), c_main, thickness=1, lineType=cv2.LINE_AA
    )
    cv2.circle(canvas, (cx, cy), max(2, r // 4), c_hot, -1, cv2.LINE_AA)
