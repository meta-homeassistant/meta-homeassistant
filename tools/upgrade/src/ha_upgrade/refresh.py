"""Refresh existing integration metadata from an exact Core checkout."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

from ha_inventory.inventory import (
    build_report,
    compare_integrations,
    find_required_integration_differences,
    parse_layer_metadata,
    read_required_integrations,
    read_upstream_integrations,
    render_report,
)

from .commands import CommandRunner, _git_output, _run_in_setup, _stop_if_blocked
from .constants import _verify_local_source_mapping
from .metadata import (
    _reconcile_manifest_integration_dependencies,
    _replace_integration_dependencies,
)
from .providers import (
    _check_provider_versions,
    _parse_active_recipe_versions,
    _parse_devtool_workspace_recipes,
)
from .reporting import RunLog, _unsupported_integration_details
from .validation import _verify_wrapper


def try_refresh_current_release(
    *,
    release: str,
    layer_dir: Path,
    setup_dir: Path,
    wrapper: str,
    target: str,
    runner: CommandRunner,
    log: RunLog,
) -> bool:
    """Refresh the selected layer recipe, or leave staged/new releases to devtool.

    Inputs: release, layer/wrapper paths, target, command runner, and run log.
    Returns: whether the existing release was refreshed; errors stop the workflow.
    """
    if not (setup_dir / "build/init-build-env").is_file():
        raise RuntimeError(f"Build wrapper {wrapper!r} has no init script")
    selected = _run_in_setup(
        setup_dir,
        "set -o pipefail; bitbake -e python3-homeassistant | grep -E '^(FILE|PV|SRCREV|S)='",
        runner,
    )
    if selected.returncode:
        raise RuntimeError("Could not inspect the active Home Assistant recipe")
    values = dict(re.findall(r'(?m)^(FILE|PV|SRCREV|S)="([^"]*)"$', selected.stdout or ""))
    if not values.get("PV"):
        raise RuntimeError("Could not determine the active Home Assistant version")
    if values["PV"] != release:
        return False
    if not all(values.get(key) for key in ("FILE", "SRCREV", "S")):
        raise RuntimeError("The active Home Assistant recipe has incomplete source metadata")
    status = _run_in_setup(setup_dir, "devtool status", runner)
    if status.returncode:
        raise RuntimeError("Could not inspect the devtool workspace")
    if "python3-homeassistant" in _parse_devtool_workspace_recipes(status.stdout or ""):
        return False
    recipe = layer_dir / f"recipes-homeassistant/homeassistant/python3-homeassistant_{release}.bb"
    if Path(values["FILE"]).resolve() != recipe.resolve():
        raise RuntimeError("The selected Home Assistant recipe does not belong to the chosen layer")

    source = Path(values["S"])
    if not source.exists():
        _verify_local_source_mapping(layer_dir)
        _, blockers = _verify_wrapper(layer_dir, setup_dir, wrapper, target, runner, log)
        _stop_if_blocked(blockers, "Verify wrapper")
        unpack = _run_in_setup(setup_dir, "bitbake -c unpack python3-homeassistant", runner)
        if unpack.returncode:
            raise RuntimeError("Could not unpack the active Home Assistant source")
    if not (source / ".git").exists():
        raise RuntimeError(f"The active Home Assistant source is not a Git checkout: {source}")
    revision = values["SRCREV"]
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise RuntimeError(f"The active Home Assistant SRCREV is not an exact commit: {revision}")
    if _git_output(["rev-parse", f"refs/tags/{release}^{{commit}}"], source, runner) != revision:
        raise RuntimeError(f"Core tag {release} does not match the active recipe SRCREV")
    log.revision = revision
    with tempfile.TemporaryDirectory(prefix="ha-refresh-source-") as temp_dir:
        checkout = Path(temp_dir) / "core"
        clone = runner(
            "git", ["clone", "--shared", "--no-checkout", str(source), str(checkout)], layer_dir
        )
        if clone.returncode:
            raise RuntimeError("Could not clone the active Home Assistant source")
        checkout_result = runner("git", ["checkout", "--detach", revision], checkout)
        if checkout_result.returncode:
            raise RuntimeError("Could not check out the active Home Assistant revision")
        refresh_integrations(
            release=release,
            layer_dir=layer_dir,
            setup_dir=setup_dir,
            wrapper=wrapper,
            target=target,
            source_dir=checkout,
            runner=runner,
            log=log,
        )
    return True


def refresh_integrations(
    *,
    release: str,
    layer_dir: Path,
    setup_dir: Path,
    wrapper: str,
    target: str,
    source_dir: Path,
    runner: CommandRunner,
    log: RunLog,
) -> None:
    """Reconcile existing packages only, without staging or building recipes.

    Inputs: verified release/source, layer/wrapper paths, target, runner, and log.
    Returns: None; updates integration metadata and records the refresh inventory.
    """
    recipe = layer_dir / f"recipes-homeassistant/homeassistant/python3-homeassistant_{release}.bb"
    recipe_text = recipe.read_text(encoding="utf-8")
    revision_match = re.search(r'(?m)^SRCREV\s*=\s*"([0-9a-f]{40})"\s*$', recipe_text)
    if not revision_match:
        raise ValueError(f"Cannot determine exact SRCREV in {recipe}")
    revision = revision_match.group(1)
    if _git_output(["rev-parse", "HEAD"], source_dir, runner) != revision:
        raise ValueError(f"Core checkout HEAD does not match recipe SRCREV {revision}")
    if _git_output(["status", "--porcelain", "--untracked-files=all"], source_dir, runner):
        raise ValueError(f"Core checkout has local changes: {source_dir}")
    if (
        _git_output(["rev-parse", f"refs/tags/{release}^{{commit}}"], source_dir, runner)
        != revision
    ):
        raise ValueError(f"Core tag {release} does not match recipe SRCREV {revision}")

    _verify_local_source_mapping(layer_dir)
    _, blockers = _verify_wrapper(layer_dir, setup_dir, wrapper, target, runner, log)
    _stop_if_blocked(blockers, "Verify wrapper")
    selected = _run_in_setup(
        setup_dir,
        "set -o pipefail; bitbake -e python3-homeassistant | grep -E '^(FILE|PV|SRCREV)='",
        runner,
    )
    if selected.returncode:
        raise RuntimeError("Could not inspect the active Home Assistant recipe")
    values = dict(re.findall(r'(?m)^(FILE|PV|SRCREV)="([^"]*)"$', selected.stdout or ""))
    if (
        values.get("PV") != release
        or values.get("SRCREV") != revision
        or not values.get("FILE")
        or Path(values["FILE"]).resolve() != recipe.resolve()
    ):
        raise RuntimeError("The wrapper does not select the requested layer recipe and revision")
    catalog = _run_in_setup(setup_dir, "bitbake -s", runner)
    if catalog.returncode:
        raise RuntimeError("Could not query active recipe versions")
    active_recipes = _parse_active_recipe_versions(catalog.stdout or "")

    metadata_dir = layer_dir / "recipes-homeassistant/homeassistant/python3-homeassistant"
    integrations_path = metadata_dir / "integrations.inc"
    original = integrations_path.read_text(encoding="utf-8")
    tests_text = (metadata_dir / "integrations-tests.inc").read_text(encoding="utf-8")
    supported, _, listed_tests = parse_layer_metadata(original, tests_text)
    upstream, upstream_tests, source_errors = read_upstream_integrations(source_dir)
    log.unsupported_integrations = _unsupported_integration_details(
        source_dir,
        {
            domain: ["Not packaged; refresh does not add integrations"]
            for domain in upstream.keys() - supported
        },
    )
    errors = [
        error
        for error in source_errors
        if not (
            (parts := error.partition(": "))[1]
            and parts[0] in upstream
            and parts[0] not in supported
        )
    ]
    errors.extend(
        f"{domain}: supported integration absent upstream" for domain in supported - upstream.keys()
    )
    blockers = errors + _check_provider_versions(upstream, supported, active_recipes)
    with tempfile.TemporaryDirectory(prefix="ha-refresh-") as temp_dir:
        candidate = Path(temp_dir) / "integrations.inc"
        candidate.write_text(original, encoding="utf-8")
        if not errors:
            blockers.extend(
                _replace_integration_dependencies(candidate, upstream, supported, active_recipes)
            )
        blockers.extend(
            _reconcile_manifest_integration_dependencies(candidate, source_dir, supported)
        )
        updated = candidate.read_text(encoding="utf-8")

    if blockers:
        report = build_report(layer_dir, source_dir, release, revision)
        log.refresh_inventory = report.replace(
            "This is a report-only comparison. No BitBake metadata was changed.",
            "Refresh blocked; integration metadata was not changed.",
        )
        required, dependency_errors = read_required_integrations(
            source_dir, supported & upstream.keys()
        )
        represented = set(source_errors + dependency_errors)
        represented.update(
            f"{domain}: supported integration absent upstream"
            for domain in supported - upstream.keys()
        )
        represented.update(
            f"{domain}: required integration {dependency} is not packaged"
            for domain, dependencies in required.items()
            for dependency in dependencies - supported
        )
        log.refresh_blockers = sorted(set(blockers) - represented)
        _stop_if_blocked(blockers, "Reconcile integration metadata")

    _, current, _ = parse_layer_metadata(updated, tests_text)
    result = compare_integrations(supported, current, listed_tests, upstream, upstream_tests, [])
    findings, errors = find_required_integration_differences(source_dir, supported, updated)
    _stop_if_blocked(errors, "Read integration metadata")
    result["integration_dependency_findings"] = findings
    report = render_report(release, revision, result).replace(
        "This is a report-only comparison. No BitBake metadata was changed.",
        "This inventory describes the refreshed integration metadata; no build or tests were run.",
    )
    if integrations_path.read_text(encoding="utf-8") != original:
        raise RuntimeError(f"Integration metadata changed during refresh: {integrations_path}")
    integrations_path.write_text(updated, encoding="utf-8")
    log.refresh_inventory = report
    print(f"Refreshed {integrations_path}")
