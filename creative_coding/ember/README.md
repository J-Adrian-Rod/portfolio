# EMBER — Gesture-Driven Interactive Experiences

An Imagineering-inspired real-time computer vision, machine learning, and procedural visual effects system that detects and tracks 21 3D hand landmarks, classifies expressive hand gestures with low-latency ML models, and anchors responsive augmented-reality visual effects directly to guest movement.

> **Portfolio context:** Designed by Adrian Rodriguez as part of an Imagineering-inspired technical portfolio (alongside [LUMEN](https://github.com/J-Adrian-Rod/lumen) and [WAYFINDER](https://github.com/J-Adrian-Rod/wayfinder)) bridging computer vision, geometric feature engineering, supervised classification, temporal filtering, and real-time procedural graphics for controller-free interactive storytelling.

![EMBER Core 4 Gesture VFX Reel](docs/ember_vfx_reel.gif)

---

## System Architecture

```text
Live Webcam Feed (OpenCV)
  -> MediaPipe 21-Landmark 3D Hand Tracking (Solutions & Tasks API compatible + EMA smoothing + kinematics)
  -> Geometric Feature Engineering (90 invariant features: normalized 3D coords, 15 joint angles, extension ratios, spreads)
  -> Gesture Classification (Rule-Based Baseline  |  Custom ML: MLP Neural Net, RBF-SVM, Random Forest)
  -> Temporal Gesture Stabilizer (Probability EMA + Enter/Exit Hysteresis + Phase 4 Two-Hand & Motion Hooks)
  -> Real-Time VFX Engine (Hand-anchored particle physics, velocity trails, smooth dissipation & additive bloom)
```

### Why 90 Engineered Geometric Features?

Raw image coordinates change whenever a guest steps closer to the camera, moves across the frame, or switches between their left and right hand. [`HandFeatureExtractor`](src/ember/features/extractor.py) transforms every detected hand into a **translation-, scale-, and handedness-invariant** 90-feature representation:

| Feature Group | Count | Description |
|---|---:|---|
| Wrist-centered normalized 3D coordinates | 60 | Landmarks `1..20` relative to wrist (`0`), divided by palm length (`\|\|wrist - middle_mcp\|\|`), with left-hand canonical x-mirroring |
| Finger interior joint angles | 15 | Base, middle, and distal flexion angles across all 5 digits (normalized to `[0, 1]`) |
| Fingertip-to-wrist distances | 5 | Palm-scaled radial reach of every fingertip |
| Fingertip extension ratios | 5 | `\|\|tip - wrist\|\| / \|\|pip - wrist\|\|` separating curled vs. extended digits |
| Adjacent fingertip spreads | 4 | Pairwise distances between neighboring fingertips (captures V-sign separation & pinch contact) |
| Thumb-to-index-MCP proximity | 1 | Captures thumb abduction vs. tucked fist posture |

---

## Gesture Library

Milestone 1 implements the **Core 4 single-hand gestures** end-to-end while defining the remaining **4 Phase 4 gestures** in the shared taxonomy ([`GestureType`](src/ember/gestures.py)), [`EffectRegistry`](src/ember/vfx/registry.py), and [`TemporalGestureStabilizer`](src/ember/recognition/temporal.py) hooks.

| Gesture | Visual Effect | Anchor & Kinematics | Status |
|---|---|---|---|
| **Closed Fist** | **Fire** | Palm-centered volumetric flames & embers inheriting hand velocity; dissipates smoothly when hand opens | Implemented (Core) |
| **Peace Sign** | **Harmony** | Blooming 5-petal centerpiece, harmonic resonance rings, and floating sparkles anchored between index & middle fingertips | Implemented (Core) |
| **Open Palm** | **Energy Shield** | Counter-rotating arcane hex barrier scaled to hand size and aligned to hand roll orientation | Implemented (Core) |
| **Pointing** | **Magic Trail** | Tapered glowing comet ribbon & stardust wake anchored directly to the index fingertip (`landmark 8`) | Implemented (Core) |
| **Pinching** | **Energy Orb** | Energy sphere forming between thumb & index fingertips | Extension hook ready |
| **Thumbs Up** | **Celebration** | Upward festive confetti burst | Extension hook ready |
| **Two Open Hands** | **Portal** | Swirling spark portal spanning the midpoint between two tracked open palms | Extension hook ready |
| **Punching Motion** | **Shockwave** | High-velocity kinetic shockwave triggered by rapid fist motion | Extension hook ready |

![EMBER Core 4 VFX Storyboard](docs/ember_vfx_showcase.png)

---

## Validated Classifier Benchmark (`results/model_benchmark.csv`)

Every model is evaluated on the same stratified train/test split using accuracy, macro precision/recall/F1, and **real-time single-frame inference latency** (including feature extraction from raw 21 landmarks):

![EMBER Model Comparison](docs/ember_model_comparison.png)

| Model | Accuracy | Precision (Macro) | Recall (Macro) | F1 (Macro) | Mean Latency (ms) | P95 Latency (ms) |
|---|---:|---:|---:|---:|---:|---:|
| **MLP Neural Net (`128, 64`)** | **100.00%** | **100.00%** | **100.00%** | **100.00%** | **1.41 ms** | **1.94 ms** |
| **SVM (RBF + Calibrated)** | 100.00% | 100.00% | 100.00% | 100.00% | 2.89 ms | 3.15 ms |
| **Random Forest (180 trees)** | 100.00% | 100.00% | 100.00% | 100.00% | 20.98 ms | 23.71 ms |
| **Rule-Based Baseline** | 99.78% | 99.78% | 99.78% | 99.78% | 0.44 ms | 0.55 ms |

> **Scope & Dataset Note:** The baseline table above is evaluated on a reproducible **1,800-sample synthetic 3D hand landmark dataset** (450 poses per core gesture across left/right hands, 3D yaw/pitch/roll rotations, scale shifts, and landmark jitter). To benchmark and personalize models on your own real webcam hand captures, use `ember collect` followed by `ember train --dataset data/collected/gestures.csv`.

---

## Quickstart (Run Locally on Your Laptop)

### 1. Clone & Install

```bash
git clone https://github.com/J-Adrian-Rod/ember.git
cd ember
python3 -m venv .venv
source .venv/bin/activate   # On Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

> **MediaPipe Compatibility:** `HandTracker` automatically supports both legacy `mp.solutions.hands` and modern `mp.tasks.vision.HandLandmarker` (MediaPipe `>= 0.10.30` / `1.x`, auto-caching `hand_landmarker.task` on first run).

### 2. Launch the Live Webcam Experience

```bash
# Start immediately with the explainable geometric baseline classifier:
ember run --mode rule

# Or train the ML classifier first, then run with the best model (MLP):
ember train
ember run --mode ml --model models/ember_best.joblib
```

**Live Controls:** `L` toggle 21-landmark skeleton · `H` toggle HUD telemetry · `Q` / `ESC` quit

### 3. Record Your Own Webcam Gesture Dataset & Retrain

```bash
# Capture real hand landmarks with hotkeys [1] Fist, [2] Peace, [3] Palm, [4] Point, [C] Auto-capture
ember collect --output data/collected/gestures.csv

# Train & compare Rule-Based vs. Random Forest vs. SVM vs. MLP on your dataset
ember train --dataset data/collected/gestures.csv
```

### 4. Generate Headless VFX Storyboard & Run Tests

```bash
ember demo
pytest -v
```

---

## Project Roadmap

| Phase | Scope | Status |
|---|---|---|
| **Phase 1 — Hand Tracking** | OpenCV webcam capture, MediaPipe 21-landmark tracking (Solutions + Tasks), EMA smoothing, velocity & orientation kinematics | Completed |
| **Phase 2 — Gesture Recognition** | 90-feature geometric extractor, rule-based baseline, interactive webcam dataset collector, RF/SVM/MLP training & latency benchmark | Completed (synthetic benchmark validated; webcam collector ready) |
| **Phase 3 — Interactive VFX** | Hand-anchored Fire, Harmony, Energy Shield, and Magic Trail effects with additive bloom, velocity response, and smooth dissipation | Completed (Core 4) |
| **Phase 4 — Experience Optimization** | Temporal hysteresis debouncing (implemented); real-world lighting tests, Energy Orb, Confetti, Two-Hand Portal, and Punch Shockwave VFX | In Progress (hooks ready) |
| **Phase 5 — Immersive Extension** | 3D rendering engine (Unity / TouchDesigner), spatial audio synthesis, multi-guest tracking, and projection mapping | Planned |

---

## Repository Structure

```text
ember/
├── docs/
│   ├── ember_vfx_reel.gif             # Animated 2x2 showcase of Core 4 gesture effects
│   ├── ember_vfx_showcase.png         # High-resolution Core 4 VFX storyboard
│   └── ember_model_comparison.png     # Accuracy, F1, latency & confusion matrix chart
├── results/
│   ├── model_benchmark.csv            # Classifier metrics & inference latency table
│   └── confusion_matrix.csv           # Best ML model confusion matrix
├── src/ember/
│   ├── config.py                      # Runtime hyperparameters & 8-gesture metadata catalog
│   ├── gestures.py                    # GestureType enum, HandObservation, GesturePrediction
│   ├── tracking/
│   │   ├── landmarks.py               # 21-landmark topology, joint angles & skeleton renderer
│   │   └── hand_tracker.py            # Dual-API MediaPipe tracker with smoothing & kinematics
│   ├── features/
│   │   └── extractor.py               # 90-feature translation/scale/handedness-invariant extractor
│   ├── recognition/
│   │   ├── base.py                    # Abstract GestureClassifier interface
│   │   ├── rule_based.py              # Explainable geometric baseline classifier
│   │   ├── ml_classifier.py           # Random Forest, RBF-SVM, MLP pipelines & benchmarking
│   │   ├── temporal.py                # EMA + hysteresis stabilizer & Phase 4 interaction hooks
│   │   └── dataset.py                 # 3D synthetic hand generator, CSV I/O & webcam collector
│   ├── vfx/
│   │   ├── base.py                    # BaseEffect fade-in / dissipation lifecycle
│   │   ├── particles.py               # Particle physics & additive Gaussian bloom compositing
│   │   ├── effects.py                 # Fire, Harmony, Energy Shield, Magic Trail effects
│   │   ├── registry.py                # Plug-and-play GestureType -> EffectFactory registry
│   │   └── engine.py                  # Multi-hand VFXEngine & translucent telemetry HUD
│   ├── pipeline.py                    # Unified EmberPipeline orchestrator
│   └── cli.py                         # `ember` CLI (run, collect, train, demo)
├── tests/
│   ├── test_features.py               # Translation, scale, handedness & anatomy feature tests
│   ├── test_recognition.py            # Rule-based, ML roundtrip, temporal & portal hook tests
│   ├── test_vfx.py                    # VFX rendering, fade dissipation & registry tests
│   └── test_pipeline.py               # End-to-end headless transition test
├── pyproject.toml
├── requirements.txt
└── LICENSE
```
