"""Test harness for the Home Assistant free core modules.

``custom_components/spot_of_shade/__init__.py`` imports Home Assistant, which is not
needed (and not installed) for the pure logic.  Registering the integration
directory under the plain name ``spot_of_shade`` lets the tests import
``spot_of_shade.heatmap`` etc. without touching ``__init__.py``.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

INTEGRATION_DIR = (
    Path(__file__).resolve().parents[1] / "custom_components" / "spot_of_shade"
)

if "spot_of_shade" not in sys.modules:
    package = types.ModuleType("spot_of_shade")
    package.__path__ = [str(INTEGRATION_DIR)]  # type: ignore[attr-defined]
    sys.modules["spot_of_shade"] = package


@pytest.fixture(name="integration_dir")
def integration_dir_fixture() -> Path:
    return INTEGRATION_DIR
