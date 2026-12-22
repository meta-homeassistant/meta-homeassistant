"""Ptest images, runtime validation, and temporary fragment state."""

from __future__ import annotations

import re
import shlex
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path

from .commands import CommandRunner, _run_in_setup, _run_logged
from .providers import _active_layer_paths
from .reporting import RunLog


@contextmanager
def _testing_fragment(
    setup_dir: Path,
    runner: CommandRunner,
    log: RunLog,
    blockers: list[str],
    label: str,
) -> Iterator[bool]:
    """Temporarily enable testing without disabling an existing fragment.

    Inputs: setup, runner/log, mutable blockers, and a diagnostic label.
    Yields: readiness; restores only fragment state introduced by this context.
    """
    fragment = "meta-homeassistant/enable-testing-base"
    toolcfg = setup_dir / "build/conf/toolcfg.conf"
    enabled = set()
    if toolcfg.is_file():
        for value in re.findall(
            r'(?m)^OE_FRAGMENTS\s*\+?=\s*"([^"]*)"',
            toolcfg.read_text(encoding="utf-8"),
        ):
            enabled.update(value.split())
    newly_enabled = fragment not in enabled
    if newly_enabled:
        enable = _run_in_setup(
            setup_dir, f"bitbake-config-build enable-fragment {fragment}", runner
        )
        log.record(
            f"Enable {label} fragment",
            ["bitbake-config-build", "enable-fragment", fragment],
            enable,
        )
        if enable.returncode:
            blockers.append(f"Could not enable the Home Assistant {label} fragment")
            yield False
            return
    try:
        yield True
    finally:
        if newly_enabled:
            disable = _run_in_setup(
                setup_dir, f"bitbake-config-build disable-fragment {fragment}", runner
            )
            log.record(
                f"Disable {label} fragment",
                ["bitbake-config-build", "disable-fragment", fragment],
                disable,
            )
            if disable.returncode:
                blockers.append(f"Could not disable the Home Assistant {label} fragment")
                log.open_tasks.append(blockers[-1])


def _run_image_runtime_tests(
    target: str,
    setup_dir: Path,
    runner: CommandRunner,
    log: RunLog,
) -> list[str]:
    """Validate an image's base runtime checks without repeating ptests.

    Inputs: image target, wrapper directory, command runner, and run log.
    Returns: blocking runtime/build diagnostics.
    """
    return ImageValidator(setup_dir=setup_dir, runner=runner, log=log).runtime(target=target)


def _run_dependency_ptests(
    staged_dependencies: list[tuple[str, Path | None]],
    layer_dir: Path,
    setup_dir: Path,
    runner: CommandRunner,
    log: RunLog,
    compilation_results: dict[str, bool],
    tracked_recipes: Sequence[str] = (),
    dependency_ptest_helper: Path | None = None,
    wrapper: str | None = None,
    required: bool = False,
) -> list[str]:
    """Validate available ptest images for staged recipes.

    Inputs: staged recipes, paths, build results, optional helper, and test policy.
    Returns: blocking diagnostics and updates per-recipe ptest status in the log.
    """
    return ImageValidator(setup_dir=setup_dir, runner=runner, log=log).ptests(
        staged_dependencies=staged_dependencies,
        layer_dir=layer_dir,
        compilation_results=compilation_results,
        tracked_recipes=tracked_recipes,
        dependency_ptest_helper=dependency_ptest_helper,
        wrapper=wrapper,
        required=required,
    )


def _verify_wrapper(
    layer_dir: Path,
    setup_dir: Path,
    wrapper: str,
    target: str,
    runner: CommandRunner,
    log: RunLog,
) -> tuple[list[Path], list[str]]:
    """Verify the selected wrapper owns the layer and can parse the target.

    Inputs: layer/setup paths, wrapper/target names, command runner, and run log.
    Returns: active layer paths and target blockers; invalid wrappers raise.
    """
    init_script = setup_dir / "build/init-build-env"
    if not init_script.is_file():
        raise RuntimeError(f"Build wrapper {wrapper!r} has no init script: {init_script}")
    layers = _run_in_setup(setup_dir, "bitbake-layers show-layers", runner)
    log.record("Inspect active layers", ["bitbake-layers", "show-layers"], layers)
    if layers.returncode:
        raise RuntimeError("Could not query active BitBake layers")
    active_paths = _active_layer_paths(layers.stdout or "")
    if layer_dir.resolve() not in active_paths:
        raise RuntimeError(f"Selected layer is not active in wrapper {wrapper!r}: {layer_dir}")
    target_check = _run_in_setup(
        setup_dir,
        f"bitbake -e {shlex.quote(target)}",
        runner,
        quiet_success=True,
    )
    log.record("Verify image target", ["bitbake", "-e", target], target_check)
    target_blockers = []
    if target_check.returncode:
        target_blockers.append(
            f"Target {target!r} is currently unbuildable in wrapper {wrapper!r}; "
            "resolve the BitBake error before resuming the upgrade"
        )
    return active_paths, target_blockers


@dataclass
class ImageValidator:
    """ImageValidator state and operations for one upgrade run."""

    setup_dir: Path
    runner: CommandRunner
    log: RunLog

    def runtime(self, target: str) -> list[str]:
        """Build and boot-test an image with ptest execution disabled.

        Inputs: image target and this validator's wrapper, runner, and run log.
        Returns: build/runtime blockers, restoring temporary testing fragments.
        """
        blockers: list[str] = []
        with _testing_fragment(
            self.setup_dir, self.runner, self.log, blockers, "image runtime"
        ) as ready:
            if ready:
                with tempfile.NamedTemporaryFile(mode="w", suffix=".conf") as config:
                    config.write('TEST_SUITES:remove = "ptest"\nTESTIMAGE_AUTO = "True"\n')
                    config.flush()
                    result = _run_logged(
                        f"Build image {target}",
                        shlex.join(["bitbake", "-R", config.name, target]),
                        self.setup_dir,
                        self.runner,
                        self.log,
                    )
                    self.log.recipe(target).compilation = (
                        "passed" if result.returncode == 0 else "failed"
                    )
                    if result.returncode:
                        blockers.append(f"Image build or runtime validation failed for {target}")
        return blockers

    def ptests(
        self,
        staged_dependencies: list[tuple[str, Path | None]],
        layer_dir: Path,
        compilation_results: dict[str, bool],
        tracked_recipes: Sequence[str] = (),
        dependency_ptest_helper: Path | None = None,
        wrapper: str | None = None,
        required: bool = False,
    ) -> list[str]:
        """Run supported staged recipe ptests and report explicit coverage gaps.

        Inputs: staged recipes, layer path, build results, helper, and requiredness.
        Returns: blockers; updates per-recipe test availability and outcomes.
        """
        group_file = layer_dir / "conf/include/ptest-packagelists-meta-homeassistant.inc"
        if not group_file.is_file():
            for recipe in tracked_recipes:
                self.log.recipe(recipe).ptest_present = "unknown"
                self.log.recipe(recipe).ptest_passed = "not run"
            return ["Home Assistant ptest package groups are unavailable"]
        group_text = group_file.read_text(encoding="utf-8")
        supported = set(
            re.findall(
                r"(?m)^\s*(python3-[A-Za-z0-9_.+-]+)\s*\\?$",
                "\n".join(
                    match.group(1)
                    for match in re.finditer(
                        r'PTESTS_(?:FAST|SLOW)_META_HOMEASSISTANT\s*=\s*"\\\n(.*?)^"',
                        group_text,
                        re.DOTALL | re.MULTILINE,
                    )
                ),
            )
        )
        to_test = [(recipe, owner) for recipe, owner in staged_dependencies if recipe in supported]
        skipped = sorted({recipe for recipe, _ in staged_dependencies} - supported)
        if required and skipped:
            for recipe in skipped:
                self.log.recipe(recipe).ptest_present = "no"
                self.log.recipe(recipe).ptest_passed = "not run"
            return ["Required ptest recipes are outside fast/slow groups: " + ", ".join(skipped)]
        staged_names = {recipe for recipe, _ in staged_dependencies}
        for recipe in tracked_recipes:
            status = self.log.recipe(recipe)
            if recipe in supported:
                status.ptest_present = "yes"
                if recipe not in staged_names:
                    status.ptest_passed = "not run (dependency upgrade was not staged)"
            else:
                status.ptest_present = "no"
                status.ptest_passed = "not available"
        if skipped:
            self.log.outcomes.append(
                "Dependency ptest skipped because recipes are outside fast/slow groups: "
                + ", ".join(skipped)
            )
            self.log.open_tasks.extend(
                f"Review ptest coverage for {recipe}; it is not in a fast/slow Home Assistant ptest group."
                for recipe in skipped
            )
        if required and not staged_dependencies:
            return ["No required ptest recipes were selected"]
        if not to_test:
            return []

        runnable = []
        not_compiled = []
        for recipe, owner in to_test:
            if compilation_results.get(recipe, False):
                runnable.append((recipe, owner))
            else:
                self.log.recipe(recipe).ptest_passed = "not run (compile failed)"
                not_compiled.append(recipe)
        if required and not_compiled:
            return ["Required ptest recipes were not compiled: " + ", ".join(sorted(not_compiled))]
        if not runnable:
            return []

        blockers: list[str] = []
        fragment_context = (
            _testing_fragment(self.setup_dir, self.runner, self.log, blockers, "dependency ptest")
            if dependency_ptest_helper is None
            else nullcontext(True)
        )
        with fragment_context as ready:
            if not ready:
                for recipe, _ in runnable:
                    self.log.recipe(
                        recipe
                    ).ptest_passed = "not run (could not enable test fragment)"
                return blockers
            for recipe, _ in runnable:
                target = f"meta-homeassistant-image-ptest-{recipe}"
                command = f"bitbake {shlex.quote(target)}"
                if dependency_ptest_helper is not None:
                    command = shlex.join(
                        [
                            "bash",
                            str(dependency_ptest_helper),
                            "--wrapper",
                            wrapper or self.setup_dir.name,
                            "--setup-dir",
                            str(self.setup_dir),
                            "--target",
                            target,
                            "--mode",
                            "ptest",
                        ]
                    )
                result = _run_logged(
                    f"Run ptest image {recipe}",
                    command,
                    self.setup_dir,
                    self.runner,
                    self.log,
                )
                if result.returncode:
                    blockers.append(f"Ptest image validation failed for {recipe}")
                    self.log.recipe(recipe).ptest_passed = "not passed (image validation)"
                    break
                else:
                    self.log.recipe(recipe).ptest_passed = "yes"
        return blockers
