"""Plug-and-play registry mapping gestures to visual effect factories."""

from __future__ import annotations

from typing import Callable, Dict, List, Optional

from ember.gestures import GestureType
from ember.vfx.base import BaseEffect
from ember.vfx.effects import (
    EnergyShieldEffect,
    FireEffect,
    HarmonyEffect,
    MagicTrailEffect,
)

EffectFactory = Callable[[], BaseEffect]


class EffectRegistry:
    """Extensible registry mapping ``GestureType`` values to effect factories.

    Core 4 gestures are registered by default. Adding the remaining 4 gestures
    from the EMBER library (Energy Orb, Celebration, Portal, Shockwave) requires
    only registering a ``BaseEffect`` subclass with ``registry.register(...)``.
    """

    def __init__(self) -> None:
        self._factories: Dict[GestureType, EffectFactory] = {}

    def register(self, gesture: GestureType, factory: EffectFactory) -> None:
        """Bind a gesture type to an effect factory callable."""
        self._factories[gesture] = factory

    def create(self, gesture: GestureType) -> Optional[BaseEffect]:
        """Instantiate a fresh effect instance for ``gesture``, or ``None`` if unregistered."""
        factory = self._factories.get(gesture)
        return factory() if factory is not None else None

    def has(self, gesture: GestureType) -> bool:
        return gesture in self._factories

    @property
    def registered_gestures(self) -> List[GestureType]:
        return list(self._factories.keys())


def create_default_registry(
    fade_in_rate: float = 5.5,
    fade_out_rate: float = 2.6,
    seed: Optional[int] = None,
) -> EffectRegistry:
    """Build the default registry populated with Milestone 1's core 4 effects."""
    registry = EffectRegistry()
    registry.register(
        GestureType.CLOSED_FIST,
        lambda: FireEffect(fade_in_rate=fade_in_rate, fade_out_rate=fade_out_rate, seed=seed),
    )
    registry.register(
        GestureType.PEACE_SIGN,
        lambda: HarmonyEffect(fade_in_rate=fade_in_rate, fade_out_rate=fade_out_rate, seed=seed),
    )
    registry.register(
        GestureType.OPEN_PALM,
        lambda: EnergyShieldEffect(fade_in_rate=fade_in_rate, fade_out_rate=fade_out_rate, seed=seed),
    )
    registry.register(
        GestureType.POINTING,
        lambda: MagicTrailEffect(fade_in_rate=fade_in_rate, fade_out_rate=fade_out_rate, seed=seed),
    )
    return registry
