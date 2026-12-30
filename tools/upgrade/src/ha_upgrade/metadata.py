"""Core recipe and integration metadata reconciliation."""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ha_inventory.inventory import (
    parse_layer_metadata,
    read_required_integrations,
)
from packaging.requirements import InvalidRequirement, Requirement
from packaging.version import InvalidVersion, Version

from .constants import (
    CORE_LOCAL_PTEST,
    CORE_LOCAL_RUNTIME,
    INTEGRATION_LOCAL_DEPENDENCIES,
    PTEST_EXCLUDED_PACKAGES,
    PTEST_FRAMEWORK_PACKAGES,
    PTEST_REQUIRED_PRECOMMIT_PACKAGES,
)


def _requirement_floor(raw_requirement: str) -> tuple[str, str]:
    """Convert an unconditional Python requirement into a recipe version floor.

    Inputs: an upstream requirement string.
    Returns: normalized recipe name and strongest lower bound, or an empty bound.
    """
    try:
        requirement = Requirement(raw_requirement)
    except InvalidRequirement as error:
        raise ValueError(
            f"Unsupported Home Assistant requirement {raw_requirement!r}: {error}"
        ) from error
    if requirement.marker is not None or requirement.url is not None:
        raise ValueError(f"Conditional or direct-URL requirement needs review: {raw_requirement}")
    normalized_name = re.sub(r"[-_.]+", "-", requirement.name).lower()
    package = f"python3-{normalized_name}"
    floors = []
    for specifier in requirement.specifier:
        if specifier.operator in {">=", ">", "==", "~="}:
            try:
                floors.append(Version(specifier.version))
            except InvalidVersion as error:
                raise ValueError(
                    f"Unsupported version in requirement {raw_requirement!r}"
                ) from error
        elif specifier.operator not in {"<", "<=", "!="}:
            raise ValueError(f"Unsupported version operator in requirement {raw_requirement!r}")
    floor = str(max(floors)) if floors else ""
    return package, floor


def _read_test_requirements(source_dir: Path) -> list[str]:
    """Read direct test requirements without comments or recursive directives.

    Inputs: Core checkout containing requirements_test.txt.
    Returns: nonempty requirement lines.
    """
    requirements = []
    for raw_line in (source_dir / "requirements_test.txt").read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(("-r ", "-c ")):
            continue
        requirements.append(line)
    return requirements


def _reconcile_core_recipe(
    recipe_path: Path,
    source_dir: Path,
    active_recipes: dict[str, str],
) -> list[str]:
    """Reconcile staged Core runtime and ptest requirements against upstream.

    Inputs: staged recipe, Core checkout, and active provider versions.
    Returns: blockers; updates the recipe only when reconciliation is possible.
    """
    return CoreRecipeReconciler(source_dir=source_dir, active_recipes=active_recipes).reconcile(
        recipe_path=recipe_path
    )


def _remove_removed_integrations(
    integrations_path: Path,
    tests_path: Path,
    image_integrations_path: Path,
    upstream_domains: set[str],
) -> list[str]:
    """Remove obsolete integrations from recipe, test, and image metadata.

    Inputs: integration/test/image include paths and upstream domain names.
    Returns: sorted removed domains; updates all three metadata files.
    """
    integrations_text = integrations_path.read_text(encoding="utf-8")
    supported, _, _ = parse_layer_metadata(integrations_text, "")
    image_integrations_text = image_integrations_path.read_text(encoding="utf-8")
    image_domains = {
        match.group(1).replace("-", "_")
        for match in re.finditer(
            r"(?m)^[ \t]*python3-homeassistant-([a-z0-9][a-z0-9-]*)[ \t]*\\?[ \t]*$",
            image_integrations_text,
        )
    }
    # A resumed workspace may already have lost the Core entries while the
    # image still requests them. Such requests can select an older Core recipe.
    removed = (supported | image_domains) - upstream_domains
    if not removed:
        return []

    integrations_match = re.search(
        r'(?m)^INTEGRATIONS\s*=\s*"\\\n(.*?)^"',
        integrations_text,
        re.DOTALL,
    )
    if not integrations_match:
        raise ValueError("Could not locate the INTEGRATIONS package list")

    def remove_integration_package(match: re.Match[str]) -> str:
        """Filter one package-list entry for a removed integration.

        Inputs: a package-entry regex match and the enclosing removed-domain set.
        Returns: the original entry or an empty replacement.
        """
        domain = match.group(1).replace("-", "_")
        return "" if domain in removed else match.group(0)

    body = re.sub(
        r"(?m)^[ \t]*\$\{PN\}-([a-z0-9][a-z0-9-]*)[ \t]*\\?[ \t]*\n?",
        remove_integration_package,
        integrations_match.group(1),
    )
    integrations_text = (
        integrations_text[: integrations_match.start(1)]
        + body
        + integrations_text[integrations_match.end(1) :]
    )

    def is_removed_metadata(match: re.Match[str]) -> bool:
        """Check whether a dependency stanza belongs to a removed domain.

        Inputs: a metadata regex match and the enclosing removed-domain set.
        Returns: whether the stanza should be removed.
        """
        return match.group(1).replace("-", "_") in removed

    integrations_text = re.sub(
        r'(?m)^[ \t]*RDEPENDS:\$\{PN\}-([a-z0-9][a-z0-9-]*)\s*=\s*"\\\n.*?^"[ \t]*(?:\n|$)',
        lambda match: "" if is_removed_metadata(match) else match.group(0),
        integrations_text,
        flags=re.DOTALL,
    )
    integrations_text = re.sub(
        r'(?m)^[ \t]*ALLOW_EMPTY:\$\{PN\}-([a-z0-9][a-z0-9-]*)\s*=\s*"[^\n]*"(?:\n|$)',
        lambda match: "" if is_removed_metadata(match) else match.group(0),
        integrations_text,
    )

    tests_text = tests_path.read_text(encoding="utf-8")
    tests_text = re.sub(
        r"(?m)^[ \t]*\$\{PN\}-([a-z0-9][a-z0-9-]*)[ \t]*\\?[ \t]*\n?",
        remove_integration_package,
        tests_text,
    )
    image_integrations_text = re.sub(
        r"(?m)^[ \t]*python3-homeassistant-([a-z0-9][a-z0-9-]*)[ \t]*\\?[ \t]*\n?",
        lambda match: "" if match.group(1).replace("-", "_") in removed else match.group(0),
        image_integrations_text,
    )

    # Core/test includes stay in devtool; the image consumes a separate layer
    # include, so that file must be edited directly and included in review.
    integrations_path.write_text(integrations_text, encoding="utf-8")
    tests_path.write_text(tests_text, encoding="utf-8")
    image_integrations_path.write_text(image_integrations_text, encoding="utf-8")
    return sorted(removed)


def _add_resolvable_integrations(
    integrations_path: Path,
    source_dir: Path,
    upstream: dict[str, dict[str, str]],
    supported: set[str],
    active_recipes: dict[str, str],
    output_package_error: Callable[[str], str | None],
    source_errors: dict[str, list[str]] | None = None,
) -> tuple[set[str], dict[str, list[str]]]:
    """Stage new dependency bundles only when their requirements are understood.

    Inputs: metadata/source paths, domain requirements, provider checks, and errors.
    Returns: added domains and skipped-domain reasons; writes safe additions.
    """
    additions: set[str] = set()
    skipped: dict[str, list[str]] = {}
    candidates: dict[str, set[str]] = {}
    existing_packages = {domain.replace("_", "-") for domain in supported}
    reserved_packages = {"dbg", "dev", "doc", "locale", "ptest", "src", "staticdev"}
    for domain in sorted(upstream.keys() - supported):
        reasons = list((source_errors or {}).get(domain, []))
        package = domain.replace("_", "-")
        if not re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)*", domain):
            reasons.append("domain cannot be safely mapped to a package name")
        if package in existing_packages or package in reserved_packages:
            reasons.append(f"package name {package} is already in use or reserved")
        if reasons:
            skipped[domain] = reasons
            continue
        manifest_path = source_dir / "homeassistant/components" / domain / "manifest.json"
        if not manifest_path.is_file():
            skipped[domain] = ["manifest is not in the expected domain directory"]
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("domain") != domain:
            reasons.append("manifest domain does not match its directory")
        dependencies = manifest.get("dependencies", [])
        if not isinstance(dependencies, list) or not all(
            isinstance(dependency, str) for dependency in dependencies
        ):
            reasons.append("invalid integration dependencies")
        for requirement in manifest.get("requirements", []):
            try:
                parsed_requirement = Requirement(requirement)
            except (InvalidRequirement, TypeError) as error:
                reasons.append(f"invalid requirement {requirement!r}: {error}")
                continue
            if parsed_requirement.extras:
                reasons.append(f"requirement extras need review: {requirement}")
        for recipe, required in sorted(upstream[domain].items()):
            current = active_recipes.get(recipe)
            if current is None:
                reasons.append(f"no exact active provider for {recipe} (requires {required})")
                continue
            try:
                if Version(current) < Version(required):
                    reasons.append(f"{recipe} provider {current} is below required {required}")
            except InvalidVersion:
                reasons.append(f"cannot compare {recipe} provider {current!r} with {required!r}")
        if not reasons:
            for recipe in sorted(upstream[domain]):
                error = output_package_error(recipe)
                if error:
                    reasons.append(error)
        if reasons:
            skipped[domain] = reasons
            continue
        candidates[domain] = set(dependencies)
        existing_packages.add(package)

    while True:
        ready = {
            domain
            for domain, dependencies in candidates.items()
            if dependencies <= supported | additions
        }
        if not ready:
            break
        additions.update(ready)
        for domain in ready:
            del candidates[domain]
    for domain, dependencies in candidates.items():
        missing = sorted(dependencies - supported - additions)
        skipped[domain] = ["required integrations not packaged: " + ", ".join(missing)]

    if not additions:
        return additions, skipped

    text = integrations_path.read_text(encoding="utf-8")
    match = re.search(r'(?m)^INTEGRATIONS\s*=\s*"\\\n(.*?)^"', text, re.DOTALL)
    if not match:
        raise ValueError("Could not locate the INTEGRATIONS package list")
    lines = match.group(1).splitlines(keepends=True)
    package_line = re.compile(r"^    \$\{PN\}-[a-z0-9-]+ \\\n$")
    if not all(package_line.fullmatch(line) for line in lines):
        raise ValueError("Cannot safely update the INTEGRATIONS package list")
    lines.extend(f"    ${{PN}}-{domain.replace('_', '-')} \\\n" for domain in additions)
    text = text[: match.start(1)] + "".join(sorted(lines)) + text[match.end(1) :]
    for domain in sorted(additions):
        package = domain.replace("_", "-")
        dependencies = "".join(
            f"    {recipe} (>={version}) \\\n"
            for recipe, version in sorted(upstream[domain].items())
        )
        stanza = (
            f'ALLOW_EMPTY:${{PN}}-{package} = "1"\n'
            f'RDEPENDS:${{PN}}-{package} = "\\\n{dependencies}"\n'
        )
        # Keep the stanzas in alphabetical order and before RRECOMMENDS.
        successor = next(
            (
                existing
                for existing in re.finditer(
                    r"(?m)^(?:ALLOW_EMPTY:\$\{PN\}-([a-z0-9-]+)|RRECOMMENDS:\$\{PN\}) ", text
                )
                if existing[1] is None or existing[1] > package
            ),
            None,
        )
        if successor:
            text = f"{text[: successor.start()]}{stanza}\n{text[successor.start() :]}"
        else:
            text += f"\n{stanza}"
    integrations_path.write_text(text, encoding="utf-8")
    return additions, skipped


def _replace_integration_dependencies(
    integrations_path: Path,
    upstream: dict[str, dict[str, str]],
    supported: set[str],
    active_recipes: dict[str, str],
) -> list[str]:
    """Reconcile per-integration requirements while preserving local dependencies.

    Inputs: integration include, upstream requirements, domains, and active recipes.
    Returns: sorted blockers; writes replacement stanzas only without blockers.
    """
    text = integrations_path.read_text(encoding="utf-8")
    _, current_dependencies, _ = parse_layer_metadata(text, "")
    blockers: list[str] = []
    blocks = list(
        re.finditer(
            r'(?m)^RDEPENDS:\$\{PN\}-([a-z0-9][a-z0-9-]*)\s*=\s*"\\\n(.*?)^"',
            text,
            re.DOTALL,
        )
    )
    replacements: list[tuple[int, int, str]] = []
    found_domains: set[str] = set()
    for match in blocks:
        domain = match.group(1).replace("-", "_")
        if domain not in supported or domain not in upstream:
            continue
        found_domains.add(domain)
        # Dependencies are per-integration: another domain using a package does
        # not justify keeping it here once this manifest stops requiring it.
        current_domain_dependencies = current_dependencies.get(domain, {})
        dependencies: dict[str, str] = {}
        for recipe, required_version in upstream[domain].items():
            current_spec = current_domain_dependencies.get(recipe)
            if current_spec is None and recipe not in active_recipes:
                blockers.append(f"{domain} requires unavailable or aliased recipe {recipe}")
                continue
            if current_spec:
                match_spec = re.fullmatch(r"(?:>=|==|=|>)\s*(.+)", current_spec)
                if not match_spec:
                    blockers.append(f"Cannot safely reconcile {recipe} constraint {current_spec!r}")
                    continue
                try:
                    if Version(match_spec.group(1)) >= Version(required_version):
                        dependencies[recipe] = current_spec
                        continue
                except InvalidVersion:
                    blockers.append(f"Cannot compare {recipe} constraint {current_spec!r}")
                    continue
            dependencies[recipe] = f">={required_version}"
        dependencies.update(
            (recipe, "") for recipe in INTEGRATION_LOCAL_DEPENDENCIES.get(domain, set())
        )
        for package in re.findall(r"\$\{PN\}-[a-z0-9][a-z0-9-]*", match.group(2)):
            dependencies[package] = ""

        body_lines = []
        for recipe, spec in sorted(dependencies.items()):
            body_lines.append(f"    {recipe}{f' ({spec})' if spec else ''} \\")
        replacement = "\n".join(body_lines) + ("\n" if body_lines else "")
        replacements.append((match.start(2), match.end(2), replacement))

    for domain in sorted(supported & upstream.keys() - found_domains):
        if upstream[domain]:
            package = domain.replace("_", "-")
            anchor = f'ALLOW_EMPTY:${{PN}}-{package} = "1"'
            if text.count(anchor) != 1:
                blockers.append(f"{domain}: cannot locate a unique ALLOW_EMPTY stanza")
                continue
            missing = sorted(recipe for recipe in upstream[domain] if recipe not in active_recipes)
            if missing:
                blockers.extend(
                    f"{domain} requires unavailable or aliased recipe {recipe}"
                    for recipe in missing
                )
                continue
            dependencies = {recipe: f">={version}" for recipe, version in upstream[domain].items()}
            dependencies.update(
                (recipe, "") for recipe in INTEGRATION_LOCAL_DEPENDENCIES.get(domain, set())
            )
            body = "".join(
                f"    {recipe}{f' ({spec})' if spec else ''} \\\n"
                for recipe, spec in sorted(dependencies.items())
            )
            insertion = f'\nRDEPENDS:${{PN}}-{package} = "\\\n{body}"'
            position = text.index(anchor) + len(anchor)
            replacements.append((position, position, insertion))

    if blockers:
        return sorted(set(blockers))
    for start, end, replacement in sorted(replacements, reverse=True):
        text = text[:start] + replacement + text[end:]
    if replacements:
        integrations_path.write_text(text, encoding="utf-8")
    return sorted(set(blockers))


def _reconcile_manifest_integration_dependencies(
    integrations_path: Path, source_dir: Path, supported: set[str]
) -> list[str]:
    """Merge required integration package edges into each integration's RDEPENDS.

    Inputs: integration include, Core source directory, and supported domains.
    Returns: missing-dependency blockers; writes reconciled edges when valid.
    """
    begin = "# BEGIN generated manifest integration dependencies"
    end = "# END generated manifest integration dependencies"
    text = integrations_path.read_text(encoding="utf-8")
    if text.count(begin) != text.count(end) or text.count(begin) > 1:
        raise ValueError("Invalid generated integration dependency markers")
    if begin in text:
        start = text.index(begin)
        finish = text.index(end, start) + len(end)
        text = text[:start] + text[finish:].lstrip("\n")

    required, blockers = read_required_integrations(source_dir, supported)
    for domain, dependencies in required.items():
        for dependency in dependencies:
            if dependency not in supported:
                blockers.append(f"{domain}: required integration {dependency} is not packaged")
    if blockers:
        return sorted(set(blockers))

    dependency_blocks = list(
        re.finditer(
            r'(?m)^(RDEPENDS:\$\{PN\}-([a-z0-9][a-z0-9-]*))\s*(\+=|=)\s*"([^"]*)"',
            text,
        )
    )
    blocks_by_domain: dict[str, list[re.Match[str]]] = {}
    for match in dependency_blocks:
        blocks_by_domain.setdefault(match.group(2).replace("-", "_"), []).append(match)
    duplicated = sorted(domain for domain, blocks in blocks_by_domain.items() if len(blocks) > 1)
    if duplicated:
        raise ValueError(
            "Cannot merge integration dependencies from multiple RDEPENDS stanzas: "
            + ", ".join(duplicated)
        )

    replacements: list[tuple[int, int, str]] = []
    domains = (supported & required.keys()) | INTEGRATION_LOCAL_DEPENDENCIES.keys()
    for domain in sorted(domains & supported):
        dependency_lines: set[str] = set()
        package_edges = {
            f"${{PN}}-{dependency.replace('_', '-')}" for dependency in required.get(domain, set())
        }
        package_edges.update(INTEGRATION_LOCAL_DEPENDENCIES.get(domain, set()))
        match = blocks_by_domain.get(domain, [None])[0]
        existing_lines: list[str] = []
        if match is not None:
            for line in match.group(4).splitlines():
                entry = line.strip().removesuffix("\\").strip()
                if not entry:
                    continue
                existing_lines.append(entry)
                if entry.startswith("${PN}-"):
                    if entry in package_edges:
                        dependency_lines.add(entry)
                else:
                    dependency_lines.add(entry)
        dependency_lines.update(package_edges)
        if match is not None:
            if set(existing_lines) != dependency_lines or len(existing_lines) != len(
                dependency_lines
            ):
                body = "".join(f"    {line} \\\n" for line in sorted(dependency_lines))
                assignment = f'{match.group(1)} {match.group(3)} "\\\n{body}"'
                replacements.append((match.start(), match.end(), assignment))
        elif package_edges:
            package = domain.replace("_", "-")
            anchor = f'ALLOW_EMPTY:${{PN}}-{package} = "1"'
            if text.count(anchor) != 1:
                return [f"{domain}: cannot locate a unique ALLOW_EMPTY stanza"]
            body = "".join(f"    {line} \\\n" for line in sorted(package_edges))
            insertion = f'\nRDEPENDS:${{PN}}-{package} = "\\\n{body}"'
            position = text.index(anchor) + len(anchor)
            replacements.append((position, position, insertion))

    for start, finish, replacement in sorted(replacements, reverse=True):
        text = text[:start] + replacement + text[finish:]
    integrations_path.write_text(text, encoding="utf-8")
    return []


def _add_new_regular_tests(
    tests_path: Path,
    newly_tested: set[str],
    listed_tests: set[str],
) -> None:
    """Add newly available supported component tests to the regular test list.

    Inputs: test include path, upstream tested domains, and already listed domains.
    Returns: None; preserves conditional structure and sorts the updated list.
    """
    additions = sorted(newly_tested - listed_tests)
    if not additions:
        return
    text = tests_path.read_text(encoding="utf-8")
    marker = 'COMPONENT_TEST_PACKAGES:append = "\\\n'
    start = text.find(marker)
    if start < 0:
        raise RuntimeError("Could not locate regular COMPONENT_TEST_PACKAGES block")
    body_start = start + len(marker)
    # The list either precedes an empty PACKAGECONFIG conditional or sits
    # inside it as the conditional's true value.
    terminators = (
        "${@bb.utils.contains('PACKAGECONFIG', 'integration-tests', '', '', d)}\"",
        "', '', d)}\"",
    )
    ends = [index for index in (text.find(t, body_start) for t in terminators) if index >= 0]
    if not ends:
        raise RuntimeError("Could not locate end of regular component test list")
    body_end = min(ends)
    package_line = re.compile(r"^    \$\{PN\}-[a-z0-9-]+ \\$")
    body_lines = text[body_start:body_end].splitlines(keepends=True)
    packages = [line for line in body_lines if package_line.match(line.rstrip("\n"))]
    others = [line for line in body_lines if line not in packages]
    packages += [f"    ${{PN}}-{domain.replace('_', '-')} \\\n" for domain in additions]
    # Keep the list sorted; lines that are not package entries (the opening
    # of the conditional) stay in front of it.
    body = "".join(others) + "".join(sorted(set(packages)))
    tests_path.write_text(text[:body_start] + body + text[body_end:], encoding="utf-8")


@dataclass
class CoreRecipeReconciler:
    """CoreRecipeReconciler state and operations for one upgrade run."""

    source_dir: Path
    active_recipes: dict[str, str]

    def reconcile(self, recipe_path: Path) -> list[str]:
        """Update Core dependency blocks from verified upstream requirements.

        Inputs: staged Core recipe and this reconciler's source/provider context.
        Returns: sorted blockers; writes the recipe only if providers are usable.
        """
        recipe_text = recipe_path.read_text(encoding="utf-8")
        project = tomllib.loads((self.source_dir / "pyproject.toml").read_text(encoding="utf-8"))[
            "project"
        ]
        python_requirement = Requirement(f"python{project['requires-python']}")
        core_floors = []
        for specifier in python_requirement.specifier:
            if specifier.operator in {">=", ">", "==", "~="}:
                core_floors.append(Version(specifier.version))
        if not core_floors:
            raise ValueError("requires-python has no supported minimum version")
        python_floor = str(max(core_floors))

        runtime: dict[str, str] = {}
        test: dict[str, str] = {}
        runtime_sources: dict[str, str] = {}
        test_sources: dict[str, str] = {}
        blockers: list[str] = []
        for raw_requirement in project.get("dependencies", []):
            package, floor = _requirement_floor(raw_requirement)
            runtime[package] = floor
            runtime_sources[package] = f"pyproject.toml dependency {raw_requirement!r}"

        precommit_path = self.source_dir / "requirements_test_pre_commit.txt"
        precommit_requirements: dict[str, str] = {}
        if precommit_path.exists():
            for raw_line in precommit_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if line and not line.startswith(("#", "-")):
                    package, floor = _requirement_floor(line)
                    precommit_requirements[package] = floor
        for package in sorted(PTEST_REQUIRED_PRECOMMIT_PACKAGES):
            floor = precommit_requirements.get(package)
            if not floor:
                blockers.append(
                    f"Required Core ptest tool {package} has a missing upstream version pin "
                    "in requirements_test_pre_commit.txt"
                )
                continue
            test[package] = floor
            test_sources[package] = f"requirements_test_pre_commit.txt requirement for {package}"
        for raw_requirement in _read_test_requirements(self.source_dir):
            package, floor = _requirement_floor(raw_requirement)
            distribution_name = package.removeprefix("python3-")
            if (
                package in precommit_requirements
                or package in PTEST_FRAMEWORK_PACKAGES
                or distribution_name.startswith("types-")
                or distribution_name in PTEST_EXCLUDED_PACKAGES
            ):
                continue
            test[package] = floor
            test_sources[package] = f"requirements_test.txt entry {raw_requirement!r}"

        runtime.update({package: "" for package in CORE_LOCAL_RUNTIME})
        test.update({package: "" for package in CORE_LOCAL_PTEST})
        for package in runtime:
            if package not in CORE_LOCAL_RUNTIME and package not in self.active_recipes:
                source = runtime_sources.get(package, "Core runtime requirements")
                blockers.append(
                    f"{source} maps to {package}, but no exact active recipe provider exists"
                )
        for package in test:
            if package not in CORE_LOCAL_PTEST and package not in self.active_recipes:
                source = test_sources.get(package, "Core ptest requirements")
                blockers.append(
                    f"{source} maps to {package}, but no exact active recipe provider exists"
                )
        if blockers:
            return sorted(set(blockers))

        def replace_block(pattern: str, lines: list[tuple[str, str]], label: str) -> None:
            """Replace a required dependency block in the in-memory recipe.

            Inputs: block regex, package/floor pairs, and diagnostic label.
            Returns: None; updates recipe_text or raises for a missing block.
            """
            nonlocal recipe_text
            match = re.search(pattern, recipe_text, re.DOTALL | re.MULTILINE)
            if not match:
                raise ValueError(f"Could not locate {label} dependency block in staged Core recipe")
            body = "".join(
                f"    {package}{f' (>={floor})' if floor else ''} \\\n"
                for package, floor in sorted(lines)
            )
            recipe_text = recipe_text[: match.start(1)] + body + recipe_text[match.end(1) :]

        runtime["python3-core"] = python_floor
        replace_block(r'RDEPENDS:\$\{PN\}\s*\+=\s*"\\\n(.*?)^"', list(runtime.items()), "runtime")
        preserved_ptest_lines = []
        ptest_match = re.search(
            r'RDEPENDS:\$\{PN\}-ptest\s*\+?=\s*"\\\n(.*?)^"',
            recipe_text,
            re.DOTALL | re.MULTILINE,
        )
        if not ptest_match:
            raise ValueError("Could not locate Core ptest dependency block")
        for line in ptest_match.group(1).splitlines():
            stripped = line.strip().rstrip("\\").strip()
            if stripped and not stripped.startswith("python3-"):
                preserved_ptest_lines.append(stripped)
        ptest_lines = [(package, floor) for package, floor in test.items()]
        ordered_ptest_lines = [
            (
                package,
                f"    {package}{f' (>={floor})' if floor else ''} \\\n",
            )
            for package, floor in ptest_lines
        ]
        for line in preserved_ptest_lines:
            conditional_package = re.search(r"'(python3-[^']+)'", line)
            package = conditional_package.group(1) if conditional_package else line.split()[0]
            ordered_ptest_lines.append((package, f"    {line} \\\n"))
        ptest_body = "".join(line for _, line in sorted(ordered_ptest_lines))
        recipe_text = (
            recipe_text[: ptest_match.start(1)] + ptest_body + recipe_text[ptest_match.end(1) :]
        )
        recipe_path.write_text(recipe_text, encoding="utf-8")
        return sorted(set(blockers))
