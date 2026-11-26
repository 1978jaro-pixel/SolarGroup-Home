from ..timeutil import zone
from .base import AdapterSet, AdapterUnavailable
from .demo import build_demo
from .live import build_live, build_weather


def build_adapters(settings, store) -> AdapterSet:
    if settings.mode == "demo":
        # DEMO simuluje iba zariadenia domu; počasie je vždy skutočné (Open-Meteo), nikdy vymyslené
        return build_demo(store, zone(settings.timezone), build_weather(settings))
    return build_live(settings)


__all__ = ["AdapterSet", "AdapterUnavailable", "build_adapters"]
