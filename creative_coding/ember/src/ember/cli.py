"""Command-line interface for Project EMBER.

Subcommands:
    ember run      Launch the live webcam interactive AR experience.
    ember collect  Record a labeled webcam hand-gesture dataset to CSV.
    ember train    Train & benchmark Rule-Based vs Random Forest, SVM, and MLP.
    ember demo     Render a headless VFX storyboard PNG and animated GIF reel.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

from ember.config import GESTURE_CATALOG, EmberConfig
from ember.gestures import CORE_GESTURES, GestureType
from ember.pipeline import EmberPipeline
from ember.recognition.dataset import (
    collect_webcam_dataset,
    generate_synthetic_dataset,
    load_dataset_csv,
    synthesize_hand_landmarks,
)
from ember.recognition.ml_classifier import (
    BenchmarkOutput,
    MLGestureClassifier,
    benchmark_classifiers,
)
from ember.recognition.rule_based import RuleBasedGestureClassifier
from ember.tracking.hand_tracker import observation_from_landmarks


def _create_stage_background(width: int, height: int) -> np.ndarray:
    """Create a dark theatrical Imagineering studio backdrop for headless demos."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    cx, cy = width * 0.5, height * 0.48
    dist = np.sqrt(((xx - cx) / (width * 0.65)) ** 2 + ((yy - cy) / (height * 0.65)) ** 2)
    vignette = np.clip(1.0 - 0.72 * dist, 0.15, 1.0)

    bg = np.zeros((height, width, 3), dtype=np.float32)
    bg[:, :, 0] = 32.0 * vignette  # Deep twilight navy (B)
    bg[:, :, 1] = 20.0 * vignette  # (G)
    bg[:, :, 2] = 16.0 * vignette  # (R)

    # Subtle perspective floor grid lines for spatial depth
    horizon = int(height * 0.72)
    img = bg.astype(np.uint8)
    for row_y in range(horizon, height, 22):
        cv2.line(img, (0, row_y), (width, row_y), (34, 28, 28), 1, cv2.LINE_AA)
    return img


def _render_gesture_sequence(
    gesture: GestureType,
    width: int = 560,
    height: int = 380,
    n_frames: int = 36,
    fps: float = 24.0,
    seed: int = 42,
) -> List[np.ndarray]:
    """Render an animated sequence of frames for a single gesture + VFX effect."""
    rng = np.random.default_rng(seed)
    config = EmberConfig(
        enter_frames=1,
        exit_frames=4,
        draw_landmarks=True,
        draw_hud=False,
        effect_fade_in_rate=7.5,
        effect_fade_out_rate=3.0,
    )
    pipeline = EmberPipeline(config=config, lazy_tracker=True)
    base_bg = _create_stage_background(width, height)
    frames: List[np.ndarray] = []

    prev_palm: Optional[Tuple[float, float]] = None
    dt = 1.0 / fps
    meta = GESTURE_CATALOG[gesture]

    for i in range(n_frames):
        t = i * dt
        phase = 2.0 * np.pi * (i / n_frames)
        if gesture == GestureType.POINTING:
            # Sweeping figure-8 arc to showcase the Magic Trail comet ribbon
            cx = 0.50 + 0.22 * np.sin(phase)
            cy = 0.56 + 0.12 * np.sin(2.0 * phase)
            roll = 0.14 * np.cos(phase)
        elif gesture == GestureType.CLOSED_FIST:
            # Gentle hovering arc so fire plume trails naturally
            cx = 0.50 + 0.10 * np.sin(phase)
            cy = 0.62 + 0.04 * np.cos(phase)
            roll = 0.08 * np.sin(phase)
        elif gesture == GestureType.OPEN_PALM:
            cx = 0.50 + 0.04 * np.sin(phase)
            cy = 0.58 + 0.03 * np.cos(phase)
            roll = 0.10 * np.sin(phase)
        else:
            cx = 0.50 + 0.06 * np.sin(phase)
            cy = 0.62 + 0.04 * np.cos(phase)
            roll = 0.08 * np.cos(phase)

        lms = synthesize_hand_landmarks(
            gesture=gesture,
            rng=np.random.default_rng(seed + 100),  # Stable anatomy across frames
            handedness="Right",
            center_norm=(float(cx), float(cy)),
            palm_scale=0.175,
            roll_rad=float(roll),
            pitch_rad=0.04 * float(np.sin(phase)),
            yaw_rad=0.05 * float(np.cos(phase)),
            noise_std=0.0,
        )
        # Tiny natural hand micro-motion
        lms += rng.normal(0.0, 0.0005, size=lms.shape).astype(np.float32)

        obs = observation_from_landmarks(
            landmarks_norm=lms,
            frame_width=width,
            frame_height=height,
            handedness="Right",
            hand_id="Right",
            timestamp=t,
        )
        if prev_palm is not None:
            obs.velocity_px_per_sec = (
                (obs.palm_center_px[0] - prev_palm[0]) / dt,
                (obs.palm_center_px[1] - prev_palm[1]) / dt,
            )
        prev_palm = obs.palm_center_px

        res = pipeline.process_observations(base_bg, [obs], timestamp=t)
        frame = res.frame_bgr

        # Clean panel title badge
        overlay = frame.copy()
        cv2.rectangle(overlay, (14, 14), (width - 14, 58), (12, 14, 22), -1)
        cv2.addWeighted(overlay, 0.72, frame, 0.28, 0.0, dst=frame)
        cv2.putText(
            frame,
            f"{meta.display_name.upper()}  //  {meta.effect_name.upper()}",
            (26, 43),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.62,
            meta.accent_bgr,
            2,
            cv2.LINE_AA,
        )
        frames.append(frame)

    return frames


def generate_demo_assets(
    showcase_path: Path = Path("docs/ember_vfx_showcase.png"),
    reel_path: Path = Path("docs/ember_vfx_reel.gif"),
    n_frames: int = 40,
) -> Tuple[Path, Path]:
    """Generate a 2x2 static storyboard PNG and animated 2x2 showcase GIF."""
    sequences = [
        _render_gesture_sequence(g, width=520, height=360, n_frames=n_frames, fps=20.0, seed=42 + idx)
        for idx, g in enumerate(CORE_GESTURES)
    ]

    grid_frames_bgr: List[np.ndarray] = []
    for f_idx in range(n_frames):
        top = np.hstack([sequences[0][f_idx], sequences[1][f_idx]])
        bottom = np.hstack([sequences[2][f_idx], sequences[3][f_idx]])
        grid = np.vstack([top, bottom])
        # Subtle divider lines
        h, w = grid.shape[:2]
        cv2.line(grid, (w // 2, 0), (w // 2, h), (52, 58, 74), 2)
        cv2.line(grid, (0, h // 2), (w, h // 2), (52, 58, 74), 2)
        grid_frames_bgr.append(grid)

    showcase_path.parent.mkdir(parents=True, exist_ok=True)
    reel_path.parent.mkdir(parents=True, exist_ok=True)

    # Save peak-action frame (around 72% through sequence when trails & particles are rich)
    peak_idx = int(n_frames * 0.72)
    cv2.imwrite(str(showcase_path), grid_frames_bgr[peak_idx])

    # Save looping GIF reel (skip first 8 warmup frames so effects start already glowing)
    pil_frames = [
        Image.fromarray(cv2.cvtColor(f, cv2.COLOR_BGR2RGB)).resize((760, 526), Image.Resampling.LANCZOS)
        for f in grid_frames_bgr[8:]
    ]
    pil_frames[0].save(
        str(reel_path),
        save_all=True,
        append_images=pil_frames[1:],
        duration=65,
        loop=0,
        optimize=True,
    )
    return showcase_path, reel_path


def save_benchmark_plot(benchmark: BenchmarkOutput, output_path: Path) -> Path:
    """Create a publication-style portfolio plot of accuracy, latency, and confusion matrix."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    df = benchmark.metrics_df.copy()
    cm_df = benchmark.confusion_df

    fig, axes = plt.subplots(1, 3, figsize=(15.5, 4.6), dpi=160)
    fig.patch.set_facecolor("#0f131c")

    label_map = {
        "rule_based": "Rule-Based",
        "random_forest": "Random Forest",
        "svm": "SVM (RBF)",
        "mlp": "MLP Neural Net",
    }
    models = [label_map.get(m, m) for m in df["model"]]
    colors = ["#4cc9f0", "#f77f00", "#9b5de5", "#00bbf9"][: len(models)]

    # Panel 1: Accuracy & Macro F1
    ax0 = axes[0]
    ax0.set_facecolor("#161c29")
    x = np.arange(len(models))
    w = 0.34
    bars1 = ax0.bar(x - w * 0.56, df["accuracy"] * 100.0, width=w, color="#4cc9f0", label="Accuracy (%)")
    bars2 = ax0.bar(x + w * 0.56, df["f1_macro"] * 100.0, width=w, color="#f77f00", label="Macro F1 (%)")
    ax0.set_title("Classification Performance", color="#f0f4ff", fontsize=11, fontweight="bold", pad=10)
    ax0.set_xticks(x)
    ax0.set_xticklabels(models, color="#d0d8ea", fontsize=9, rotation=15)
    ax0.set_ylim(0, 114)
    ax0.set_ylabel("Score (%)", color="#d0d8ea", fontsize=9)
    ax0.tick_params(colors="#b8c2d8")
    ax0.grid(axis="y", color="#2a3347", linestyle="--", alpha=0.6)
    ax0.legend(facecolor="#161c29", edgecolor="#2a3347", labelcolor="#e6ecf8", fontsize=8, loc="lower left")
    for bar in list(bars1) + list(bars2):
        h_val = bar.get_height()
        ax0.text(
            bar.get_x() + bar.get_width() / 2.0,
            h_val + 1.8,
            f"{h_val:.1f}%",
            ha="center",
            va="bottom",
            color="#e6ecf8",
            fontsize=6.8,
        )

    # Panel 2: Inference Latency (ms/frame)
    ax1 = axes[1]
    ax1.set_facecolor("#161c29")
    bars_lat = ax1.bar(x, df["latency_mean_ms"], width=0.5, color=colors)
    ax1.set_title("Per-Frame Inference Latency", color="#f0f4ff", fontsize=11, fontweight="bold", pad=10)
    ax1.set_xticks(x)
    ax1.set_xticklabels(models, color="#d0d8ea", fontsize=9, rotation=15)
    ax1.set_ylabel("Mean Latency (ms)", color="#d0d8ea", fontsize=9)
    ax1.tick_params(colors="#b8c2d8")
    ax1.grid(axis="y", color="#2a3347", linestyle="--", alpha=0.6)
    max_lat = max(float(df["latency_mean_ms"].max()), 0.5)
    ax1.set_ylim(0, max_lat * 1.28)
    for bar in bars_lat:
        h_val = bar.get_height()
        ax1.text(
            bar.get_x() + bar.get_width() / 2.0,
            h_val + max_lat * 0.03,
            f"{h_val:.2f} ms",
            ha="center",
            va="bottom",
            color="#e6ecf8",
            fontsize=8,
        )

    # Panel 3: Confusion Matrix of Best ML Model
    ax2 = axes[2]
    ax2.set_facecolor("#161c29")
    cm_vals = cm_df.to_numpy()
    im = ax2.imshow(cm_vals, cmap="magma")
    short_labels = [c.replace("_", "\n") for c in cm_df.columns]
    ax2.set_xticks(np.arange(len(short_labels)))
    ax2.set_yticks(np.arange(len(short_labels)))
    ax2.set_xticklabels(short_labels, color="#d0d8ea", fontsize=8)
    ax2.set_yticklabels(short_labels, color="#d0d8ea", fontsize=8)
    ax2.set_xlabel("Predicted", color="#d0d8ea", fontsize=9)
    ax2.set_ylabel("True Label", color="#d0d8ea", fontsize=9)
    best_title = label_map.get(benchmark.best_model_name, benchmark.best_model_name)
    ax2.set_title(f"Confusion Matrix ({best_title})", color="#f0f4ff", fontsize=11, fontweight="bold", pad=10)
    thresh = cm_vals.max() * 0.55 if cm_vals.size else 1.0
    for i in range(cm_vals.shape[0]):
        for j in range(cm_vals.shape[1]):
            val = cm_vals[i, j]
            ax2.text(
                j,
                i,
                str(val),
                ha="center",
                va="center",
                color="#0f131c" if val > thresh else "#f0f4ff",
                fontsize=9.5,
                fontweight="bold",
            )
    fig.colorbar(im, ax=ax2, fraction=0.046, pad=0.04)

    for ax in axes:
        for spine in ax.spines.values():
            spine.set_color("#2e394f")

    fig.suptitle(
        "Project EMBER — Gesture Classifier Benchmark (90 Geometric Landmark Features)",
        color="#ffffff",
        fontsize=13,
        fontweight="bold",
        y=0.99,
    )
    plt.tight_layout(rect=[0.0, 0.0, 1.0, 0.94])
    fig.savefig(output_path, facecolor=fig.get_facecolor())
    plt.close(fig)
    return output_path


def _cmd_run(args: argparse.Namespace) -> int:
    config = EmberConfig(
        camera_index=args.camera,
        frame_width=args.width,
        frame_height=args.height,
        mirror_camera=not args.no_mirror,
        draw_landmarks=not args.no_landmarks,
        draw_hud=not args.no_hud,
        enable_extension_hooks=args.extensions,
    )

    if args.mode == "ml":
        model_path = Path(args.model)
        if not model_path.exists():
            raise FileNotFoundError(
                f"Trained model not found at {model_path}. Run `ember train` first or use `--mode rule`."
            )
        classifier = MLGestureClassifier.load(model_path)
    else:
        classifier = RuleBasedGestureClassifier(enable_extensions=args.extensions)

    cap = cv2.VideoCapture(config.camera_index)
    if not cap.isOpened():
        raise RuntimeError(f"Unable to open webcam at index {config.camera_index}.")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.frame_width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.frame_height)

    with EmberPipeline(config=config, classifier=classifier) as pipeline:
        try:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                if config.mirror_camera:
                    frame = cv2.flip(frame, 1)

                result = pipeline.process_frame(frame)
                cv2.imshow("Project EMBER — Gesture-Driven VFX", result.frame_bgr)

                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), ord("Q"), 27):
                    break
                if key in (ord("l"), ord("L")):
                    pipeline.config.draw_landmarks = not pipeline.config.draw_landmarks
                if key in (ord("h"), ord("H")):
                    pipeline.config.draw_hud = not pipeline.config.draw_hud
        finally:
            cap.release()
            cv2.destroyAllWindows()
    return 0


def _cmd_collect(args: argparse.Namespace) -> int:
    saved = collect_webcam_dataset(
        output_csv=Path(args.output),
        camera_index=args.camera,
        mirror=not args.no_mirror,
    )
    print(f"Saved collected gesture dataset to: {saved}")
    return 0


def _cmd_train(args: argparse.Namespace) -> int:
    if args.dataset:
        landmarks, handedness, labels = load_dataset_csv(Path(args.dataset))
        source_desc = f"CSV dataset ({args.dataset}, {len(labels)} samples)"
    else:
        landmarks, handedness, labels = generate_synthetic_dataset(
            samples_per_class=args.samples_per_class,
            seed=args.seed,
        )
        source_desc = f"synthetic 3D hand dataset ({len(labels)} samples)"

    print(f"Benchmarking EMBER classifiers on {source_desc}...")
    benchmark = benchmark_classifiers(
        landmarks_list=landmarks,
        handedness_list=handedness,
        labels=labels,
        random_state=args.seed,
    )

    results_dir = Path(args.results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    metrics_csv = results_dir / "model_benchmark.csv"
    cm_csv = results_dir / "confusion_matrix.csv"
    benchmark.metrics_df.to_csv(metrics_csv, index=False)
    benchmark.confusion_df.to_csv(cm_csv)

    model_path = benchmark.best_classifier.save(Path(args.model_out))
    plot_path = save_benchmark_plot(benchmark, Path(args.plot_out))

    print("\nBenchmark Summary:")
    print(benchmark.metrics_df.to_string(index=False))
    print(f"\nBest ML model: {benchmark.best_model_name} -> saved to {model_path}")
    print(f"Metrics CSV:   {metrics_csv}")
    print(f"Confusion CSV: {cm_csv}")
    print(f"Plot image:    {plot_path}")
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    showcase_path, reel_path = generate_demo_assets(
        showcase_path=Path(args.showcase_out),
        reel_path=Path(args.reel_out),
        n_frames=args.frames,
    )
    print(f"Saved VFX storyboard: {showcase_path}")
    print(f"Saved animated reel:  {reel_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ember",
        description="Project EMBER — Gesture-Driven Interactive Experiences",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # ember run
    p_run = subparsers.add_parser("run", help="Launch live webcam hand-tracking & VFX app")
    p_run.add_argument("--mode", choices=("rule", "ml"), default="rule", help="Classifier backend")
    p_run.add_argument(
        "--model",
        default="models/ember_best.joblib",
        help="Path to trained ML classifier artifact (when --mode ml)",
    )
    p_run.add_argument("--camera", type=int, default=0, help="Webcam device index")
    p_run.add_argument("--width", type=int, default=1280, help="Requested capture width")
    p_run.add_argument("--height", type=int, default=720, help="Requested capture height")
    p_run.add_argument("--no-mirror", action="store_true", help="Disable horizontal mirror flip")
    p_run.add_argument("--no-landmarks", action="store_true", help="Hide 21-landmark hand skeleton")
    p_run.add_argument("--no-hud", action="store_true", help="Hide telemetry HUD overlay")
    p_run.add_argument(
        "--extensions",
        action="store_true",
        help="Enable experimental Phase 4 hooks (pinch, thumbs up, portal, punch)",
    )
    p_run.set_defaults(func=_cmd_run)

    # ember collect
    p_collect = subparsers.add_parser("collect", help="Collect labeled webcam gesture data")
    p_collect.add_argument(
        "--output",
        default="data/collected/gestures.csv",
        help="Destination CSV path for captured landmarks",
    )
    p_collect.add_argument("--camera", type=int, default=0, help="Webcam device index")
    p_collect.add_argument("--no-mirror", action="store_true", help="Disable mirror flip")
    p_collect.set_defaults(func=_cmd_collect)

    # ember train
    p_train = subparsers.add_parser("train", help="Train & benchmark gesture classifiers")
    p_train.add_argument("--dataset", default=None, help="Optional CSV dataset path (defaults to synthetic)")
    p_train.add_argument("--samples-per-class", type=int, default=400, help="Synthetic samples per class")
    p_train.add_argument("--seed", type=int, default=42, help="Random seed")
    p_train.add_argument("--model-out", default="models/ember_best.joblib", help="Saved model path")
    p_train.add_argument("--results-dir", default="results", help="Directory for benchmark CSV outputs")
    p_train.add_argument(
        "--plot-out",
        default="docs/ember_model_comparison.png",
        help="Output path for model comparison chart",
    )
    p_train.set_defaults(func=_cmd_train)

    # ember demo
    p_demo = subparsers.add_parser("demo", help="Render headless VFX storyboard & animated GIF")
    p_demo.add_argument("--showcase-out", default="docs/ember_vfx_showcase.png", help="Output PNG path")
    p_demo.add_argument("--reel-out", default="docs/ember_vfx_reel.gif", help="Output GIF path")
    p_demo.add_argument("--frames", type=int, default=40, help="Number of animation frames")
    p_demo.set_defaults(func=_cmd_demo)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
