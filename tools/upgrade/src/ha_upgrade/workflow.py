"""Fail-fast orchestration of a Home Assistant Core upgrade."""

from __future__ import annotations

import difflib
import shlex
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ha_inventory.inventory import build_report, parse_layer_metadata, read_upstream_integrations

from .commands import (
    CommandRunner,
    WorkflowBlocked,
    _git_output,
    _run,
    _run_in_setup,
    _run_logged,
    _stop_if_blocked,
)
from .constants import (
    CORE_RECIPE,
    CORE_RECIPE_RELATIVE,
    CORE_SOURCE_RELATIVE,
    _verify_local_source_mapping,
)
from .metadata import (
    _add_new_regular_tests,
    _add_resolvable_integrations,
    _reconcile_core_recipe,
    _reconcile_manifest_integration_dependencies,
    _remove_removed_integrations,
    _replace_integration_dependencies,
)
from .providers import (
    _check_recipe_output_package,
    _parse_active_recipe_versions,
    _parse_devtool_workspace_recipes,
    _provider_plan_actions,
    _required_recipe_versions,
    _stage_insufficient_providers,
)
from .refresh import try_refresh_current_release
from .reporting import (
    RunLog,
    _append_report_results,
    _ensure_fresh_artifacts,
    _prepare_run_log,
    _unsupported_integration_details,
)
from .validation import _run_dependency_ptests, _run_image_runtime_tests, _verify_wrapper
from .workspace import (
    _existing_stage_matches,
    _load_upgrade_state,
    _redirect_staged_integration_requires,
    _staged_integration_metadata_paths,
    _staged_source_matches_release,
    resolve_release_commit,
)


def run_upgrade(
    *,
    release: str,
    layer_dir: Path,
    setup_dir: Path,
    wrapper: str,
    target: str,
    dependency_ptest_helper: Path | None = None,
    image_test_helper: Path | None = None,
    integration_ptest_helper: Path | None = None,
    runner: CommandRunner = _run,
) -> int:
    """Refresh an existing release or run the fail-fast staged upgrade.

    Inputs: release, layer/wrapper paths, target, optional test helpers, and runner.
    Returns: the workflow exit code; preserves staged work and writes run logs.
    """
    refresh_log = RunLog(release=release)
    try:
        refreshed = try_refresh_current_release(
            release=release,
            layer_dir=layer_dir,
            setup_dir=setup_dir,
            wrapper=wrapper,
            target=target,
            runner=runner,
            log=refresh_log,
        )
    except WorkflowBlocked as error:
        if not refresh_log.refresh_inventory:
            refresh_log.refresh_blockers.extend(error.blockers)
        print(f"STOPPED: {error}", file=sys.stderr, flush=True)
        refresh_result = 1
    except KeyboardInterrupt:
        refresh_log.refresh_blockers.append("Refresh interrupted.")
        print("\nInterrupted.", file=sys.stderr, flush=True)
        refresh_result = 130
    except (OSError, RuntimeError, ValueError) as error:
        refresh_log.refresh_blockers.append(str(error))
        print(f"ERROR: {error}", file=sys.stderr, flush=True)
        refresh_result = 1
    else:
        refresh_result = 0 if refreshed else None
    if refresh_result is not None:
        _, log_path = _ensure_fresh_artifacts(layer_dir, release)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(refresh_log.render_refresh(), encoding="utf-8")
        print(f"Wrote integration refresh log: {log_path}", flush=True)
        return refresh_result
    return UpgradeWorkflow(
        release=release,
        layer_dir=layer_dir,
        setup_dir=setup_dir,
        wrapper=wrapper,
        target=target,
        dependency_ptest_helper=dependency_ptest_helper,
        image_test_helper=image_test_helper,
        integration_ptest_helper=integration_ptest_helper,
        runner=runner,
    ).run()


@dataclass
class UpgradeWorkflow:
    """UpgradeWorkflow state and operations for one upgrade run."""

    release: str
    layer_dir: Path
    setup_dir: Path
    wrapper: str
    target: str
    dependency_ptest_helper: Path | None = None
    image_test_helper: Path | None = None
    integration_ptest_helper: Path | None = None
    runner: CommandRunner = _run

    def run(self) -> int:
        """Execute all upgrade gates and retain actionable failure diagnostics.

        Inputs: this workflow's release, wrapper, helper, and runner settings.
        Returns: zero on validated completion, one on failure, or 130 on interruption.
        """
        log = RunLog(release=self.release)
        report_path: Path | None = None
        log_path: Path | None = None
        metadata_changes: list[str] = []
        blockers: list[str] = []
        try:
            if self.dependency_ptest_helper is not None:
                self.dependency_ptest_helper = self.dependency_ptest_helper.expanduser().resolve()
                if not self.dependency_ptest_helper.is_file():
                    raise FileNotFoundError(
                        f"Dependency ptest helper not found: {self.dependency_ptest_helper}"
                    )
            if self.image_test_helper is not None:
                self.image_test_helper = self.image_test_helper.expanduser().resolve()
                if not self.image_test_helper.is_file():
                    raise FileNotFoundError(
                        f"Image test helper not found: {self.image_test_helper}"
                    )
            if self.integration_ptest_helper is not None:
                self.integration_ptest_helper = self.integration_ptest_helper.expanduser().resolve()
                if not self.integration_ptest_helper.is_file():
                    raise FileNotFoundError(
                        f"Integration ptest helper not found: {self.integration_ptest_helper}"
                    )
            report_path, log_path = _ensure_fresh_artifacts(self.layer_dir, self.release)
            log.planned_actions.extend(
                [
                    f"Resolve Home Assistant Core release {self.release} to an exact upstream commit.",
                    f"Verify wrapper {self.wrapper} at {self.setup_dir} and image target {self.target}.",
                    f"Run Home Assistant component integration ptests for {self.target}.",
                ]
            )
            _prepare_run_log(log_path)
            if self.integration_ptest_helper is None:
                raise RuntimeError("Home Assistant component integration ptest helper is required")
            # 1. Validate the caller's existing setup before changing workspace files.
            revision, layer_paths = self._preflight(log)
            core = self._stage_core(revision, log, metadata_changes)
            inventory, staged_dependencies = self._reconcile(
                core, revision, layer_paths, log, metadata_changes
            )
            self._validate(staged_dependencies, log)
            return self._publish(staged_dependencies, inventory, metadata_changes, report_path, log)
        except KeyboardInterrupt:
            log.outcomes.append(
                "Interrupted by user; no later gates ran and staged workspace edits were preserved."
            )
            log.open_tasks.append(
                "Resume the same release task; compatible Core/provider workspaces will be reused."
            )
            print(
                "\nInterrupted. Staged workspace edits were preserved.", file=sys.stderr, flush=True
            )
            return_code = 130
        except WorkflowBlocked as error:
            blockers.extend(error.blockers)
            log.outcomes.append(
                f"Stopped after {error.phase}; returned control for user action. "
                "Staged workspace changes were preserved; rerun after resolving the blocker."
            )
            log.outcomes.extend(f"BLOCKED: {blocker}" for blocker in error.blockers)
            print(f"STOPPED: {error}", file=sys.stderr, flush=True)
            return_code = 1
        except (OSError, RuntimeError, ValueError, FileExistsError) as error:
            blockers.append(str(error))
            log.outcomes.append("Upgrade stopped; no later gates were run.")
            log.outcomes.extend(f"BLOCKED: {blocker}" for blocker in blockers)
            log.open_tasks.extend(blockers)
            print(f"ERROR: {error}", file=sys.stderr)
            return_code = 1
        finally:
            log.open_tasks.extend(blockers)
            if log_path is not None:
                log_path.parent.mkdir(parents=True, exist_ok=True)
                log_path.write_text(log.render(), encoding="utf-8")
        return return_code

    def _preflight(self, log: RunLog) -> tuple[str, list[Path]]:
        """Check the release, local mapping, active layers, and target.

        Inputs: mutable run log and this workflow's configuration.
        Returns: upstream release commit and active layer paths; blockers raise.
        """
        blockers: list[str] = []
        print("[phase] Preflight release, mapping, wrapper layers, and target", flush=True)
        _verify_local_source_mapping(self.layer_dir)
        revision = resolve_release_commit(self.release, self.layer_dir, self.runner)
        log.revision = revision
        log.outcomes.append(f"Preflight resolved {self.release} to {revision}.")
        print(f"Upgrade release: {self.release} ({revision})")
        print(f"Wrapper: {self.wrapper} at {self.setup_dir}; target: {self.target}")
        layer_paths, target_blockers = _verify_wrapper(
            self.layer_dir,
            self.setup_dir,
            self.wrapper,
            self.target,
            self.runner,
            log,
        )
        blockers.extend(target_blockers)
        _stop_if_blocked(blockers, "Preflight")

        return revision, layer_paths

    def _stage_core(
        self, revision: str, log: RunLog, metadata_changes: list[str]
    ) -> tuple[Path, Path, Path, Path]:
        """Stage or safely resume Core and redirect its copied metadata.

        Inputs: release commit, mutable run log, and accumulated metadata diff.
        Returns: source, staged recipe, integration include, and test include paths.
        """
        workspace_status = _run_logged(
            "Inspect devtool workspace before upgrade",
            "devtool status",
            self.setup_dir,
            self.runner,
            log,
        )
        if workspace_status.returncode:
            raise RuntimeError("Could not inspect devtool workspace")
        # 2. Reuse only a matching release plus declared patches. Never reset an
        # incompatible workspace or overwrite user source changes to force reuse.
        source_dir = self.setup_dir / CORE_SOURCE_RELATIVE
        staged_recipe = (
            self.setup_dir / CORE_RECIPE_RELATIVE / f"python3-homeassistant_{self.release}.bb"
        )
        if _existing_stage_matches(
            source_dir, revision, staged_recipe, self.layer_dir, self.runner
        ):
            log.recipe(CORE_RECIPE).devtool_upgrade = "resumed staged upgrade"
            log.outcomes.append(
                "Reused the matching staged Core source; devtool upgrade was not repeated."
            )
        else:
            print("[phase] Stage Home Assistant Core with devtool", flush=True)
            if source_dir.exists() or staged_recipe.exists():
                raise RuntimeError(
                    f"An incompatible devtool workspace already exists for {CORE_RECIPE}; "
                    "preserving it and stopping before devtool upgrade"
                )
            upgrade_command = (
                f"devtool upgrade {CORE_RECIPE} --version {shlex.quote(self.release)} "
                f"--srcrev {shlex.quote(revision)} --srcbranch master"
            )
            upgraded = _run_logged(
                "Stage Core release", upgrade_command, self.setup_dir, self.runner, log
            )
            if upgraded.returncode:
                log.recipe(CORE_RECIPE).devtool_upgrade = f"failed (exit {upgraded.returncode})"
                raise RuntimeError("devtool upgrade failed; staged files were left untouched")
            log.recipe(CORE_RECIPE).devtool_upgrade = f"passed (to {self.release})"

        actual_revision = _git_output(["rev-parse", "HEAD"], source_dir, self.runner)
        if not _staged_source_matches_release(
            source_dir,
            revision,
            staged_recipe,
            self.layer_dir,
            self.runner,
        ):
            raise RuntimeError(
                f"Staged source is not the requested release plus declared recipe patches: "
                f"expected {revision}, workspace HEAD is {actual_revision}"
            )
        log.outcomes.append(
            f"Verified upstream source commit {revision}; workspace HEAD {actual_revision} contains only recipe patches."
        )
        recipe_candidates = (self.setup_dir / CORE_RECIPE_RELATIVE).glob(
            f"{CORE_RECIPE}_{self.release}.bb"
        )
        recipe_candidates = list(recipe_candidates)
        if len(recipe_candidates) != 1:
            raise RuntimeError(
                f"Expected one staged {CORE_RECIPE}_{self.release}.bb recipe, found {len(recipe_candidates)}"
            )
        staged_recipe = recipe_candidates[0]
        integrations_file, tests_file = _staged_integration_metadata_paths(self.setup_dir)
        staged_recipe_before = _redirect_staged_integration_requires(staged_recipe)
        staged_recipe_after = staged_recipe.read_text(encoding="utf-8")
        metadata_changes.extend(
            line.rstrip("\n")
            for line in difflib.unified_diff(
                staged_recipe_before.splitlines(keepends=True),
                staged_recipe_after.splitlines(keepends=True),
                fromfile=f"{CORE_RECIPE} staged recipe before",
                tofile=f"{CORE_RECIPE} staged recipe after",
            )
        )
        # 3. Read upstream once and reconcile staged Core/runtime/test metadata.
        # Inventory the layer baseline before applying deterministic removals.
        return source_dir, staged_recipe, integrations_file, tests_file

    def _reconcile(
        self,
        core: tuple[Path, Path, Path, Path],
        revision: str,
        layer_paths: list[Path],
        log: RunLog,
        metadata_changes: list[str],
    ) -> tuple[str, list[tuple[str, Path | None]]]:
        """Reconcile Core/integration metadata and stage insufficient providers.

        Inputs: staged Core paths, release commit, active layers, log, and diff list.
        Returns: baseline inventory Markdown and staged dependency/owner pairs.
        """
        source_dir, staged_recipe, integrations_file, tests_file = core
        upstream_integrations, upstream_test_domains, source_errors = read_upstream_integrations(
            source_dir
        )
        supported, current_dependencies, listed_tests = parse_layer_metadata(
            integrations_file.read_text(encoding="utf-8"),
            tests_file.read_text(encoding="utf-8"),
        )
        new_integration_errors: dict[str, list[str]] = {}
        blocking_source_errors = []
        for error in source_errors:
            domain, separator, detail = error.partition(": ")
            if separator and domain in upstream_integrations and domain not in supported:
                new_integration_errors.setdefault(domain, []).append(detail)
            else:
                blocking_source_errors.append(error)
        _stop_if_blocked(blocking_source_errors, "Read upstream integration metadata")
        print("[phase] Query providers and reconcile Core/integration metadata", flush=True)
        recipe_catalog = _run_in_setup(self.setup_dir, "bitbake -s", self.runner)
        log.record("Query active recipe catalog", ["bitbake", "-s"], recipe_catalog)
        if recipe_catalog.returncode:
            raise RuntimeError("Could not query active recipe versions")
        active_recipes = _parse_active_recipe_versions(recipe_catalog.stdout or "")
        core_recipe_before = staged_recipe.read_text(encoding="utf-8")
        core_reconciliation_blockers = _reconcile_core_recipe(
            staged_recipe, source_dir, active_recipes
        )
        core_recipe_after = staged_recipe.read_text(encoding="utf-8")
        metadata_changes.extend(
            line.rstrip("\n")
            for line in difflib.unified_diff(
                core_recipe_before.splitlines(keepends=True),
                core_recipe_after.splitlines(keepends=True),
                fromfile=f"{CORE_RECIPE} before",
                tofile=f"{CORE_RECIPE} after",
            )
        )
        _stop_if_blocked(core_reconciliation_blockers, "Reconcile Core requirements")
        inventory = build_report(self.layer_dir, source_dir, self.release, revision).replace(
            "This is a report-only comparison. No BitBake metadata was changed.",
            "This inventory captures upstream differences before workflow reconciliation.",
        )
        integration_before = integrations_file.read_text(encoding="utf-8")
        tests_before = tests_file.read_text(encoding="utf-8")
        image_integrations_file = (
            self.layer_dir / "recipes-homeassistant/images/homeassistant-integrations.inc"
        )
        image_integrations_before = image_integrations_file.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory(prefix="ha-image-metadata-") as temp_dir:
            staged_image_file = Path(temp_dir) / image_integrations_file.name
            staged_image_file.write_text(image_integrations_before, encoding="utf-8")
            removed_integrations = _remove_removed_integrations(
                integrations_file,
                tests_file,
                staged_image_file,
                set(upstream_integrations),
            )
            image_integrations_after = staged_image_file.read_text(encoding="utf-8")
        reconciled_supported = supported - set(removed_integrations)
        checked_output_packages: dict[str, str | None] = {}

        def output_package_error(recipe: str) -> str | None:
            """Memoize output-package validation across integration requirements.

            Inputs: recipe name and the enclosing wrapper/log context.
            Returns: a cached mismatch diagnostic or None for a valid provider.
            """
            if recipe not in checked_output_packages:
                checked_output_packages[recipe] = _check_recipe_output_package(
                    recipe, self.setup_dir, self.runner, log
                )
            return checked_output_packages[recipe]

        added_integrations, skipped_integrations = _add_resolvable_integrations(
            integrations_file,
            source_dir,
            upstream_integrations,
            reconciled_supported,
            active_recipes,
            output_package_error,
            new_integration_errors,
        )
        log.unsupported_integrations = _unsupported_integration_details(
            source_dir, skipped_integrations
        )
        reconciled_supported |= added_integrations
        if added_integrations:
            log.outcomes.append(
                "Staged new integration dependency packages (not added to the image): "
                + ", ".join(sorted(added_integrations))
                + "."
            )
        for domain, reasons in skipped_integrations.items():
            log.open_tasks.append(f"Integration {domain} was not packaged: " + "; ".join(reasons))
        removed_dependencies = sum(
            len(set(current_dependencies.get(domain, {})) - set(upstream_integrations[domain]))
            for domain in (reconciled_supported - added_integrations) & upstream_integrations.keys()
        )
        reconciliation_blockers = _replace_integration_dependencies(
            integrations_file,
            upstream_integrations,
            reconciled_supported,
            active_recipes,
        )
        _stop_if_blocked(reconciliation_blockers, "Reconcile integration dependencies")
        _stop_if_blocked(
            _reconcile_manifest_integration_dependencies(
                integrations_file, source_dir, reconciled_supported
            ),
            "Reconcile required integration packages",
        )
        required_versions = _required_recipe_versions(
            upstream_integrations,
            reconciled_supported,
            staged_recipe,
        )
        log.planned_actions.extend(_provider_plan_actions(required_versions, active_recipes))
        staged_dependencies, provider_blockers = _stage_insufficient_providers(
            required_versions,
            active_recipes,
            self.setup_dir,
            self.release,
            layer_paths,
            self.runner,
            log,
        )
        _stop_if_blocked(provider_blockers, "Stage dependency providers")
        workspace_status = _run_logged(
            "Recheck devtool workspace after staging",
            "devtool status",
            self.setup_dir,
            self.runner,
            log,
        )
        if workspace_status.returncode:
            raise RuntimeError("Could not recheck devtool workspace after staging")
        workspace_recipes = _parse_devtool_workspace_recipes(workspace_status.stdout or "")
        workspace_dependency_recipes = workspace_recipes - {CORE_RECIPE}
        staged_by_name = dict(staged_dependencies)
        upgrade_state = _load_upgrade_state(self.setup_dir, self.release)
        staged_state = upgrade_state.get("staged_dependencies", {})
        for recipe in sorted(workspace_dependency_recipes):
            if recipe in staged_by_name:
                continue
            owner: Path | None = None
            if isinstance(staged_state, dict):
                state_entry = staged_state.get(recipe)
                if isinstance(state_entry, dict):
                    recorded_owner = state_entry.get("owner")
                    if isinstance(recorded_owner, str):
                        candidate_owner = Path(recorded_owner).resolve()
                        if candidate_owner in layer_paths:
                            owner = candidate_owner
            staged_by_name[recipe] = owner
            log.recipe(
                recipe
            ).devtool_upgrade = "existing workspace recipe; included for validation"
            log.outcomes.append(f"Added workspace recipe {recipe} to dependency validation.")
            if owner is None:
                log.open_tasks.append(
                    f"Review the owner and destination layer for workspace recipe {recipe}; "
                    "after successful validation and review, run "
                    f"`devtool finish {shlex.quote(recipe)} <destination-layer>` in the selected "
                    "build environment. Do not move workspace files manually."
                )
        staged_dependencies = sorted(staged_by_name.items())
        if staged_dependencies:
            log.planned_actions.append(
                "Compile workspace dependency recipes and run their available fast/slow ptests: "
                + ", ".join(recipe for recipe, _owner in staged_dependencies)
                + "."
            )
        _add_new_regular_tests(
            tests_file,
            upstream_test_domains & reconciled_supported,
            listed_tests,
        )
        for path, before, label in (
            (integrations_file, integration_before, "integrations.inc"),
            (tests_file, tests_before, "integrations-tests.inc"),
            (
                image_integrations_file,
                image_integrations_before,
                "homeassistant-integrations.inc",
            ),
        ):
            after = (
                image_integrations_after
                if path == image_integrations_file
                else path.read_text(encoding="utf-8")
            )
            metadata_changes.extend(
                line.rstrip("\n")
                for line in difflib.unified_diff(
                    before.splitlines(keepends=True),
                    after.splitlines(keepends=True),
                    fromfile=f"{label} before",
                    tofile=f"{label} after",
                )
            )
        if image_integrations_after != image_integrations_before:
            if image_integrations_file.read_text(encoding="utf-8") != image_integrations_before:
                raise RuntimeError(
                    f"Image integration metadata changed during reconciliation: {image_integrations_file}"
                )
            image_integrations_file.write_text(image_integrations_after, encoding="utf-8")
        if removed_integrations:
            log.outcomes.append(
                "Removed integrations absent from upstream manifests and their Core package, test, "
                "and image metadata: " + ", ".join(removed_integrations) + "."
            )
        if removed_dependencies:
            log.outcomes.append(
                f"Removed {removed_dependencies} per-integration package dependencies no longer listed "
                "in upstream manifests."
            )
        log.outcomes.append(
            "Reconciled supported integration package dependencies to upstream manifests."
        )
        log.outcomes.append(
            "Reconciled staged Core runtime and ptest requirements from pyproject.toml and requirements_test.txt."
        )
        if upstream_test_domains & reconciled_supported - listed_tests:
            log.outcomes.append(
                "Added newly detected supported integration tests to the regular test list."
            )
        if reconciled_supported & (listed_tests - upstream_test_domains):
            log.outcomes.append(
                "Existing integration test entries absent upstream were preserved for manual review."
            )

        # 4. Compile and test providers before the expensive Core/image builds.
        # Unsupported ptests are explicit coverage gaps, never implied passes.
        return inventory, staged_dependencies

    def _validate(self, staged_dependencies: list[tuple[str, Path | None]], log: RunLog) -> None:
        """Require dependency, Core, component, and image validation in order.

        Inputs: staged dependency/owner pairs and mutable run log.
        Returns: None; raises at the first blocking gate, preserving staged work.
        """
        blockers: list[str] = []
        print("[phase] Build changed dependency recipes", flush=True)
        compilation_results: dict[str, bool] = {}
        for recipe, _ in staged_dependencies:
            compile_result = _run_logged(
                f"Compile {recipe}",
                f"bitbake {shlex.quote(recipe)}",
                self.setup_dir,
                self.runner,
                log,
            )
            passed = compile_result.returncode == 0
            compilation_results[recipe] = passed
            log.recipe(recipe).compilation = (
                "passed" if passed else f"failed (exit {compile_result.returncode})"
            )
            if not passed:
                blockers.append(f"Compilation failed for {recipe}")
                _stop_if_blocked(blockers, f"Compile {recipe}")

        print("[phase] Run ptests for changed providers in fast/slow groups", flush=True)
        dependency_ptest_blockers = _run_dependency_ptests(
            staged_dependencies,
            self.layer_dir,
            self.setup_dir,
            self.runner,
            log,
            compilation_results,
            [recipe for recipe in log.recipe_status if recipe != CORE_RECIPE],
            self.dependency_ptest_helper,
            self.wrapper,
        )
        if dependency_ptest_blockers:
            blockers.extend(dependency_ptest_blockers)
            _stop_if_blocked(dependency_ptest_blockers, "Run dependency ptests")

        # 5. Only validated dependencies reach Core and image validation.
        # A successful recipe build alone does not validate the assembled image.
        print("[phase] Build Core recipe and selected image", flush=True)
        core_compile = _run_logged(
            f"Compile {CORE_RECIPE}",
            f"bitbake {CORE_RECIPE}",
            self.setup_dir,
            self.runner,
            log,
        )
        core_compiled = core_compile.returncode == 0
        compilation_results[CORE_RECIPE] = core_compiled
        log.recipe(CORE_RECIPE).compilation = (
            "passed" if core_compiled else f"failed (exit {core_compile.returncode})"
        )
        if not core_compiled:
            blockers.append(f"Compilation failed for {CORE_RECIPE}")
            _stop_if_blocked(blockers, f"Compile {CORE_RECIPE}")

        core_ptest_blockers = _run_dependency_ptests(
            [(CORE_RECIPE, self.layer_dir)],
            self.layer_dir,
            self.setup_dir,
            self.runner,
            log,
            compilation_results,
            [CORE_RECIPE],
            self.dependency_ptest_helper,
            self.wrapper,
            required=True,
        )
        _stop_if_blocked(core_ptest_blockers, "Run Core ptest image")
        log.outcomes.append(
            "Core ptest image passed; this is the configured ptest suite, not complete Home Assistant regression coverage."
        )

        integration_ptest_command = shlex.join(
            [
                "bash",
                str(self.integration_ptest_helper),
                "--setup-dir",
                str(self.setup_dir),
                "--wrapper",
                self.wrapper,
                "--target",
                self.target,
            ]
        )
        integration_ptest = _run_logged(
            "Run Home Assistant component integration ptests",
            integration_ptest_command,
            self.setup_dir,
            self.runner,
            log,
        )
        if integration_ptest.returncode:
            log.outcomes.append(
                "Home Assistant component integration ptests failed "
                f"for {self.target} (exit {integration_ptest.returncode})."
            )
            _stop_if_blocked(
                [f"Component integration ptests failed for {self.target}"],
                "Run Home Assistant component integration ptests",
            )
        log.outcomes.append(
            f"Home Assistant component integration ptests passed for {self.target}."
        )

        log.recipe(self.target).devtool_upgrade = "not applicable (image target)"
        log.recipe(self.target).ptest_present = "not applicable (image target)"
        log.recipe(self.target).ptest_passed = "not applicable (image target)"
        if self.image_test_helper is not None:
            image_build_command = shlex.join(
                [
                    "bash",
                    str(self.image_test_helper),
                    "--wrapper",
                    self.wrapper,
                    "--setup-dir",
                    str(self.setup_dir),
                    "--target",
                    self.target,
                    "--mode",
                    "base",
                ]
            )
            image_build = _run_logged(
                f"Build image {self.target}", image_build_command, self.setup_dir, self.runner, log
            )
            log.recipe(self.target).compilation = (
                "passed"
                if image_build.returncode == 0
                else f"failed (exit {image_build.returncode})"
            )
            image_blockers = (
                [f"Image build or runtime validation failed for {self.target}"]
                if image_build.returncode
                else []
            )
        else:
            image_blockers = _run_image_runtime_tests(self.target, self.setup_dir, self.runner, log)
        _stop_if_blocked(image_blockers, f"Validate image {self.target}")
        log.outcomes.append(
            f"Image runtime validation passed for {self.target}; Core ptests ran separately."
        )

        log.open_tasks.append(
            "Review Core test coverage: the configured ptest suite is not complete Home Assistant regression coverage."
        )

        # 6. Publish a review-ready result only after all gates pass. Ownership
        # determines suggested destinations; devtool finish is never executed.

    def _publish(
        self,
        staged_dependencies: list[tuple[str, Path | None]],
        inventory: str,
        metadata_changes: list[str],
        report_path: Path,
        log: RunLog,
    ) -> int:
        """Write review artifacts without finishing any devtool workspace.

        Inputs: staged dependencies, inventory, metadata diff, report path, and log.
        Returns: zero after writing the report and suggested manual finish commands.
        """
        log.outcomes.append(
            "Required builds and available ptests passed; upgrade is ready for manual review."
        )
        log.outcomes.append(
            "No devtool finish command was run; staged recipe workspaces remain available for review."
        )
        review_actions = [
            f"source {shlex.quote(str(self.setup_dir / 'build/init-build-env'))} && "
            f"devtool finish {shlex.quote(recipe)} {shlex.quote(str(owner))}"
            for recipe, owner in staged_dependencies
            if owner is not None
        ]
        review_actions.append(
            f"source {shlex.quote(str(self.setup_dir / 'build/init-build-env'))} && "
            f"devtool finish {CORE_RECIPE} {shlex.quote(str(self.layer_dir))}"
        )
        log.manual_actions = review_actions
        log.planned_actions.extend(f"After review, run `{command}`." for command in review_actions)
        report_path.write_text(
            _append_report_results(inventory, log, [], metadata_changes, review_actions),
            encoding="utf-8",
        )
        return 0
