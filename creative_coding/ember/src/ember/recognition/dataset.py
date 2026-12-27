"""Synthetic 3D hand landmark generator, CSV dataset I/O, and webcam recorder."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
import pandas as pd

from ember.gestures import CORE_GESTURES, GestureType
from ember.tracking.hand_tracker import HandTracker
from ember.tracking.landmarks import draw_hand_skeleton


def _rotation_matrix_3d(rx: float, ry: float, rz: float) -> np.ndarray:
    cx, sx = np.cos(rx), np.sin(rx)
    cy, sy = np.cos(ry), np.sin(ry)
    cz, sz = np.cos(rz), np.sin(rz)

    Rx = np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]], dtype=np.float32)
    Ry = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=np.float32)
    Rz = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]], dtype=np.float32)
    return Rz @ Ry @ Rx


def _build_finger_chain(
    mcp: np.ndarray,
    direction_xy: np.ndarray,
    lengths: Tuple[float, float, float],
    curl: float,
    spread_shift: float = 0.0,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Generate (PIP, DIP, TIP) 3D positions from an MCP joint and curl factor in [0, 1].

    ``curl = 0.0`` produces a straight extended finger pointing along ``direction_xy``;
    ``curl = 1.0`` curls the finger tightly inward toward the palm in (+y, -z) space.
    """
    base_dir = direction_xy / (np.linalg.norm(direction_xy) + 1e-8)
    # Apply slight lateral spread in XY
    perp = np.array([-base_dir[1], base_dir[0]], dtype=np.float32)
    d2 = base_dir + spread_shift * perp
    d2 /= np.linalg.norm(d2) + 1e-8

    # Progressive joint flexion angles as finger curls toward camera/palm
    a1 = curl * np.deg2rad(78.0)
    a2 = curl * np.deg2rad(165.0)
    a3 = curl * np.deg2rad(235.0)

    def step(angle: float, seg_len: float) -> np.ndarray:
        in_plane = np.cos(angle)
        out_z = -np.sin(angle)
        return np.array([d2[0] * in_plane, d2[1] * in_plane, out_z], dtype=np.float32) * seg_len

    pip = mcp + step(a1, lengths[0])
    dip = pip + step(a2, lengths[1])
    tip = dip + step(a3, lengths[2])
    return pip, dip, tip


def synthesize_hand_landmarks(
    gesture: GestureType,
    rng: Optional[np.random.Generator] = None,
    handedness: str = "Right",
    center_norm: Tuple[float, float] = (0.5, 0.58),
    palm_scale: float = 0.16,
    roll_rad: float = 0.0,
    pitch_rad: float = 0.0,
    yaw_rad: float = 0.0,
    noise_std: float = 0.004,
) -> np.ndarray:
    """Synthesize realistic MediaPipe-format ``(21, 3)`` normalized hand landmarks.

    Produces anatomically coherent hand skeletons with configurable pose,
    camera perspective jitter, and landmark noise for reproducible training,
    automated tests, and headless VFX demos.
    """
    gen = rng if rng is not None else np.random.default_rng()

    # Base canonical palm in local hand coordinates (wrist at origin, fingers pointing -y)
    pts = np.zeros((21, 3), dtype=np.float32)
    pts[0] = [0.0, 0.0, 0.0]  # Wrist

    # MCP anchors (palm scale ~= 1.0 from wrist to middle MCP)
    pts[1] = [-0.28, -0.22, -0.05]  # Thumb CMC
    pts[2] = [-0.50, -0.46, -0.08]  # Thumb MCP
    pts[5] = [-0.34, -0.96, -0.02]  # Index MCP
    pts[9] = [-0.04, -1.00, 0.00]  # Middle MCP
    pts[13] = [0.24, -0.94, 0.02]  # Ring MCP
    pts[17] = [0.49, -0.82, 0.05]  # Pinky MCP

    # Subtle anatomical proportion variation
    prop_scale = gen.uniform(0.93, 1.07, size=5)

    # Default curl profiles per gesture: (thumb_curl, index_curl, middle_curl, ring_curl, pinky_curl)
    if gesture == GestureType.CLOSED_FIST:
        curls = (0.88, 0.96, 0.98, 0.98, 0.96)
        spreads = (0.0, -0.02, 0.0, 0.02, 0.04)
        thumb_dir = np.array([0.45, -0.45, -0.22], dtype=np.float32)
    elif gesture == GestureType.PEACE_SIGN:
        curls = (0.78, 0.04, 0.05, 0.95, 0.96)
        spreads = (0.0, -0.22, 0.19, 0.04, 0.06)
        thumb_dir = np.array([0.38, -0.48, -0.20], dtype=np.float32)
    elif gesture == GestureType.OPEN_PALM:
        curls = (0.05, 0.04, 0.04, 0.05, 0.06)
        spreads = (0.0, -0.18, -0.02, 0.14, 0.28)
        thumb_dir = np.array([-0.80, -0.58, -0.05], dtype=np.float32)
    elif gesture == GestureType.POINTING:
        curls = (0.76, 0.03, 0.95, 0.97, 0.96)
        spreads = (0.0, -0.04, 0.02, 0.04, 0.06)
        thumb_dir = np.array([0.35, -0.45, -0.20], dtype=np.float32)
    elif gesture == GestureType.PINCHING:
        curls = (0.40, 0.56, 0.10, 0.12, 0.14)
        spreads = (0.0, 0.08, 0.06, 0.14, 0.24)
        thumb_dir = np.array([0.12, -0.82, -0.18], dtype=np.float32)
    elif gesture == GestureType.THUMBS_UP:
        curls = (0.04, 0.96, 0.98, 0.98, 0.96)
        spreads = (0.0, 0.0, 0.0, 0.0, 0.0)
        thumb_dir = np.array([-0.32, -0.95, -0.04], dtype=np.float32)
    else:
        curls = (0.45, 0.45, 0.45, 0.45, 0.45)
        spreads = (0.0, 0.0, 0.0, 0.0, 0.0)
        thumb_dir = np.array([-0.4, -0.6, -0.1], dtype=np.float32)

    jitter = gen.normal(0.0, 0.045, size=5)
    c_thumb, c_idx, c_mid, c_ring, c_pinky = np.clip(np.array(curls) + jitter, 0.0, 1.0)

    # Thumb IP & TIP
    t_dir = thumb_dir / (np.linalg.norm(thumb_dir) + 1e-8)
    t_len1 = 0.34 * prop_scale[0]
    t_len2 = 0.29 * prop_scale[0]
    if gesture == GestureType.CLOSED_FIST:
        pts[3] = pts[2] + np.array([0.30, -0.24, -0.18], dtype=np.float32) * prop_scale[0]
        pts[4] = pts[3] + np.array([0.32, 0.02, -0.12], dtype=np.float32) * prop_scale[0]
    elif gesture in (GestureType.PEACE_SIGN, GestureType.POINTING):
        pts[3] = pts[2] + np.array([0.28, -0.24, -0.18], dtype=np.float32) * prop_scale[0]
        pts[4] = pts[3] + np.array([0.28, -0.10, -0.14], dtype=np.float32) * prop_scale[0]
    else:
        bend = c_thumb * 0.35
        pts[3] = pts[2] + t_dir * t_len1
        tip_dir = t_dir + np.array([bend, 0.08 * bend, -0.25 * bend], dtype=np.float32)
        tip_dir /= np.linalg.norm(tip_dir) + 1e-8
        pts[4] = pts[3] + tip_dir * t_len2

    # Index, Middle, Ring, Pinky
    finger_defs = [
        (5, np.array([-0.14, -0.99], dtype=np.float32), (0.38, 0.27, 0.22), c_idx, spreads[1], prop_scale[1]),
        (9, np.array([-0.02, -1.00], dtype=np.float32), (0.42, 0.30, 0.24), c_mid, spreads[2], prop_scale[2]),
        (13, np.array([0.11, -0.99], dtype=np.float32), (0.39, 0.28, 0.22), c_ring, spreads[3], prop_scale[3]),
        (17, np.array([0.24, -0.97], dtype=np.float32), (0.32, 0.22, 0.19), c_pinky, spreads[4], prop_scale[4]),
    ]
    for mcp_idx, dir_xy, base_lens, curl, spread, p_scale in finger_defs:
        lens = (base_lens[0] * p_scale, base_lens[1] * p_scale, base_lens[2] * p_scale)
        pip, dip, tip = _build_finger_chain(
            pts[mcp_idx], dir_xy, lens, float(curl), spread_shift=float(spread)
        )
        pts[mcp_idx + 1] = pip
        pts[mcp_idx + 2] = dip
        pts[mcp_idx + 3] = tip

    # For pinching, bring thumb tip and index tip into close contact
    if gesture == GestureType.PINCHING:
        meet = 0.5 * (pts[4] + pts[8])
        pts[4] = meet + np.array([-0.03, 0.02, 0.0], dtype=np.float32)
        pts[8] = meet + np.array([0.03, -0.02, 0.0], dtype=np.float32)

    # Mirror for Left hand before global 3D pose transform
    if handedness.lower() == "left":
        pts[:, 0] = -pts[:, 0]

    # 3D pose rotation + scale + translation into normalized image space
    rot = _rotation_matrix_3d(pitch_rad, yaw_rad, roll_rad)
    pts = (pts @ rot.T) * float(palm_scale)
    pts[:, 0] += float(center_norm[0])
    pts[:, 1] += float(center_norm[1])

    if noise_std > 0.0:
        pts += gen.normal(0.0, noise_std, size=pts.shape).astype(np.float32)

    return pts.astype(np.float32)


def generate_synthetic_dataset(
    samples_per_class: int = 350,
    gestures: Sequence[GestureType] = CORE_GESTURES,
    seed: int = 42,
) -> Tuple[List[np.ndarray], List[str], List[str]]:
    """Generate a balanced synthetic gesture dataset with realistic pose diversity."""
    rng = np.random.default_rng(seed)
    landmarks_list: List[np.ndarray] = []
    handedness_list: List[str] = []
    labels: List[str] = []

    for gesture in gestures:
        for _ in range(samples_per_class):
            handedness = "Right" if rng.random() >= 0.5 else "Left"
            cx = float(rng.uniform(0.22, 0.78))
            cy = float(rng.uniform(0.32, 0.78))
            scale = float(rng.uniform(0.11, 0.24))
            roll = float(rng.uniform(-0.48, 0.48))
            pitch = float(rng.uniform(-0.32, 0.32))
            yaw = float(rng.uniform(-0.38, 0.38))
            noise = float(rng.uniform(0.002, 0.008))

            lms = synthesize_hand_landmarks(
                gesture=gesture,
                rng=rng,
                handedness=handedness,
                center_norm=(cx, cy),
                palm_scale=scale,
                roll_rad=roll,
                pitch_rad=pitch,
                yaw_rad=yaw,
                noise_std=noise,
            )
            landmarks_list.append(lms)
            handedness_list.append(handedness)
            labels.append(gesture.value)

    return landmarks_list, handedness_list, labels


def save_dataset_csv(
    path: Path | str,
    landmarks_list: Sequence[np.ndarray],
    handedness_list: Sequence[str],
    labels: Sequence[str],
) -> Path:
    """Save raw 21-landmark gesture samples to a clean Pandas CSV file."""
    rows: List[Dict[str, object]] = []
    for lms, handedness, label in zip(landmarks_list, handedness_list, labels):
        arr = np.asarray(lms, dtype=np.float32).reshape(21, 3)
        row: Dict[str, object] = {"label": str(label), "handedness": str(handedness)}
        for idx in range(21):
            row[f"x{idx}"] = float(arr[idx, 0])
            row[f"y{idx}"] = float(arr[idx, 1])
            row[f"z{idx}"] = float(arr[idx, 2])
        rows.append(row)

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(target, index=False)
    return target


def load_dataset_csv(path: Path | str) -> Tuple[List[np.ndarray], List[str], List[str]]:
    """Load raw 21-landmark gesture samples from a CSV file."""
    df = pd.read_csv(Path(path))
    landmarks_list: List[np.ndarray] = []
    handedness_list = df["handedness"].astype(str).tolist()
    labels = df["label"].astype(str).tolist()

    coord_cols: List[str] = []
    for idx in range(21):
        coord_cols.extend((f"x{idx}", f"y{idx}", f"z{idx}"))

    coords = df[coord_cols].to_numpy(dtype=np.float32)
    for row in coords:
        landmarks_list.append(row.reshape(21, 3))

    return landmarks_list, handedness_list, labels


def collect_webcam_dataset(
    output_csv: Path | str = Path("data/collected/gestures.csv"),
    camera_index: int = 0,
    mirror: bool = True,
) -> Path:
    """Interactive webcam recorder to capture labeled real-hand training examples.

    Hotkeys:
        1: Record sample as ``closed_fist``
        2: Record sample as ``peace_sign``
        3: Record sample as ``open_palm``
        4: Record sample as ``pointing``
        c: Toggle continuous capture mode for the currently selected label
        s: Save dataset to CSV
        q / ESC: Save and quit
    """
    hotkey_map: Dict[int, GestureType] = {
        ord("1"): GestureType.CLOSED_FIST,
        ord("2"): GestureType.PEACE_SIGN,
        ord("3"): GestureType.OPEN_PALM,
        ord("4"): GestureType.POINTING,
    }

    cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open webcam at index {camera_index}.")

    landmarks_list: List[np.ndarray] = []
    handedness_list: List[str] = []
    labels: List[str] = []
    counts: Dict[str, int] = {g.value: 0 for g in CORE_GESTURES}
    active_label: GestureType = GestureType.CLOSED_FIST
    continuous = False

    with HandTracker(max_num_hands=1) as tracker:
        try:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                if mirror:
                    frame = cv2.flip(frame, 1)

                observations = tracker.process(frame)
                if observations:
                    obs = observations[0]
                    draw_hand_skeleton(frame, obs)
                    if continuous:
                        landmarks_list.append(obs.landmarks_norm.copy())
                        handedness_list.append(obs.handedness)
                        labels.append(active_label.value)
                        counts[active_label.value] += 1

                # Overlay collector instructions
                cv2.rectangle(frame, (12, 12), (470, 165), (18, 20, 28), -1)
                cv2.putText(
                    frame,
                    f"EMBER Dataset Collector | Target: {active_label.value} ({'AUTO' if continuous else 'MANUAL'})",
                    (22, 38),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    (255, 220, 120),
                    1,
                    cv2.LINE_AA,
                )
                cv2.putText(
                    frame,
                    "[1] Fist  [2] Peace  [3] Palm  [4] Point  [SPACE] Snap",
                    (22, 68),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.50,
                    (225, 230, 240),
                    1,
                    cv2.LINE_AA,
                )
                cv2.putText(
                    frame,
                    "[C] Toggle Auto-Capture   [S] Save   [Q] Save & Quit",
                    (22, 95),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.50,
                    (200, 210, 225),
                    1,
                    cv2.LINE_AA,
                )
                summary = "  ".join(f"{k}: {v}" for k, v in counts.items())
                cv2.putText(
                    frame,
                    summary,
                    (22, 132),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.46,
                    (130, 240, 190),
                    1,
                    cv2.LINE_AA,
                )

                cv2.imshow("EMBER — Gesture Dataset Collector", frame)
                key = cv2.waitKey(1) & 0xFF
                if key in hotkey_map:
                    active_label = hotkey_map[key]
                elif key == ord(" ") and observations:
                    obs = observations[0]
                    landmarks_list.append(obs.landmarks_norm.copy())
                    handedness_list.append(obs.handedness)
                    labels.append(active_label.value)
                    counts[active_label.value] += 1
                elif key in (ord("c"), ord("C")):
                    continuous = not continuous
                elif key in (ord("s"), ord("S")) and landmarks_list:
                    save_dataset_csv(output_csv, landmarks_list, handedness_list, labels)
                elif key in (ord("q"), ord("Q"), 27):
                    break
        finally:
            cap.release()
            cv2.destroyAllWindows()

    if not landmarks_list:
        raise RuntimeError("No gesture samples were recorded before exiting.")
    return save_dataset_csv(output_csv, landmarks_list, handedness_list, labels)
