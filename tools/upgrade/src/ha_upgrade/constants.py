"""Layer paths and upgrade dependency policy."""

from __future__ import annotations

import json
from pathlib import Path

LAYER_ROOT = Path(__file__).resolve().parents[4]


CORE_RECIPE = "python3-homeassistant"


CORE_SOURCE_RELATIVE = Path("build/workspace/sources/python3-homeassistant")


CORE_RECIPE_RELATIVE = Path("build/workspace/recipes/python3-homeassistant")


CORE_RECIPE_FILES_RELATIVE = Path("python3-homeassistant")


INTEGRATION_METADATA_FILES = ("integrations.inc", "integrations-tests.inc")


CORE_LOCAL_RUNTIME = {"python3-statistics"}


CORE_LOCAL_PTEST = {"python3-go2rtc-client"}


INTEGRATION_LOCAL_DEPENDENCIES = {
    "broadlink": {"${PN}-infrared", "${PN}-radio-frequency"},
    "esphome": {"${PN}-infrared", "${PN}-radio-frequency"},
    "kitchen_sink": {"${PN}-infrared", "${PN}-radio-frequency"},
    "mqtt": {"${PN}-infrared"},
    "raspberry_pi": {"${PN}-rpi-power"},
    "shelly": {"${PN}-infrared"},
    "smlight": {"${PN}-infrared"},
    "zha": {"${PN}-infrared"},
}


PTEST_FRAMEWORK_PACKAGES = {"python3-pytest"}


# hassfest invokes Ruff while running the packaged pytest suite.
PTEST_REQUIRED_PRECOMMIT_PACKAGES = {"python3-ruff"}


PTEST_EXCLUDED_PACKAGES = {
    "librt",
    "prek",
    "pipdeptree",
    "pytest-github-actions-annotate-failures",
}


def _verify_local_source_mapping(layer_dir: Path) -> None:
    """Verify an enclosing project's local layer mapping when present.

    Inputs: selected Home Assistant layer directory.
    Returns: None; raises if an existing mapping selects a different checkout.
    """
    for candidate in layer_dir.parents:
        mapping_path = candidate / "configurations/local-sources.json"
        if not mapping_path.is_file():
            continue
        mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
        layer_mapping = mapping.get("sources", {}).get("meta-homeassistant", {}).get("local", {})
        mapped_path = layer_mapping.get("path")
        if not mapped_path:
            raise RuntimeError(f"meta-homeassistant has no local source mapping in {mapping_path}")
        resolved_mapping = (mapping_path.parent / mapped_path).resolve()
        if resolved_mapping != layer_dir.resolve():
            raise RuntimeError(
                f"meta-homeassistant mapping in {mapping_path} resolves to {resolved_mapping}, "
                f"not selected layer {layer_dir}"
            )
        return
