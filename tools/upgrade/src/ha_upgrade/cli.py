"""Command-line interface for the Core upgrade workflow."""

from __future__ import annotations

import argparse
import re
from collections.abc import Sequence
from pathlib import Path

from .constants import LAYER_ROOT
from .workflow import run_upgrade


def build_parser() -> argparse.ArgumentParser:
    """Define the existing upgrade command-line interface.

    Inputs: none.
    Returns: an argument parser with release, wrapper, and helper options.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", required=True, help="Explicit Home Assistant Core release tag")
    parser.add_argument(
        "--layer-dir", type=Path, default=LAYER_ROOT, help="meta-homeassistant checkout"
    )
    parser.add_argument(
        "--setup-dir", type=Path, required=True, help="Existing bitbake-setup directory"
    )
    parser.add_argument("--wrapper", required=True, help="Configured wrapper name")
    parser.add_argument("--target", required=True, help="Primary image target to build")
    parser.add_argument(
        "--dependency-ptest-helper",
        type=Path,
        help="Dependency and Core ptest image helper accepting --wrapper, --setup-dir, --target and --mode ptest; "
        "use the enclosing project's testimage helper for machine-specific boot policy",
    )
    parser.add_argument(
        "--image-test-helper",
        type=Path,
        help="Optional enclosing-project testimage helper; builds and tests the selected image in base mode",
    )
    parser.add_argument(
        "--integration-ptest-helper",
        type=Path,
        required=True,
        help="Required Home Assistant component integration ptest helper accepting --setup-dir, --wrapper and --target",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Validate CLI arguments and run the selected release workflow.

    Inputs: optional argument sequence, otherwise process argv.
    Returns: the workflow exit code; malformed arguments cause a parser error.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    release = args.release.strip()
    if not re.fullmatch(r"\d{4}\.\d+\.\d+", release):
        parser.error("--release must be an explicit Home Assistant tag such as 2026.3.1")
    layer_dir = args.layer_dir.expanduser().resolve()
    setup_dir = args.setup_dir.expanduser().resolve()
    if not (layer_dir / "recipes-homeassistant/homeassistant/python3-homeassistant").is_dir():
        parser.error(f"--layer-dir is not a meta-homeassistant checkout: {layer_dir}")
    return run_upgrade(
        release=release,
        layer_dir=layer_dir,
        setup_dir=setup_dir,
        wrapper=args.wrapper,
        target=args.target,
        dependency_ptest_helper=args.dependency_ptest_helper,
        image_test_helper=args.image_test_helper,
        integration_ptest_helper=args.integration_ptest_helper,
    )
