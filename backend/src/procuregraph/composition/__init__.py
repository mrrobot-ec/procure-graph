"""Thin composition facade; capability assembly lives in focused modules."""

from procuregraph.composition.assembly import build_container
from procuregraph.composition.container import STATE_SERVICES as _STATE_SERVICES
from procuregraph.composition.container import Container
from procuregraph.composition.demo import (
    _DemoCardScopeProof,
    _DemoControl,
    _DemoCreator,
    _DemoDatabase,
    _DemoRunner,
    compose_demo_surfaces,
)
from procuregraph.composition.lifecycle import (
    ApplicationResources,
    _close_live_rain,
    compose_application,
)
from procuregraph.composition.routes import install_routes as _install_routes
from procuregraph.composition.settings import (
    MissingApiAuthSecretError,
    MissingLiveCredentialError,
    Settings,
)

__all__ = [
    "_STATE_SERVICES",
    "ApplicationResources",
    "Container",
    "MissingApiAuthSecretError",
    "MissingLiveCredentialError",
    "Settings",
    "_DemoCardScopeProof",
    "_DemoControl",
    "_DemoCreator",
    "_DemoDatabase",
    "_DemoRunner",
    "_close_live_rain",
    "_install_routes",
    "build_container",
    "compose_application",
    "compose_demo_surfaces",
]
