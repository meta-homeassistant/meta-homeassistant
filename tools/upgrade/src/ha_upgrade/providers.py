"""Dependency provider discovery, staging, and version checks."""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from packaging.version import InvalidVersion, Version

from .commands import CommandRunner, _run_in_setup, _run_logged
from .reporting import RunLog
from .workspace import _discard_pristine_failed_upgrade, _load_upgrade_state, _save_upgrade_state


def _parse_active_recipe_versions(output: str) -> dict[str, str]:
    """Parse Python providers from a BitBake recipe catalog.

    Inputs: bitbake -s output.
    Returns: recipe-to-version mappings without revision suffixes.
    """
    versions: dict[str, str] = {}
    for line in output.splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[0].startswith("python3-"):
            version = fields[1].lstrip(":")
            version = re.sub(r"-r\d+$", "", version)
            versions[fields[0]] = version
    return versions


def _parse_devtool_workspace_recipes(output: str) -> set[str]:
    """Identify staged recipes without treating devtool messages as entries.

    Inputs: devtool status output.
    Returns: the set of workspace recipe names.
    """
    recipes = set()
    for line in output.splitlines():
        match = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9_.+-]*):\s+\S", line)
        if match and match.group(1) not in {"NOTE", "WARNING", "DEBUG"}:
            recipes.add(match.group(1))
    return recipes


def _check_recipe_output_package(
    recipe: str,
    setup_dir: Path,
    runner: CommandRunner,
    log: RunLog,
) -> str | None:
    """Verify a recipe declares an output package matching its name.

    Inputs: recipe, setup directory, command runner, and run log.
    Returns: a mismatch diagnostic or None when the package mapping is usable.
    """

    def get_variable(variable: str) -> str:
        """Read one output-package variable with checked command execution.

        Inputs: BitBake variable name and the enclosing recipe context.
        Returns: the stripped variable value; query failures raise.
        """
        command = shlex.join(
            ["bitbake-getvar", "-r", recipe, "--value", "--ignore-undefined", variable]
        )
        result = _run_in_setup(setup_dir, command, runner)
        log.record(f"Inspect {recipe} {variable}", [command], result)
        if result.returncode:
            raise RuntimeError(
                f"Could not inspect {variable} for {recipe}: {result.stdout or ''}".strip()
            )
        return (result.stdout or "").strip()

    if recipe not in get_variable("PACKAGES").split():
        return f"{recipe} recipe does not declare the matching output package"
    package_name = get_variable(f"PKG:{recipe}")
    if package_name and package_name != recipe:
        return f"{recipe} output package is renamed to {package_name}"
    return None


def _check_provider_versions(
    upstream: dict[str, dict[str, str]],
    supported: set[str],
    active_recipes: dict[str, str],
) -> list[str]:
    """Check that supported integrations have sufficiently new exact providers.

    Inputs: upstream requirements, supported domains, and active recipe versions.
    Returns: sorted unique provider blockers.
    """
    blockers = []
    checked: set[tuple[str, str]] = set()
    for domain in sorted(supported & upstream.keys()):
        for recipe, required in upstream[domain].items():
            key = (recipe, required)
            if key in checked:
                continue
            checked.add(key)
            if recipe not in active_recipes:
                blockers.append(f"No exact active provider for {recipe}")
                continue
            try:
                if Version(active_recipes[recipe]) < Version(required):
                    blockers.append(
                        f"{recipe} provider {active_recipes[recipe]} is below required {required}"
                    )
            except InvalidVersion:
                blockers.append(
                    f"Cannot compare provider version for {recipe}: {active_recipes[recipe]}"
                )
    return sorted(set(blockers))


def _required_recipe_versions(
    upstream: dict[str, dict[str, str]],
    supported: set[str],
    core_recipe_path: Path,
) -> dict[str, str]:
    """Combine the strongest dependency floors from Core and integrations.

    Inputs: upstream requirements, supported domains, and staged Core recipe.
    Returns: recipe-to-minimum-version mappings with PEP 440 normalized
    versions, which is how PyPI names the release files (2026.09.0 is
    published as 2026.9.0).
    """
    required: dict[str, str] = {}
    for domain in supported & upstream.keys():
        for recipe, version in upstream[domain].items():
            if version and (recipe not in required or Version(version) > Version(required[recipe])):
                required[recipe] = str(Version(version))
    for line in core_recipe_path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"\s*(python3-[A-Za-z0-9_.+-]+)\s+\(>=\s*([^)]+)\)", line)
        if not match or match.group(1) == "python3-core":
            continue
        recipe, version = match.groups()
        if recipe not in required or Version(version) > Version(required[recipe]):
            required[recipe] = str(Version(version))
    return required


def _provider_plan_actions(
    required: dict[str, str],
    active_recipes: dict[str, str],
) -> list[str]:
    """Describe which providers can be reused or need staging.

    Inputs: required and active recipe-version mappings.
    Returns: deterministic human-readable plan actions.
    """
    sufficient: list[str] = []
    below_floor: list[str] = []
    unresolved: list[str] = []
    for recipe, requested in sorted(required.items()):
        current = active_recipes.get(recipe)
        if current is None:
            unresolved.append(f"{recipe} (no exact active provider)")
            continue
        try:
            if Version(current) >= Version(requested):
                sufficient.append(recipe)
            else:
                below_floor.append(f"{recipe} ({current} -> {requested})")
        except InvalidVersion:
            unresolved.append(f"{recipe} (unparseable active version {current!r})")

    actions = [f"Inspect version floors for {len(required)} required dependency providers."]
    if sufficient:
        actions.append(
            f"Reuse {len(sufficient)} providers already meeting their version floors; "
            "resume compatible staged workspaces and compile staged providers."
        )
    if below_floor:
        actions.append(
            "Stage providers below their required version, in name order; stop at the first failure: "
            + ", ".join(below_floor)
            + "."
        )
    if unresolved:
        actions.append("Resolve these providers before proceeding: " + ", ".join(unresolved) + ".")
    return actions


def _active_layer_paths(show_layers_output: str) -> list[Path]:
    """Resolve existing layer directories from BitBake's layer listing.

    Inputs: bitbake-layers show-layers output.
    Returns: unique absolute paths, longest first for ownership matching.
    """
    paths = []
    for line in show_layers_output.splitlines():
        fields = line.split()
        path_field = next((field for field in fields if field.startswith("/")), None)
        if path_field:
            candidate = Path(path_field).resolve()
            if candidate.is_dir():
                paths.append(candidate)
    return sorted(set(paths), key=lambda path: len(str(path)), reverse=True)


def _resolve_provider_srcrev(
    recipe: str,
    requested: str,
    setup_dir: Path,
    runner: CommandRunner,
    log: RunLog,
) -> tuple[str | None, str | None, str | None]:
    """Resolve a requested Git-backed provider version without guessing revisions.

    Inputs: recipe, requested version, setup directory, command runner, and log.
    Returns: revision, source branch, and blocker; non-Git recipes need no revision.
    """

    def get_variable(name: str) -> str | None:
        """Read a provider's source metadata and retain query diagnostics.

        Inputs: BitBake variable name and the enclosing provider context.
        Returns: the stripped value, or None after a logged command failure.
        """
        command = f"bitbake-getvar {name} --value --ignore-undefined -r {shlex.quote(recipe)}"
        result = _run_in_setup(setup_dir, command, runner)
        log.record(f"Read {name} for {recipe}", ["bash", "-lc", command], result)
        if result.returncode:
            return None
        return (result.stdout or "").strip()

    current_srcrev = get_variable("SRCREV")
    if current_srcrev is None:
        return None, None, f"Could not inspect SRCREV for {recipe}"
    if not current_srcrev or current_srcrev == "INVALID":
        return None, None, None

    source_uris = get_variable("SRC_URI")
    current_version = get_variable("PV")
    if source_uris is None or current_version is None:
        return None, None, f"Could not inspect Git source metadata for {recipe}"

    git_sources = []
    for source_uri in shlex.split(source_uris):
        source, separator, raw_parameters = source_uri.partition(";")
        if not source.startswith(("git://", "gitsm://")):
            continue
        parameters = {}
        if separator:
            for parameter in raw_parameters.split(";"):
                key, equals, value = parameter.partition("=")
                if equals:
                    parameters[key] = value
        git_sources.append((source, parameters))

    if len(git_sources) != 1:
        return None, None, f"Cannot safely resolve a single Git source and tag for {recipe}"
    source, parameters = git_sources[0]
    if source.startswith("gitsm://"):
        return None, None, f"Cannot safely resolve submodule source revision for {recipe}"
    parsed_source = urlsplit(source)
    protocol = parameters.get("protocol")
    if parsed_source.username or parsed_source.password or protocol != "https":
        return None, None, f"Cannot safely query non-HTTPS Git source for {recipe}"
    tag = parameters.get("tag")
    if not tag or current_version not in tag:
        return None, None, f"Cannot derive the requested Git tag for {recipe} from SRC_URI"
    requested_tag = tag.replace(current_version, requested)
    if requested_tag == tag or any(character.isspace() for character in requested_tag):
        return None, None, f"Cannot derive a safe requested Git tag for {recipe}"

    repository = f"https://{parsed_source.netloc}{parsed_source.path}"
    tag_ref = f"refs/tags/{requested_tag}"
    result = runner(
        "git",
        ["ls-remote", repository, tag_ref, f"{tag_ref}^{{}}"],
        setup_dir,
    )
    log.record(
        f"Resolve upstream revision for {recipe}",
        ["git", "ls-remote", repository, tag_ref, f"{tag_ref}^{{}}"],
        result,
    )
    if result.returncode:
        return None, None, f"Could not query upstream Git tag {requested_tag} for {recipe}"

    revisions = {}
    for line in (result.stdout or "").splitlines():
        fields = line.split()
        if len(fields) == 2 and fields[1] in {tag_ref, f"{tag_ref}^{{}}"}:
            revisions[fields[1]] = fields[0]
    revision = revisions.get(f"{tag_ref}^{{}}", revisions.get(tag_ref))
    if revision is None or not re.fullmatch(r"[0-9a-fA-F]{40,64}", revision):
        return (
            None,
            None,
            f"Upstream Git tag {requested_tag} did not resolve to a commit for {recipe}",
        )

    log.outcomes.append(
        f"Resolved {recipe} version {requested} to upstream tag {requested_tag} at {revision}."
    )
    return revision, parameters.get("branch"), None


def _stage_insufficient_providers(
    required: dict[str, str],
    active_recipes: dict[str, str],
    setup_dir: Path,
    release: str,
    layer_paths: list[Path],
    runner: CommandRunner,
    log: RunLog,
) -> tuple[list[tuple[str, Path | None]], list[str]]:
    """Stage providers that do not yet meet required version floors.

    Inputs: version maps, setup/release, active layers, command runner, and log.
    Returns: staged recipe/owner pairs and blocking diagnostics.
    """
    return ProviderStager(
        setup_dir=setup_dir, release=release, layer_paths=layer_paths, runner=runner, log=log
    ).stage(required=required, active_recipes=active_recipes)


@dataclass
class ProviderStager:
    """ProviderStager state and operations for one upgrade run."""

    setup_dir: Path
    release: str
    layer_paths: list[Path]
    runner: CommandRunner
    log: RunLog

    def stage(
        self, required: dict[str, str], active_recipes: dict[str, str]
    ) -> tuple[list[tuple[str, Path | None]], list[str]]:
        """Stage or resume dependency upgrades without overwriting user work.

        Inputs: required and currently active recipe-version mappings.
        Returns: staged recipe/owner pairs and blockers, saving resumable state.
        """
        staged: list[tuple[str, Path | None]] = []
        newly_staged: list[tuple[str, Path]] = []
        blockers: list[str] = []
        state = _load_upgrade_state(self.setup_dir, self.release)
        staged_state = state["staged_dependencies"]
        if not isinstance(staged_state, dict):
            raise RuntimeError("Invalid staged_dependencies in upgrade state")
        for recipe, requested in sorted(required.items()):
            current = active_recipes.get(recipe)
            if current is None:
                status = self.log.recipe(recipe)
                status.devtool_upgrade = "not attempted (provider missing)"
                status.compilation = "not run"
                status.ptest_present = "unknown"
                status.ptest_passed = "not run"
                blockers.append(
                    f"No exact active provider for {recipe}; recipe alias/source is unresolved"
                )
                break
            try:
                if Version(current) >= Version(requested):
                    state_entry = staged_state.get(recipe)
                    workspace_dir = self.setup_dir / "build/workspace/recipes" / recipe
                    if workspace_dir.is_dir():
                        if isinstance(state_entry, dict):
                            owner = Path(str(state_entry.get("owner", ""))).resolve()
                            if owner in self.layer_paths:
                                staged.append((recipe, owner))
                                self.log.recipe(recipe).devtool_upgrade = "resumed staged upgrade"
                                staged_state[recipe] = {
                                    "owner": str(owner),
                                    "requested": requested,
                                    "status": "staged",
                                }
                                self.log.outcomes.append(
                                    f"Resumed staged provider {recipe} at {current}."
                                )
                            else:
                                blockers.append(
                                    f"Saved owner for staged {recipe} is no longer an active layer"
                                )
                                break
                        else:
                            self.log.recipe(
                                recipe
                            ).devtool_upgrade = (
                                "existing provider accepted (new recipe; no layer owner)"
                            )
                            self.log.outcomes.append(
                                f"Accepted existing {recipe} workspace at {current}; it meets {requested} "
                                "and has no layer owner because it is a new recipe."
                            )
                            staged.append((recipe, None))
                            self.log.open_tasks.append(
                                f"Choose a destination layer for new provider {recipe}; after successful "
                                f"validation and review, run `devtool finish {shlex.quote(recipe)} "
                                "<destination-layer>` in the selected build environment "
                                "(replace <destination-layer> with the chosen layer path). "
                                "devtool finish moves the recipe and associated files into that layer; "
                                "do not move them manually beforehand."
                            )
                    continue
            except InvalidVersion:
                status = self.log.recipe(recipe)
                status.devtool_upgrade = "not attempted (provider version invalid)"
                blockers.append(f"Cannot compare active provider {recipe} version {current!r}")
                break

            workspace_root = self.setup_dir / "build/workspace"
            workspace_recipe = workspace_root / "recipes" / recipe
            workspace_source = workspace_root / "sources" / recipe
            workspace_appends = workspace_root / "appends"
            has_workspace_append = (
                any(workspace_appends.glob(f"{recipe}_*.bbappend"))
                or (workspace_appends / f"{recipe}.bbappend").is_file()
            )
            recipe_status = self.log.recipe(recipe)
            recipe_status.devtool_upgrade = "in progress"
            if workspace_recipe.is_dir() or workspace_source.is_dir():
                state_entry = staged_state.get(recipe)
                if isinstance(state_entry, dict):
                    owner = Path(str(state_entry.get("owner", ""))).resolve()
                    if owner in self.layer_paths:
                        status = state_entry.get("status", "staged")
                        if (
                            status == "staging"
                            and workspace_source.is_dir()
                            and not workspace_recipe.is_dir()
                            and not has_workspace_append
                        ):
                            discard_blocker = _discard_pristine_failed_upgrade(
                                workspace_source,
                                requested,
                                self.runner,
                            )
                            if discard_blocker:
                                recipe_status.devtool_upgrade = "incomplete; workspace preserved"
                                blockers.append(discard_blocker)
                                break
                            self.log.outcomes.append(
                                f"Discarded pristine partial {recipe} source; "
                                "retrying devtool upgrade from a fresh workspace."
                            )
                        elif status == "staging":
                            recipe_status.devtool_upgrade = "incomplete; workspace preserved"
                            blockers.append(
                                f"Existing devtool workspace for {recipe} is registered or cannot be "
                                "identified as a pristine partial upgrade; it is preserved for review"
                            )
                            break
                        else:
                            recipe_status.devtool_upgrade = "existing staged version below required"
                            blockers.append(
                                f"Existing devtool workspace for {recipe} has provider {current} below "
                                f"required {requested}; workspace preserved for manual repair"
                            )
                            break
                    else:
                        recipe_status.devtool_upgrade = "unknown staged workspace; preserved"
                        blockers.append(f"Existing staged {recipe} has no valid recorded owner")
                        break
                else:
                    recipe_status.devtool_upgrade = "unknown staged workspace; preserved"
                    blockers.append(
                        f"Existing {recipe} devtool workspace has no saved owner state; "
                        "workspace preserved and needs ownership review"
                    )
                    break
                if blockers:
                    break
                if workspace_recipe.is_dir() or workspace_source.is_dir():
                    continue
            file_command = (
                f"bitbake-getvar FILE --value --ignore-undefined -r {shlex.quote(recipe)}"
            )
            file_result = _run_in_setup(
                self.setup_dir,
                file_command,
                self.runner,
            )
            self.log.record(
                f"Locate provider owner for {recipe}",
                ["bitbake-getvar", "FILE", "--value", "--ignore-undefined", "-r", recipe],
                file_result,
            )
            if file_result.returncode:
                recipe_status.devtool_upgrade = "failed: provider inspection"
                blockers.append(f"Could not inspect provider recipe {recipe}")
                break
            recipe_file_value = (file_result.stdout or "").strip()
            if not recipe_file_value:
                recipe_status.devtool_upgrade = "failed: recipe path unresolved"
                blockers.append(f"Could not resolve source recipe path for {recipe}")
                break
            recipe_file = Path(recipe_file_value).resolve()
            owner = next(
                (path for path in self.layer_paths if recipe_file.is_relative_to(path)), None
            )
            if owner is None:
                recipe_status.devtool_upgrade = "failed: owner unresolved"
                blockers.append(f"Could not determine owning layer for {recipe} at {recipe_file}")
                break
            srcrev, srcbranch, srcrev_blocker = _resolve_provider_srcrev(
                recipe,
                requested,
                self.setup_dir,
                self.runner,
                self.log,
            )
            if srcrev_blocker:
                recipe_status.devtool_upgrade = "not attempted (source revision unresolved)"
                blockers.append(srcrev_blocker)
                break
            # Record ownership before devtool runs; even a failed upgrade may leave
            # a partial workspace that the next invocation must preserve or inspect.
            staged_state[recipe] = {
                "owner": str(owner),
                "requested": requested,
                "status": "staging",
            }
            _save_upgrade_state(self.setup_dir, self.release, state)
            upgrade_command = (
                f"devtool upgrade {shlex.quote(recipe)} --version {shlex.quote(requested)}"
            )
            if srcrev:
                upgrade_command += f" --srcrev {shlex.quote(srcrev)}"
                # Without the branch devtool refuses a revision reachable from
                # more than one branch of the source repository.
                if srcbranch:
                    upgrade_command += f" --srcbranch {shlex.quote(srcbranch)}"
            upgrade = _run_logged(
                f"Stage dependency recipe {recipe}",
                upgrade_command,
                self.setup_dir,
                self.runner,
                self.log,
            )
            if upgrade.returncode:
                recipe_status.devtool_upgrade = f"failed (exit {upgrade.returncode})"
                blockers.append(
                    f"devtool could not upgrade {recipe} to {requested}; workspace preserved"
                )
                break
            recipe_status.devtool_upgrade = f"passed (to {requested})"
            staged.append((recipe, owner))
            newly_staged.append((recipe, owner))
            staged_state[recipe] = {
                "owner": str(owner),
                "requested": requested,
                "status": "staged",
            }
            _save_upgrade_state(self.setup_dir, self.release, state)

        if newly_staged and not blockers:
            refreshed = _run_in_setup(self.setup_dir, "bitbake -s", self.runner)
            self.log.record("Recheck staged provider versions", ["bitbake", "-s"], refreshed)
            if refreshed.returncode:
                blockers.append("Could not verify staged provider versions")
            else:
                refreshed_recipes = _parse_active_recipe_versions(refreshed.stdout or "")
                for recipe, owner in newly_staged:
                    current = refreshed_recipes.get(recipe)
                    requested = required[recipe]
                    try:
                        if current is None or Version(current) < Version(requested):
                            blockers.append(
                                f"Staged {recipe} provider {current or 'missing'} does not meet {requested}"
                            )
                    except InvalidVersion:
                        blockers.append(f"Cannot compare staged {recipe} version {current!r}")
        return staged, sorted(set(blockers))
