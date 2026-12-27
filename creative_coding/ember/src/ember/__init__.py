"""EMBER — Gesture-Driven Interactive Experiences."""

from ember.gestures import GestureMetadata, GesturePrediction, GestureType, HandObservation
from ember.pipeline import EmberPipeline, FrameResult

__all__ = [
    "EmberPipeline",
    "FrameResult",
    "GestureMetadata",
    "GesturePrediction",
    "GestureType",
    "HandObservation",
]
__version__ = "0.1.0"
