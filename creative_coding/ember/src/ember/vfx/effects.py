"""Procedural visual effects for Project EMBER's core 4 gestures.

Implemented effects:
- ``FireEffect`` (Closed Fist): volumetric flames, incandescent core, rising embers.
- ``HarmonyEffect`` (Peace Sign): blooming petals, harmonic rings, floating sparkles.
- ``EnergyShieldEffect`` (Open Palm): rotating arcane hex barrier with energy ripples.
- ``MagicTrailEffect`` (Pointing): tapered fingertip stardust ribbon and flare.
"""

from __future__ import annotations

from collections import deque
from typing import Deque, List, Optional, Tuple

import cv2
import numpy as np

from ember.gestures import GestureType, HandObservation
from ember.tracking.landmarks import INDEX_TIP, MIDDLE_TIP
from ember.vfx.base import BaseEffect
from ember.vfx.particles import Particle, draw_star_flare


def _scale_color(bgr: Tuple[int, int, int], factor: float) -> Tuple[int, int, int]:
    f = float(np.clip(factor, 0.0, 1.5))
    return (
        int(np.clip(bgr[0] * f, 0, 255)),
        int(np.clip(bgr[1] * f, 0, 255)),
        int(np.clip(bgr[2] * f, 0, 255)),
    )


def _fire_palette(progress: float) -> Tuple[int, int, int]:
    """Thermal BGR color ramp from white-gold core to deep crimson ember."""
    p = float(np.clip(progress, 0.0, 1.0))
    if p < 0.25:
        t = p / 0.25
        # White-yellow -> bright gold
        return (int(220 * (1.0 - t) + 40 * t), int(250 * (1.0 - t) + 215 * t), 255)
    if p < 0.65:
        t = (p - 0.25) / 0.40
        # Bright gold -> fiery orange
        return (int(40 * (1.0 - t) + 12 * t), int(215 * (1.0 - t) + 95 * t), 255)
    t = (p - 0.65) / 0.35
    # Fiery orange -> deep crimson fade
    return (int(12 * (1.0 - t)), int(95 * (1.0 - t) + 18 * t), int(255 * (1.0 - 0.45 * t)))


class FireEffect(BaseEffect):
    """Volumetric rising flames and embers anchored to a Closed Fist."""

    gesture = GestureType.CLOSED_FIST

    def __init__(
        self,
        fade_in_rate: float = 6.0,
        fade_out_rate: float = 2.4,
        seed: Optional[int] = None,
    ) -> None:
        super().__init__(fade_in_rate=fade_in_rate, fade_out_rate=fade_out_rate, seed=seed)
        self.particles: List[Particle] = []
        self._emit_accumulator: float = 0.0

    def _step_effect(self, dt: float, is_active: bool) -> None:
        # Emit flame plumes + ember sparks proportional to intensity
        if is_active and self.intensity > 0.05:
            emit_rate = 185.0 * self.intensity
            self._emit_accumulator += emit_rate * dt
            n_spawn = int(self._emit_accumulator)
            self._emit_accumulator -= n_spawn

            cx, cy = self.anchor_px
            vx_hand, vy_hand = self.velocity_px_per_sec
            spread = self.scale_px * 0.50

            for _ in range(min(n_spawn, 22)):
                is_spark = bool(self.rng.random() < 0.30)
                angle = float(self.rng.uniform(0.0, 2.0 * np.pi))
                radius = float(self.rng.uniform(0.0, spread))
                px = cx + np.cos(angle) * radius
                py = cy + np.sin(angle) * radius * 0.65

                if is_spark:
                    vx = float(self.rng.normal(0.0, 68.0)) + vx_hand * 0.25
                    vy = float(self.rng.uniform(-310.0, -145.0)) + vy_hand * 0.15
                    life = float(self.rng.uniform(0.55, 1.05))
                    size = float(self.rng.uniform(2.2, 4.8)) * (self.scale_px / 95.0)
                    kind = "spark"
                else:
                    vx = float(self.rng.normal(0.0, 38.0)) + vx_hand * 0.32
                    vy = float(self.rng.uniform(-245.0, -105.0)) + vy_hand * 0.18
                    life = float(self.rng.uniform(0.38, 0.72))
                    size = float(self.rng.uniform(10.0, 25.0)) * (self.scale_px / 95.0)
                    kind = "flame"

                self.particles.append(
                    Particle(
                        x=float(px),
                        y=float(py),
                        vx=vx,
                        vy=vy,
                        age=0.0,
                        lifetime=life,
                        size=max(2.0, size),
                        color_bgr=(40, 180, 255),
                        drag=0.955 if kind == "flame" else 0.975,
                        gravity=-185.0 if kind == "flame" else -95.0,
                        kind=kind,
                    )
                )

        # Advance and add gentle sinusoidal thermal flicker
        alive: List[Particle] = []
        for p in self.particles:
            p.vx += float(np.sin(self.elapsed * 14.0 + p.y * 0.04) * 110.0 * dt)
            p.step(dt)
            if p.alive:
                alive.append(p)
        self.particles = alive[-320:]

    def render(self, glow_canvas: np.ndarray, direct_frame: np.ndarray) -> None:
        del direct_frame
        cx, cy = int(round(self.anchor_px[0])), int(round(self.anchor_px[1]))

        # Pulsing incandescent fist core
        if self.intensity > 0.04:
            flicker = 0.88 + 0.12 * np.sin(self.elapsed * 23.0)
            core_r = max(10, int(self.scale_px * 0.54 * flicker))
            cv2.circle(
                glow_canvas,
                (cx, cy),
                int(core_r * 1.35),
                _scale_color((15, 70, 210), self.intensity * 0.55),
                -1,
                cv2.LINE_AA,
            )
            cv2.circle(
                glow_canvas,
                (cx, cy),
                int(core_r * 0.72),
                _scale_color((95, 220, 255), self.intensity * 0.82),
                -1,
                cv2.LINE_AA,
            )

        # Volumetric flames & embers
        for p in self.particles:
            prog = p.progress
            fade = (1.0 - prog) ** 1.35
            color = _scale_color(_fire_palette(prog), fade)
            px, py = int(round(p.x)), int(round(p.y))
            if p.kind == "spark":
                tail_x = int(round(p.x - p.vx * 0.025))
                tail_y = int(round(p.y - p.vy * 0.025))
                cv2.line(
                    glow_canvas,
                    (px, py),
                    (tail_x, tail_y),
                    color,
                    thickness=max(1, int(round(p.size * 0.6))),
                    lineType=cv2.LINE_AA,
                )
            else:
                rad = max(2, int(round(p.size * (1.0 - 0.55 * prog))))
                axes = (rad, max(2, int(rad * 1.45)))
                cv2.ellipse(glow_canvas, (px, py), axes, 0.0, 0.0, 360.0, color, -1, cv2.LINE_AA)

    @property
    def is_alive(self) -> bool:
        return self.intensity > 0.015 or len(self.particles) > 0


class HarmonyEffect(BaseEffect):
    """Blooming iridescent blossoms, harmonic rings, and sparkles for Peace Sign."""

    gesture = GestureType.PEACE_SIGN

    _PALETTE_BGR: Tuple[Tuple[int, int, int], ...] = (
        (215, 130, 255),  # Blossom pink-magenta
        (255, 190, 140),  # Soft periwinkle-sky
        (170, 245, 195),  # Luminous mint
        (145, 225, 255),  # Warm sunlit gold
        (240, 165, 215),  # Orchid violet
    )

    def __init__(
        self,
        fade_in_rate: float = 5.0,
        fade_out_rate: float = 2.4,
        seed: Optional[int] = None,
    ) -> None:
        super().__init__(fade_in_rate=fade_in_rate, fade_out_rate=fade_out_rate, seed=seed)
        self.particles: List[Particle] = []
        self._emit_accumulator: float = 0.0

    def _select_anchor(self, observation: HandObservation) -> Tuple[float, float]:
        # Anchor right between the extended index & middle fingertips
        p_idx = observation.landmarks_px[INDEX_TIP]
        p_mid = observation.landmarks_px[MIDDLE_TIP]
        return float(0.5 * (p_idx[0] + p_mid[0])), float(0.5 * (p_idx[1] + p_mid[1]))

    def _step_effect(self, dt: float, is_active: bool) -> None:
        if is_active and self.intensity > 0.05:
            emit_rate = 55.0 * self.intensity
            self._emit_accumulator += emit_rate * dt
            n_spawn = int(self._emit_accumulator)
            self._emit_accumulator -= n_spawn

            cx, cy = self.anchor_px
            for _ in range(min(n_spawn, 10)):
                theta = float(self.rng.uniform(0.0, 2.0 * np.pi))
                speed = float(self.rng.uniform(35.0, 115.0)) * (self.scale_px / 95.0)
                color = self._PALETTE_BGR[int(self.rng.integers(0, len(self._PALETTE_BGR)))]
                is_petal = bool(self.rng.random() < 0.48)
                self.particles.append(
                    Particle(
                        x=cx + float(np.cos(theta) * self.scale_px * 0.18),
                        y=cy + float(np.sin(theta) * self.scale_px * 0.18),
                        vx=float(np.cos(theta) * speed),
                        vy=float(np.sin(theta) * speed - 24.0),
                        age=0.0,
                        lifetime=float(self.rng.uniform(0.85, 1.55)),
                        size=float(self.rng.uniform(7.0, 13.0) if is_petal else self.rng.uniform(2.5, 5.5))
                        * (self.scale_px / 95.0),
                        color_bgr=color,
                        drag=0.975,
                        gravity=-16.0,
                        spin=float(self.rng.uniform(-3.0, 3.0)),
                        angle=float(self.rng.uniform(0.0, 360.0)),
                        kind="petal" if is_petal else "sparkle",
                    )
                )

        alive: List[Particle] = []
        for p in self.particles:
            # Gentle harmonic swirl
            p.vx += float(np.cos(self.elapsed * 3.5 + p.angle) * 28.0 * dt)
            p.step(dt)
            if p.alive:
                alive.append(p)
        self.particles = alive[-180:]

    def render(self, glow_canvas: np.ndarray, direct_frame: np.ndarray) -> None:
        del direct_frame
        cx, cy = int(round(self.anchor_px[0])), int(round(self.anchor_px[1]))

        if self.intensity > 0.04:
            # Expanding pastel harmonic waves
            for wave_idx in range(2):
                phase = (self.elapsed * 0.75 + wave_idx * 0.5) % 1.0
                r = int(self.scale_px * (0.30 + 1.15 * phase))
                wave_alpha = (1.0 - phase) * self.intensity * 0.65
                col = self._PALETTE_BGR[wave_idx % len(self._PALETTE_BGR)]
                cv2.circle(glow_canvas, (cx, cy), max(4, r), _scale_color(col, wave_alpha), 2, cv2.LINE_AA)

            # Blooming 5-petal centerpiece blossom
            bloom_r = self.scale_px * 0.36 * self.intensity
            for k in range(5):
                ang = self.elapsed * 0.9 + k * (2.0 * np.pi / 5.0)
                px = int(round(cx + np.cos(ang) * bloom_r * 0.72))
                py = int(round(cy + np.sin(ang) * bloom_r * 0.72))
                col = _scale_color(self._PALETTE_BGR[k % len(self._PALETTE_BGR)], self.intensity * 0.85)
                cv2.ellipse(
                    glow_canvas,
                    (px, py),
                    (max(3, int(bloom_r * 0.55)), max(2, int(bloom_r * 0.28))),
                    float(np.degrees(ang)),
                    0.0,
                    360.0,
                    col,
                    -1,
                    cv2.LINE_AA,
                )
            draw_star_flare(glow_canvas, (cx, cy), bloom_r * 0.65, (190, 245, 255), self.intensity * 0.9)

        # Drifting petals and luminous pollen sparkles
        for p in self.particles:
            prog = p.progress
            fade = float(np.sin(np.pi * (1.0 - prog))) if prog > 0.15 else prog / 0.15
            col = _scale_color(p.color_bgr, fade * 0.95)
            px, py = int(round(p.x)), int(round(p.y))
            if p.kind == "petal":
                axes = (max(3, int(p.size)), max(2, int(p.size * 0.48)))
                cv2.ellipse(
                    glow_canvas,
                    (px, py),
                    axes,
                    float(np.degrees(p.angle)),
                    0.0,
                    360.0,
                    col,
                    -1,
                    cv2.LINE_AA,
                )
            else:
                draw_star_flare(glow_canvas, (p.x, p.y), max(3.0, p.size * 1.4), col, fade)

    @property
    def is_alive(self) -> bool:
        return self.intensity > 0.015 or len(self.particles) > 0


class EnergyShieldEffect(BaseEffect):
    """Expanding rotating hexagonal energy barrier anchored to an Open Palm."""

    gesture = GestureType.OPEN_PALM

    def __init__(
        self,
        fade_in_rate: float = 5.5,
        fade_out_rate: float = 3.0,
        seed: Optional[int] = None,
    ) -> None:
        super().__init__(fade_in_rate=fade_in_rate, fade_out_rate=fade_out_rate, seed=seed)
        self.sparks: List[Particle] = []
        self._emit_accumulator: float = 0.0

    def _step_effect(self, dt: float, is_active: bool) -> None:
        if is_active and self.intensity > 0.1:
            self._emit_accumulator += 48.0 * self.intensity * dt
            n_spawn = int(self._emit_accumulator)
            self._emit_accumulator -= n_spawn
            cx, cy = self.anchor_px
            shield_r = self.scale_px * 1.55 * (0.55 + 0.45 * self.intensity)

            for _ in range(min(n_spawn, 8)):
                ang = float(self.rng.uniform(0.0, 2.0 * np.pi))
                tangential = float(self.rng.uniform(75.0, 145.0))
                self.sparks.append(
                    Particle(
                        x=cx + float(np.cos(ang) * shield_r),
                        y=cy + float(np.sin(ang) * shield_r),
                        vx=float(-np.sin(ang) * tangential + np.cos(ang) * 28.0),
                        vy=float(np.cos(ang) * tangential + np.sin(ang) * 28.0),
                        age=0.0,
                        lifetime=float(self.rng.uniform(0.25, 0.48)),
                        size=float(self.rng.uniform(2.0, 3.8)),
                        color_bgr=(255, 225, 95),
                        drag=0.94,
                        kind="spark",
                    )
                )

        alive: List[Particle] = []
        for s in self.sparks:
            s.step(dt)
            if s.alive:
                alive.append(s)
        self.sparks = alive[-120:]

    @staticmethod
    def _regular_polygon(
        cx: float,
        cy: float,
        radius: float,
        sides: int,
        angle_offset: float,
    ) -> np.ndarray:
        angles = np.linspace(0.0, 2.0 * np.pi, sides, endpoint=False) + angle_offset
        xs = cx + np.cos(angles) * radius
        ys = cy + np.sin(angles) * radius
        return np.stack([xs, ys], axis=-1).round().astype(np.int32)

    def render(self, glow_canvas: np.ndarray, direct_frame: np.ndarray) -> None:
        del direct_frame
        if self.intensity <= 0.02 and not self.sparks:
            return

        cx, cy = self.anchor_px
        icx, icy = int(round(cx)), int(round(cy))
        pulse = 1.0 + 0.035 * np.sin(self.elapsed * 7.5)
        outer_r = max(20.0, self.scale_px * 1.58 * (0.45 + 0.55 * self.intensity) * pulse)
        mid_r = outer_r * 0.76
        inner_r = outer_r * 0.42

        cyan_core = _scale_color((255, 225, 85), self.intensity)
        azure_ring = _scale_color((255, 165, 35), self.intensity * 0.88)
        soft_fill = _scale_color((210, 125, 20), self.intensity * 0.24)

        # Translucent energy disk field
        cv2.circle(glow_canvas, (icx, icy), int(outer_r), soft_fill, -1, cv2.LINE_AA)

        # Expanding kinetic ripple wave
        ripple_phase = (self.elapsed * 0.85) % 1.0
        ripple_r = int(inner_r + (outer_r - inner_r) * ripple_phase)
        ripple_col = _scale_color((255, 240, 150), self.intensity * (1.0 - ripple_phase) * 0.75)
        cv2.circle(glow_canvas, (icx, icy), max(4, ripple_r), ripple_col, 2, cv2.LINE_AA)

        # Concentric glowing barrier rings
        cv2.circle(glow_canvas, (icx, icy), int(outer_r), cyan_core, 3, cv2.LINE_AA)
        cv2.circle(glow_canvas, (icx, icy), int(outer_r * 0.92), azure_ring, 1, cv2.LINE_AA)
        cv2.circle(glow_canvas, (icx, icy), int(mid_r), azure_ring, 2, cv2.LINE_AA)
        cv2.circle(glow_canvas, (icx, icy), int(inner_r), cyan_core, 2, cv2.LINE_AA)

        # Counter-rotating sacred-geometry hexagons anchored to hand orientation
        rot_cw = self.orientation_rad + self.elapsed * 0.95
        rot_ccw = self.orientation_rad - self.elapsed * 0.70

        hex_outer = self._regular_polygon(cx, cy, outer_r * 0.90, 6, rot_cw)
        hex_mid = self._regular_polygon(cx, cy, mid_r, 6, rot_ccw + np.pi / 6.0)
        hex_inner = self._regular_polygon(cx, cy, inner_r, 6, rot_cw)
        cv2.polylines(glow_canvas, [hex_outer], True, cyan_core, 2, cv2.LINE_AA)
        cv2.polylines(glow_canvas, [hex_mid], True, azure_ring, 2, cv2.LINE_AA)
        cv2.polylines(glow_canvas, [hex_inner], True, cyan_core, 1, cv2.LINE_AA)

        # Radial lattice struts & glowing arc segments
        for i in range(6):
            p_in = tuple(hex_inner[i])
            p_out = tuple(hex_outer[i])
            cv2.line(glow_canvas, p_in, p_out, azure_ring, 1, cv2.LINE_AA)
            cv2.circle(glow_canvas, p_out, 4, _scale_color((255, 250, 210), self.intensity), -1, cv2.LINE_AA)

        for seg in range(4):
            start_deg = float(np.degrees(rot_ccw) + seg * 90.0)
            cv2.ellipse(
                glow_canvas,
                (icx, icy),
                (int(outer_r * 1.08), int(outer_r * 1.08)),
                0.0,
                start_deg,
                start_deg + 42.0,
                cyan_core,
                2,
                cv2.LINE_AA,
            )

        # Perimeter orbital sparks
        for s in self.sparks:
            fade = (1.0 - s.progress) ** 1.2
            p1 = (int(round(s.x)), int(round(s.y)))
            p2 = (int(round(s.x - s.vx * 0.03)), int(round(s.y - s.vy * 0.03)))
            cv2.line(glow_canvas, p1, p2, _scale_color(s.color_bgr, fade), 2, cv2.LINE_AA)

    @property
    def is_alive(self) -> bool:
        return self.intensity > 0.015 or len(self.sparks) > 0


class MagicTrailEffect(BaseEffect):
    """Luminous stardust comet ribbon anchored to the index fingertip for Pointing."""

    gesture = GestureType.POINTING

    def __init__(
        self,
        fade_in_rate: float = 7.0,
        fade_out_rate: float = 2.8,
        max_trail_points: int = 56,
        trail_lifetime: float = 1.05,
        seed: Optional[int] = None,
    ) -> None:
        super().__init__(fade_in_rate=fade_in_rate, fade_out_rate=fade_out_rate, seed=seed)
        self.trail_lifetime = float(trail_lifetime)
        self.trail: Deque[Tuple[float, float, float]] = deque(maxlen=max_trail_points)
        self.sparks: List[Particle] = []
        self._emit_accumulator: float = 0.0

    def _select_anchor(self, observation: HandObservation) -> Tuple[float, float]:
        return observation.landmark_px(INDEX_TIP)

    def _step_effect(self, dt: float, is_active: bool) -> None:
        if is_active and self.intensity > 0.08:
            cx, cy = self.anchor_px
            self.trail.append((cx, cy, self.elapsed))

            speed = float(np.hypot(*self.velocity_px_per_sec))
            emit_rate = (52.0 + min(speed * 0.16, 125.0)) * self.intensity
            self._emit_accumulator += emit_rate * dt
            n_spawn = int(self._emit_accumulator)
            self._emit_accumulator -= n_spawn

            palette = ((255, 225, 110), (255, 165, 220), (190, 250, 255), (150, 225, 255))
            for _ in range(min(n_spawn, 14)):
                ang = float(self.rng.uniform(0.0, 2.0 * np.pi))
                spd = float(self.rng.uniform(22.0, 95.0))
                self.sparks.append(
                    Particle(
                        x=cx + float(self.rng.normal(0.0, 4.0)),
                        y=cy + float(self.rng.normal(0.0, 4.0)),
                        vx=float(np.cos(ang) * spd - self.velocity_px_per_sec[0] * 0.08),
                        vy=float(np.sin(ang) * spd - self.velocity_px_per_sec[1] * 0.08),
                        age=0.0,
                        lifetime=float(self.rng.uniform(0.42, 0.88)),
                        size=float(self.rng.uniform(3.0, 6.8)),
                        color_bgr=palette[int(self.rng.integers(0, len(palette)))],
                        drag=0.955,
                        gravity=18.0,
                        kind="stardust",
                    )
                )

        # Expire old trail vertices smoothly
        while self.trail and (self.elapsed - self.trail[0][2]) > self.trail_lifetime:
            self.trail.popleft()

        alive: List[Particle] = []
        for s in self.sparks:
            s.step(dt)
            if s.alive:
                alive.append(s)
        self.sparks = alive[-180:]

    def render(self, glow_canvas: np.ndarray, direct_frame: np.ndarray) -> None:
        del direct_frame
        pts = list(self.trail)
        n = len(pts)

        # Tapered multi-color luminous comet ribbon
        for i in range(1, n):
            x0, y0, t0 = pts[i - 1]
            x1, y1, t1 = pts[i]
            age = max(0.0, self.elapsed - t1)
            life_frac = float(np.clip(1.0 - age / self.trail_lifetime, 0.0, 1.0))
            pos_frac = i / max(n - 1, 1)
            strength = life_frac * (0.25 + 0.75 * pos_frac)

            # Color gradient from violet tail -> cyan-white tip
            b = 255
            g = int(120 + 130 * pos_frac)
            r = int(245 * (1.0 - 0.55 * pos_frac) + 120 * pos_frac)
            outer_col = _scale_color((b, g, r), strength * 0.85)
            core_col = _scale_color((255, 250, 230), strength)

            thickness = max(2, int(round(12.0 * strength * (self.scale_px / 95.0))))
            p0 = (int(round(x0)), int(round(y0)))
            p1 = (int(round(x1)), int(round(y1)))
            cv2.line(glow_canvas, p0, p1, outer_col, thickness=thickness, lineType=cv2.LINE_AA)
            cv2.line(
                glow_canvas,
                p0,
                p1,
                core_col,
                thickness=max(1, thickness // 3),
                lineType=cv2.LINE_AA,
            )

        # Stardust sparks
        for s in self.sparks:
            fade = (1.0 - s.progress) ** 1.25
            draw_star_flare(glow_canvas, (s.x, s.y), s.size * (1.2 - 0.5 * s.progress), s.color_bgr, fade)

        # Glowing star tip anchored directly to the fingertip
        if self.intensity > 0.04:
            flare_r = self.scale_px * 0.34 * (0.85 + 0.15 * np.sin(self.elapsed * 18.0))
            draw_star_flare(glow_canvas, self.anchor_px, flare_r, (255, 215, 110), self.intensity)

    @property
    def is_alive(self) -> bool:
        return self.intensity > 0.015 or len(self.trail) > 1 or len(self.sparks) > 0
