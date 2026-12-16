#!/usr/bin/env python3
"""Git-only recipe change detection and branch validation baselines."""

import hashlib
import json
import posixpath
import re
import subprocess
from pathlib import Path, PurePosixPath

POLICY = 2


def git(repo: Path, *args: str) -> str:
    """Run a checked Git command.

    Inputs: repository directory and Git arguments.
    Returns: stripped standard output; command failures propagate.
    """
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def checkout_revision(repo: Path) -> str:
    """Identify a clean tracked checkout.

    Inputs: repository directory.
    Returns: HEAD's commit ID; raises if tracked files are modified.
    """
    if git(repo, "status", "--porcelain", "--untracked-files=no", "--ignore-submodules"):
        raise RuntimeError("CI requires a clean tracked Home Assistant checkout")
    return git(repo, "rev-parse", "HEAD")


def is_ancestor(repo: Path, older: str, newer: str) -> bool:
    """Check commit ancestry without hiding Git errors.

    Inputs: repository and older/newer commit IDs.
    Returns: whether older is an ancestor of newer.
    """
    result = subprocess.run(
        ["git", "-C", str(repo), "merge-base", "--is-ancestor", older, newer],
        check=False,
    )
    if result.returncode not in (0, 1):
        result.check_returncode()
    return result.returncode == 0


def find_baseline(repo: Path, directory: Path, scope: dict, revision: str) -> dict | None:
    """Find a compatible validated ancestor and reject superseded runs.

    Inputs: repository, baseline directory, validation scope, and current revision.
    Returns: this branch's baseline or the nearest available ancestor, if any.
    """
    candidates = []
    paths = sorted(directory.glob("*.json")) + sorted((directory / "history").glob("*.json"))
    for path in paths:
        try:
            baseline = json.loads(path.read_text())
        except json.JSONDecodeError:
            print(f"Ignoring invalid baseline: {path.name}", flush=True)
            continue
        if not isinstance(baseline, dict) or baseline.get("policy") != POLICY:
            continue
        previous_scope = baseline.get("scope", {})
        if not isinstance(previous_scope, dict) or any(
            previous_scope.get(key) != scope[key] for key in ("repository", "configuration")
        ):
            continue
        previous = baseline.get("revision")
        if not isinstance(previous, str) or not re.fullmatch(r"[0-9a-f]{40,64}", previous):
            continue
        available = subprocess.run(
            ["git", "-C", str(repo), "cat-file", "-e", f"{previous}^{{commit}}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if available.returncode:
            continue
        if not is_ancestor(repo, previous, revision):
            if (
                path.parent == directory
                and previous_scope == scope
                and is_ancestor(repo, revision, previous)
            ):
                tip = git(repo, "ls-remote", "--exit-code", "origin", scope["ref"]).split()[0]
                if tip != revision:
                    raise RuntimeError("Superseded run: this branch already validated a descendant")
            continue
        if path.parent == directory and previous_scope == scope:
            return baseline
        distance = int(git(repo, "rev-list", "--count", f"{previous}..{revision}"))
        candidates.append((distance, baseline))
    return min(candidates, key=lambda item: item[0])[1] if candidates else None


def recipe_name(path: str) -> str:
    """Extract a recipe name from a Git metadata path.

    Inputs: a recipe or append path, optionally containing a version suffix.
    Returns: the unversioned recipe name.
    """
    return PurePosixPath(path).stem.split("_", 1)[0]


def recipe_changes(repo: Path, revision: str, changed: list[str]) -> list[str]:
    """Map changed metadata and recipe-local files to recipe names.

    Inputs: repository, current revision, and changed Git paths.
    Returns: sorted affected recipes, following literal include/require chains.
    """
    files = git(repo, "ls-tree", "-r", "--name-only", revision).splitlines()
    recipes = [name for name in files if name.endswith((".bb", ".bbappend"))]
    affected = set()
    changed_set = set(changed)
    for name in changed:
        path = PurePosixPath(name)
        if path.suffix in (".bb", ".bbappend"):
            affected.add(recipe_name(name))
        for recipe in recipes:
            candidate = PurePosixPath(recipe)
            # Recipe-local patches, runners, files/, and named .inc files.
            if candidate.parent in path.parents and (
                path.relative_to(candidate.parent).parts[0] in (recipe_name(recipe), "files")
                or path.name == f"{recipe_name(recipe)}.inc"
                or path.name.startswith(f"{recipe_name(recipe)}-")
                and path.suffix == ".inc"
            ):
                affected.add(recipe_name(recipe))
    # Follow shared require/include chains in checked-in metadata as well.
    includes = []
    if any(name.endswith(".inc") for name in changed):
        result = subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "grep",
                "-I",
                "-E",
                r"^[[:space:]]*(require|include)[[:space:]]+",
                revision,
                "--",
                "*.bb",
                "*.bbappend",
                "*.inc",
            ],
            text=True,
            stdout=subprocess.PIPE,
            check=False,
        )
        if result.returncode not in (0, 1):
            result.check_returncode()
        for line in result.stdout.splitlines():
            _, name, text = line.split(":", 2)
            match = re.match(r"\s*(?:require|include)\s+([^\s#]+)", text)
            if match:
                include = match.group(1)
                parent = str(PurePosixPath(name).parent)
                includes.append(
                    (
                        name,
                        include,
                        posixpath.normpath(
                            include.replace("${THISDIR}", parent)
                            if "${THISDIR}" in include
                            else posixpath.join(parent, include)
                        ),
                    )
                )
    while True:
        added = set()
        for name, include, local in includes:
            if name not in changed_set and (include in changed_set or local in changed_set):
                added.add(name)
        if not added:
            break
        changed_set.update(added)
    affected.update(
        recipe_name(name) for name in changed_set if name.endswith((".bb", ".bbappend"))
    )
    return sorted(affected)


def metadata_objects(repo: Path, revision: str) -> dict[str, str]:
    """Read versioned file identities without opening working-tree files.

    Inputs: repository and revision.
    Returns: Git paths mapped to file-mode and object-ID pairs.
    """
    tree = git(repo, "ls-tree", "-r", revision)
    return {
        fields[3]: f"{fields[0]}:{fields[2]}"
        for line in tree.splitlines()
        if len(fields := line.split(None, 3)) == 4
    }


def recipe_fingerprints(repo: Path, revision: str, recipes: list[str]) -> dict[str, str]:
    """Fingerprint each recipe's own checked-in metadata and local files.

    Inputs: repository, revision, and recipe names.
    Returns: per-recipe SHA-256 digests; BitBake handles transitive dependencies.
    """
    if not recipes:
        return {}
    objects = metadata_objects(repo, revision)
    recipe_paths = [PurePosixPath(name) for name in objects if name.endswith((".bb", ".bbappend"))]
    inputs = {}
    for recipe in recipes:
        paths = [path for path in recipe_paths if recipe_name(str(path)) == recipe]
        inputs[recipe] = {
            name: blob
            for name, blob in objects.items()
            if PurePosixPath(name) in paths
            or any(
                path.parent in PurePosixPath(name).parents
                and (
                    PurePosixPath(name).relative_to(path.parent).parts[0] in (recipe, "files")
                    or PurePosixPath(name).name == f"{recipe}.inc"
                    or PurePosixPath(name).name.startswith(f"{recipe}-")
                    and PurePosixPath(name).suffix == ".inc"
                )
                for path in paths
            )
        }
    return {
        recipe: hashlib.sha256(
            json.dumps([recipe, inputs[recipe]], sort_keys=True).encode()
        ).hexdigest()
        for recipe in recipes
    }


def plan(repo: Path, baseline: dict | None, revision: str) -> dict:
    """Describe accumulated changes since successful image validation.

    Inputs: repository, optional validated baseline, and current revision.
    Returns: the change report used by the existing validation stages.
    """
    changed = []
    if baseline:
        changed = git(
            repo,
            "diff",
            "--no-renames",
            "--name-only",
            baseline["revision"],
            revision,
        ).splitlines()
    reason = (
        "No validated ancestor; check all enabled ptest inputs"
        if baseline is None
        else "Home Assistant build configuration changed; check all enabled ptest inputs"
        if any(
            name == "configurations/homeassistant.conf.json" or name.endswith(".conf")
            for name in changed
        )
        else "Changes since validated ancestor"
    )
    return {
        "reason": reason,
        "baseline_revision": baseline["revision"] if baseline else None,
        "baseline_ptests": baseline.get("enabled_ptests", []) if baseline else [],
        "ptest_results": {},
        "changed_files": changed,
        "recipes": recipe_changes(repo, revision, changed) if changed else [],
    }
