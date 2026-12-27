"""Geometric feature engineering from 21 3D hand landmarks.

Converts raw MediaPipe landmarks into a translation-, scale-, and
handedness-normalized 90-dimensional feature vector combining:
- 60 wrist-centered, palm-scale-normalized 3D coordinates (landmarks 1..20)
- 15 finger joint interior angles (normalized to [0, 1])
- 5 normalized fingertip-to-wrist distances
- 5 fingertip extension ratios (||tip - wrist|| / ||pip - wrist||)
- 4 adjacent fingertip spread distances
- 1 thumb-to-index-MCP proximity ratio
"""

from __future__ import annotations

from typing import Dict, List, Tuple, Union

import numpy as np

from ember.gestures import HandObservation
from ember.tracking.landmarks import (
    FINGER_CHAINS,
    FINGERTIP_INDICES,
    INDEX_MCP,
    INDEX_PIP,
    INDEX_TIP,
    LANDMARK_NAMES,
    MIDDLE_PIP,
    MIDDLE_TIP,
    PINKY_PIP,
    PINKY_TIP,
    RING_PIP,
    RING_TIP,
    THUMB_IP,
    THUMB_MCP,
    THUMB_TIP,
    WRIST,
    compute_palm_scale,
    joint_angle_degrees,
)

_ADJACENT_TIP_PAIRS: Tuple[Tuple[str, int, int], ...] = (
    ("spread_thumb_index", THUMB_TIP, INDEX_TIP),
    ("spread_index_middle", INDEX_TIP, MIDDLE_TIP),
    ("spread_middle_ring", MIDDLE_TIP, RING_TIP),
    ("spread_ring_pinky", RING_TIP, PINKY_TIP),
)

_FINGER_EXTENSION_REFS: Tuple[Tuple[str, int, int], ...] = (
    ("thumb", THUMB_TIP, THUMB_MCP),
    ("index", INDEX_TIP, INDEX_PIP),
    ("middle", MIDDLE_TIP, MIDDLE_PIP),
    ("ring", RING_TIP, RING_PIP),
    ("pinky", PINKY_TIP, PINKY_PIP),
)


class HandFeatureExtractor:
    """Extract invariant geometric features from 21 3D hand landmarks."""

    def __init__(self, mirror_left: bool = True) -> None:
        self.mirror_left = mirror_left
        self._feature_names = self._build_feature_names()

    @staticmethod
    def _build_feature_names() -> List[str]:
        names: List[str] = []
        for idx in range(1, 21):
            lm_name = LANDMARK_NAMES[idx]
            names.extend((f"norm_{lm_name}_x", f"norm_{lm_name}_y", f"norm_{lm_name}_z"))
        for finger in ("thumb", "index", "middle", "ring", "pinky"):
            names.extend(
                (f"angle_{finger}_base", f"angle_{finger}_mid", f"angle_{finger}_distal")
            )
        for finger in ("thumb", "index", "middle", "ring", "pinky"):
            names.append(f"tip_wrist_dist_{finger}")
        for finger, _, _ in _FINGER_EXTENSION_REFS:
            names.append(f"tip_ext_ratio_{finger}")
        for pair_name, _, _ in _ADJACENT_TIP_PAIRS:
            names.append(pair_name)
        names.append("thumb_tip_to_index_mcp")
        return names

    @property
    def feature_names(self) -> List[str]:
        """Return ordered feature names matching ``extract(...)`` output."""
        return list(self._feature_names)

    @property
    def num_features(self) -> int:
        """Dimensionality of the engineered feature vector."""
        return len(self._feature_names)

    def normalize_landmarks(
        self,
        landmarks: np.ndarray,
        handedness: str = "Right",
    ) -> np.ndarray:
        """Translate wrist to origin, scale by palm length, and optionally mirror left hand."""
        pts = np.asarray(landmarks, dtype=np.float32).reshape(21, 3).copy()
        pts -= pts[WRIST]
        scale = compute_palm_scale(pts)
        pts /= scale
        if self.mirror_left and handedness.lower() == "left":
            pts[:, 0] = -pts[:, 0]
        return pts

    def extract(
        self,
        source: Union[HandObservation, np.ndarray],
        handedness: str = "Right",
    ) -> np.ndarray:
        """Compute the 90-dimensional geometric feature vector."""
        if isinstance(source, HandObservation):
            raw_lms = source.landmarks_norm
            hand_label = source.handedness
        else:
            raw_lms = source
            hand_label = handedness

        norm = self.normalize_landmarks(raw_lms, handedness=hand_label)

        # 1. Normalized 3D relative coordinates (landmarks 1..20 -> 60 features)
        rel_coords = norm[1:].reshape(-1)

        # 2. Finger interior joint angles normalized to [0, 1] (15 features)
        angle_feats: List[float] = []
        for finger in ("thumb", "index", "middle", "ring", "pinky"):
            c0, c1, c2, c3, c4 = FINGER_CHAINS[finger]
            angle_feats.append(joint_angle_degrees(norm[c0], norm[c1], norm[c2]) / 180.0)
            angle_feats.append(joint_angle_degrees(norm[c1], norm[c2], norm[c3]) / 180.0)
            angle_feats.append(joint_angle_degrees(norm[c2], norm[c3], norm[c4]) / 180.0)

        # 3. Fingertip-to-wrist distances (5 features)
        tip_dists = [float(np.linalg.norm(norm[tip])) for tip in FINGERTIP_INDICES]

        # 4. Fingertip extension ratios relative to PIP/MCP joints (5 features)
        ext_ratios: List[float] = []
        for _, tip_idx, ref_idx in _FINGER_EXTENSION_REFS:
            tip_d = float(np.linalg.norm(norm[tip_idx]))
            ref_d = max(float(np.linalg.norm(norm[ref_idx])), 1e-4)
            ext_ratios.append(tip_d / ref_d)

        # 5. Adjacent fingertip spread distances (4 features)
        spreads = [
            float(np.linalg.norm(norm[a] - norm[b])) for _, a, b in _ADJACENT_TIP_PAIRS
        ]

        # 6. Thumb tip to index MCP distance (1 feature)
        thumb_to_index_mcp = float(np.linalg.norm(norm[THUMB_TIP] - norm[INDEX_MCP]))

        return np.concatenate(
            [
                rel_coords,
                np.asarray(angle_feats, dtype=np.float32),
                np.asarray(tip_dists, dtype=np.float32),
                np.asarray(ext_ratios, dtype=np.float32),
                np.asarray(spreads, dtype=np.float32),
                np.asarray([thumb_to_index_mcp], dtype=np.float32),
            ]
        ).astype(np.float32)

    def extract_named(
        self,
        source: Union[HandObservation, np.ndarray],
        handedness: str = "Right",
    ) -> Dict[str, float]:
        """Return features as an ordered dictionary for inspection or Pandas export."""
        vec = self.extract(source, handedness=handedness)
        return {name: float(val) for name, val in zip(self._feature_names, vec)}

    def compute_finger_extensions(
        self,
        source: Union[HandObservation, np.ndarray],
        handedness: str = "Right",
    ) -> Dict[str, float]:
        """Compute interpretable ``[0, 1]`` extension scores per finger.

        ``0.0`` corresponds to a tightly curled finger; ``1.0`` corresponds to a
        fully extended finger. Used by the rule-based baseline classifier and
        diagnostics HUD.
        """
        if isinstance(source, HandObservation):
            norm = self.normalize_landmarks(source.landmarks_norm, source.handedness)
        else:
            norm = self.normalize_landmarks(source, handedness)

        scores: Dict[str, float] = {}
        # Thumb: combine IP angle and distance from thumb tip to index MCP
        thumb_ip_angle = joint_angle_degrees(norm[THUMB_MCP], norm[THUMB_IP], norm[THUMB_TIP])
        thumb_mcp_angle = joint_angle_degrees(norm[WRIST], norm[THUMB_MCP], norm[THUMB_IP])
        thumb_abduction = float(np.linalg.norm(norm[THUMB_TIP] - norm[INDEX_MCP]))
        thumb_angle_score = np.clip(((thumb_ip_angle + thumb_mcp_angle) * 0.5 - 115.0) / 55.0, 0.0, 1.0)
        thumb_dist_score = np.clip((thumb_abduction - 0.35) / 0.48, 0.0, 1.0)
        scores["thumb"] = float(0.45 * thumb_angle_score + 0.55 * thumb_dist_score)

        # Four fingers: combine PIP+DIP angles and tip-vs-PIP radial extension
        finger_specs = (
            ("index", INDEX_TIP, INDEX_PIP),
            ("middle", MIDDLE_TIP, MIDDLE_PIP),
            ("ring", RING_TIP, RING_PIP),
            ("pinky", PINKY_TIP, PINKY_PIP),
        )
        for name, tip_idx, pip_idx in finger_specs:
            _, mcp, pip, dip, tip = FINGER_CHAINS[name]
            pip_angle = joint_angle_degrees(norm[mcp], norm[pip], norm[dip])
            dip_angle = joint_angle_degrees(norm[pip], norm[dip], norm[tip])
            mean_angle = 0.5 * (pip_angle + dip_angle)
            angle_score = np.clip((mean_angle - 85.0) / 85.0, 0.0, 1.0)

            tip_dist = float(np.linalg.norm(norm[tip_idx]))
            pip_dist = max(float(np.linalg.norm(norm[pip_idx])), 1e-4)
            ratio = tip_dist / pip_dist
            ratio_score = np.clip((ratio - 0.85) / 0.55, 0.0, 1.0)
            scores[name] = float(0.6 * angle_score + 0.4 * ratio_score)

        return scores
