"""Release verification and persistent devtool workspace state."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from pathlib import Path

from .commands import CommandRunner, _git_output
from .constants import CORE_RECIPE_FILES_RELATIVE, CORE_RECIPE_RELATIVE, INTEGRATION_METADATA_FILES


def resolve_release_commit(release: str, cwd: Path, runner: CommandRunner) -> str:
    """Resolve an upstream release tag, peeling annotated tags.

    Inputs: release tag, working directory, and Git command runner.
    Returns: the verified commit ID; raises if no exact tag resolves.
    """
    refs = _git_output(
        [
            "ls-remote",
            "https://github.com/home-assistant/core.git",
            f"refs/tags/{release}",
            f"refs/tags/{release}^{{}}",
        ],
        cwd,
        runner,
    )
    tag_ref = f"refs/tags/{release}"
    revisions = {}
    for line in refs.splitlines():
        fields = line.split()
        if len(fields) == 2 and fields[1] in {tag_ref, f"{tag_ref}^{{}}"}:
            revisions[fields[1]] = fields[0]
    revision = revisions.get(f"{tag_ref}^{{}}", revisions.get(tag_ref))
    if revision is None or not re.fullmatch(r"[0-9a-fA-F]{40,64}", revision):
        raise RuntimeError(f"Home Assistant release tag did not resolve to a commit: {release}")
    return revision


def _upgrade_state_path(setup_dir: Path, release: str) -> Path:
    """Locate release-specific resume state without unsafe filename characters.

    Inputs: setup directory and release identifier.
    Returns: the workspace state JSON path.
    """
    safe_release = re.sub(r"[^A-Za-z0-9._+-]", "_", release)
    return setup_dir / "build/workspace" / f".ha-upgrade-{safe_release}.json"


def _load_upgrade_state(setup_dir: Path, release: str) -> dict[str, object]:
    """Read and validate a release's saved provider staging state.

    Inputs: setup directory and expected release.
    Returns: saved state or initial empty staging state when absent.
    """
    path = _upgrade_state_path(setup_dir, release)
    if not path.is_file():
        return {"release": release, "staged_dependencies": {}}
    state = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(state, dict):
        raise RuntimeError(f"Invalid upgrade state in {path}")
    if state.get("release") != release:
        raise RuntimeError(f"Upgrade state release mismatch in {path}")
    state.setdefault("staged_dependencies", {})
    if not isinstance(state["staged_dependencies"], dict):
        raise RuntimeError(f"Invalid staged_dependencies in {path}")
    return state


def _save_upgrade_state(setup_dir: Path, release: str, state: dict[str, object]) -> None:
    """Atomically save resumable provider staging state.

    Inputs: setup directory, release, and JSON-compatible state mapping.
    Returns: None; replaces the release's state file.
    """
    path = _upgrade_state_path(setup_dir, release)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Replace atomically so an interrupted write cannot corrupt resume state.
    temporary_path = path.with_suffix(".tmp")
    temporary_path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary_path.replace(path)


def _staged_integration_metadata_paths(setup_dir: Path) -> tuple[Path, Path]:
    """Require devtool's copied runtime and component-test metadata.

    Inputs: setup directory containing a staged Core recipe.
    Returns: integration and integration-test include paths, in that order.
    """
    metadata_dir = setup_dir / CORE_RECIPE_RELATIVE / CORE_RECIPE_FILES_RELATIVE
    paths = tuple(metadata_dir / name for name in INTEGRATION_METADATA_FILES)
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise RuntimeError(
            "The devtool workspace is missing copied integration metadata: " + ", ".join(missing)
        )
    return paths[0], paths[1]


def _redirect_staged_integration_requires(recipe_path: Path) -> str:
    """Make staged Core requires consume staged rather than original includes.

    Inputs: staged recipe path with one require per integration include.
    Returns: the original recipe text; writes redirected requires when needed.
    """
    # BBPATH-based requires would still read the original layer includes rather
    # than devtool's copied files, silently ignoring staged reconciliation.
    recipe_text = recipe_path.read_text(encoding="utf-8")
    original = recipe_text
    for name in INTEGRATION_METADATA_FILES:
        pattern = re.compile(rf"(?m)^require\s+.*{re.escape(name)}\s*$")
        matches = list(pattern.finditer(recipe_text))
        if len(matches) != 1:
            raise RuntimeError(
                f"Expected one require for staged {name} in {recipe_path}, found {len(matches)}"
            )
        replacement = f"require ${{THISDIR}}/{CORE_RECIPE_FILES_RELATIVE.as_posix()}/{name}"
        match = matches[0]
        recipe_text = recipe_text[: match.start()] + replacement + recipe_text[match.end() :]
    if recipe_text != original:
        recipe_path.write_text(recipe_text, encoding="utf-8")
    return original


def _discard_pristine_failed_upgrade(
    source_dir: Path,
    requested: str,
    runner: CommandRunner,
) -> str | None:
    """Discard only a clean, unregistered partial tree at devtool's base tag.

    Inputs: partial source directory, requested version, and command runner.
    Returns: a preservation diagnostic or None after safely removing the tree.
    """
    if source_dir.is_symlink():
        return f"Existing source workspace at {source_dir} is a symlink; preserved for review"
    status = runner(
        "git", ["status", "--porcelain", "--untracked-files=all", "--ignored"], source_dir
    )
    if status.returncode:
        return f"Could not inspect existing source workspace at {source_dir}; preserved for review"
    if (status.stdout or "").strip():
        return f"Existing source workspace at {source_dir} has local changes; preserved for review"

    head = runner("git", ["rev-parse", "HEAD"], source_dir)
    base = runner(
        "git", ["rev-parse", "--verify", f"refs/tags/devtool-base-{requested}"], source_dir
    )
    if head.returncode or base.returncode:
        return (
            f"Existing source workspace at {source_dir} is not verifiably at "
            f"devtool-base-{requested}; preserved for review"
        )
    if (head.stdout or "").strip() != (base.stdout or "").strip():
        return (
            f"Existing source workspace at {source_dir} is not at "
            f"devtool-base-{requested}; preserved for review"
        )

    shutil.rmtree(source_dir)
    return None


def _staged_source_matches_release(
    source_dir: Path,
    revision: str,
    recipe_path: Path,
    layer_dir: Path,
    runner: CommandRunner,
) -> bool:
    """Verify a clean workspace contains only the release and declared patches.

    Inputs: source tree, release commit, staged recipe, layer, and command runner.
    Returns: whether reversing declared patches yields the requested release.
    """
    # devtool HEAD includes applied recipe patches, not just the upstream tag.
    # Reuse only a clean tree that equals the release once the declared
    # patches are reversed. Reverse them together, last patch first, in a
    # scratch worktree: checking each one alone against HEAD fails when two
    # patches touch adjacent lines, because the other patch changes the
    # first one's context.
    if not (source_dir / ".git").exists():
        return False
    try:
        ancestor = runner("git", ["merge-base", "--is-ancestor", revision, "HEAD"], source_dir)
        if ancestor.returncode:
            return False
        status = _git_output(["status", "--porcelain"], source_dir, runner)
        if status:
            return False
        recipe_text = recipe_path.read_text(encoding="utf-8")
        patch_names = re.findall(r"file://([^\\\s\"]+\.patch)", recipe_text)
        patch_dir = layer_dir / "recipes-homeassistant/homeassistant/python3-homeassistant"
        patch_paths = [patch_dir / Path(patch_name).name for patch_name in patch_names]
        if not all(patch_path.is_file() for patch_path in patch_paths):
            return False
        with tempfile.TemporaryDirectory(prefix="ha-stage-check-") as scratch:
            worktree = Path(scratch) / "tree"
            added = runner(
                "git", ["worktree", "add", "--detach", "--quiet", str(worktree), "HEAD"], source_dir
            )
            if added.returncode:
                return False
            try:
                for patch_path in reversed(patch_paths):
                    if runner("git", ["apply", "--reverse", str(patch_path)], worktree).returncode:
                        return False
                return not runner("git", ["diff", "--quiet", revision, "--"], worktree).returncode
            finally:
                runner("git", ["worktree", "remove", "--force", str(worktree)], source_dir)
    except RuntimeError:
        return False


def _existing_stage_matches(
    source_dir: Path,
    revision: str,
    recipe_path: Path,
    layer_dir: Path,
    runner: CommandRunner,
) -> bool:
    """Check that an existing staged recipe is resumable for this release.

    Inputs: source tree, release commit, recipe path, layer, and command runner.
    Returns: whether both SRCREV and the patched clean source match.
    """
    if not recipe_path.is_file():
        return False
    recipe_text = recipe_path.read_text(encoding="utf-8")
    srcrev_match = re.search(r'(?m)^SRCREV\s*=\s*"([0-9a-fA-F]+)"', recipe_text)
    return bool(
        srcrev_match
        and srcrev_match.group(1) == revision
        and _staged_source_matches_release(source_dir, revision, recipe_path, layer_dir, runner)
    )
