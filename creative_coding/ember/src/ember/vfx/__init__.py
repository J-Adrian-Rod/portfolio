"""Procedural visual effects engine and gesture-effect registry."""

from ember.vfx.base import BaseEffect
from ember.vfx.effects import (
    EnergyShieldEffect,
    FireEffect,
    HarmonyEffect,
    MagicTrailEffect,
)
from ember.vfx.engine import VFXEngine
from ember.vfx.particles import Particle, composite_additive_bloom, draw_star_flare
from ember.vfx.registry import EffectRegistry, create_default_registry

__all__ = [
    "BaseEffect",
    "EffectRegistry",
    "EnergyShieldEffect",
    "FireEffect",
    "HarmonyEffect",
    "MagicTrailEffect",
    "Particle",
    "VFXEngine",
    "composite_additive_bloom",
    "create_default_registry",
    "draw_star_flare",
]
