"""AHOS Character 3D Factory araçları (Phase 1).

Saf Python doğrulayıcılar: rig sözleşmesi, GLB denetimi, Blender çalıştırıcı,
karakter doğrulama ve 16 karakter matrisi. Blender kurulu değilse gerçek
Blender adımları `BLOCKED` döner; sahte başarı üretilmez.
"""
from . import rig_contract  # noqa: F401
from .glb_inspect import GlbError, inspect_glb, load_glb, read_accessor  # noqa: F401
from .rig_contract import (  # noqa: F401
    ACTIONS,
    REQUIRED_BONES,
    SHAPE_KEYS,
    SPEC_SCHEMA,
    SpecError,
    load_spec,
    validate_spec,
)

__all__ = [
    "ACTIONS",
    "GlbError",
    "REQUIRED_BONES",
    "SHAPE_KEYS",
    "SPEC_SCHEMA",
    "SpecError",
    "inspect_glb",
    "load_glb",
    "load_spec",
    "read_accessor",
    "rig_contract",
    "validate_spec",
]
