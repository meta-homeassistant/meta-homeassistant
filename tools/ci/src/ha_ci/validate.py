#!/usr/bin/env python3
"""Independent CI stages sharing one serialized Home Assistant build."""

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import plan as planner

CONFIGURATION = "homeassistant-x86"
TARGET = "core-image-homeassistant-full"
PTEST_VALIDATION_CACHE_VERSION = 3
IMAGE_VALIDATION_CACHE_VERSION = 2
INTEGRATION_PTEST_VALIDATION_CACHE_VERSION = 1
TEST_FRAGMENTS = ("homeassistant/enable-testing-base",)
INTEGRATION_PTEST_TARGET = "meta-homeassistant-image-ptest-python3-homeassistant"
INTEGRATION_PTEST_CONFIGURATION = (
    'PACKAGECONFIG:append:pn-python3-homeassistant = " integration-tests"\n'
)


def write_json(path: Path, value: dict) -> None:
    """Atomically replace a JSON state file.

    Inputs: destination in an existing directory and a JSON-compatible mapping.
    Returns: None; flushes data before replacing the destination.
    """
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with temporary.open("w") as stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def owner() -> str:
    """Identify the workflow that owns shared state.

    Inputs: CI_REPOSITORY, CI_RUN_ID, and optional CI_RUN_ATTEMPT environment values.
    Returns: their serialized lock-owner identity.
    """
    return json.dumps(
        [
            os.environ["CI_REPOSITORY"],
            os.environ["CI_RUN_ID"],
            os.environ.get("CI_RUN_ATTEMPT", "1"),
        ]
    )


def acquire(state: Path, timeout: float = 21600) -> None:
    """Wait for exclusive access to the persistent build.

    Inputs: state directory and maximum wait in seconds.
    Returns: None with the lock held; raises on timeout.
    """
    state.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    print("Waiting for exclusive access to the shared CI build", flush=True)
    while True:
        try:
            with (state / "build.lock").open("x") as stream:
                stream.write(owner())
            print("Acquired shared CI build", flush=True)
            return
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise RuntimeError(
                    "Shared build is locked; check the owning workflow. "
                    "A terminated runner may require manual lock recovery."
                ) from None
            time.sleep(5)


def assert_owner(state: Path) -> None:
    """Require the current workflow to own the build lock.

    Inputs: shared state directory and the current workflow identity.
    Returns: None; raises if the lock is absent or belongs to another run.
    """
    if (state / "build.lock").read_text() != owner():
        raise RuntimeError("This workflow does not own the shared build lock")


def release(state: Path) -> None:
    """Release only this workflow's build lock.

    Inputs: shared state directory and the current workflow identity.
    Returns: None; leaves missing locks and other workflows' locks untouched.
    """
    path = state / "build.lock"
    if path.exists() and path.read_text() == owner():
        path.unlink()
        print("Released shared CI build", flush=True)


def scope() -> dict:
    """Describe the current branch's validation scope.

    Inputs: CI repository/ref environment values and the configured build name.
    Returns: repository, ref, and configuration identifiers.
    """
    return {
        "repository": os.environ["CI_REPOSITORY"],
        "ref": os.environ["CI_REF"],
        "configuration": CONFIGURATION,
    }


def baseline_path(state: Path) -> Path:
    """Locate the current branch's validated baseline.

    Inputs: shared state directory and the current validation scope.
    Returns: the deterministic baseline JSON path.
    """
    key = hashlib.sha256(json.dumps(scope(), sort_keys=True).encode()).hexdigest()
    return state / "baselines" / f"{key}.json"


def make_plan(repo: Path, state: Path) -> None:
    """Persist accumulated checkout changes for later CI stages.

    Inputs: clean repository and shared state directory.
    Returns: None; writes run.json with the revision, scope, and change plan.
    """
    revision = planner.checkout_revision(repo)
    baseline = planner.find_baseline(repo, state / "baselines", scope(), revision)
    report = planner.plan(repo, baseline, revision)
    report.update(scope=scope(), revision=revision, results={})
    write_json(state / "run.json", report)
    print(f"Change detection: {report['reason']}", flush=True)
    print(f"Changed recipes: {', '.join(report['recipes']) or '(none)'}", flush=True)


def prepare(repo: Path, state: Path, bootstrap: Path) -> Path:
    """Create or update the shared wrapper and verify configured layer pins.

    Inputs: layer checkout, locked state directory, and bootstrap BitBake checkout.
    Returns: the initialized setup directory; setup or provenance errors propagate.
    """
    assert_owner(state)
    config = json.loads((repo / "configurations/homeassistant.conf.json").read_text())
    config["sources"]["meta-homeassistant"] = {"local": {"path": str(repo)}}
    selected = next(
        item for item in config["bitbake-setup"]["configurations"] if item["name"] == CONFIGURATION
    )
    for fragment in TEST_FRAGMENTS:
        if fragment not in selected["oe-fragments"]:
            selected["oe-fragments"].append(fragment)
    config_path = state / "configuration.conf.json"
    write_json(config_path, config)
    top = state / "bitbake-builds"
    top.mkdir(exist_ok=True)
    (top / "site.conf").write_text(
        'DL_DIR ?= "/cache/downloads/"\n'
        'SSTATE_DIR ?= "/cache/sstate-cache"\n'
        'BB_HASHSERVE_DB_DIR ?= "${SSTATE_DIR}"\n'
        'INHERIT += "rm_work"\n'
        'INHERIT:remove = "create-spdx"\n'
        'TEST_LOG_DIR = "${TOPDIR}/ci-test-logs/${PN}"\n'
    )
    setup = top / CONFIGURATION
    pinned_layers = {
        name: source
        for name, source in config["sources"].items()
        if "git-remote" in source and re.fullmatch(r"[0-9a-fA-F]{40}", source["git-remote"]["rev"])
    }
    command = [
        str(bootstrap / "bin/bitbake-setup"),
        "--setting",
        "default",
        "top-dir-prefix",
        str(state),
        "--setting",
        "default",
        "dl-dir",
        "/cache/downloads/",
    ]
    if setup.is_symlink():
        raise RuntimeError(f"Refusing to update symlink wrapper {setup}")
    if setup.exists():
        if not setup.is_dir():
            raise RuntimeError(f"Refusing to update non-directory wrapper {setup}")
        if (
            not (setup / "build/init-build-env").is_file()
            or not (setup / "config/config-upstream.json").is_file()
        ):
            raise RuntimeError(f"Existing build wrapper is incomplete: {setup}")
        command.extend(
            [
                "update",
                "--setup-dir",
                str(setup),
                "--update-bb-conf",
                "yes",
                "--rebase-conflicts-strategy=backup",
            ]
        )
    else:
        command.extend(
            [
                "init",
                "--non-interactive",
                "--setup-dir-name",
                CONFIGURATION,
                str(config_path),
                CONFIGURATION,
            ]
        )
    subprocess.run(command, cwd=repo, check=True)
    if not (setup / "build/init-build-env").is_file():
        raise RuntimeError("Build configuration setup did not create an environment")
    resolved_path = setup / "config/sources-fixed-revisions.json"
    resolved = json.loads(resolved_path.read_text())
    resolved_changed = False
    for name, source in pinned_layers.items():
        layer = setup / "layers" / source.get("path", name)
        revision = source["git-remote"]["rev"]
        actual = planner.git(layer, "rev-parse", "HEAD")
        if actual.lower() != revision.lower():
            print(
                f"Selecting configured pin {revision} for {layer.name}; "
                f"setup left HEAD at {actual}",
                flush=True,
            )
            subprocess.run(
                ["git", "-C", str(layer), "checkout", "--detach", revision],
                cwd=repo,
                check=True,
            )
            actual = planner.git(layer, "rev-parse", "HEAD")
        if actual.lower() != revision.lower():
            raise RuntimeError(
                f"Layer {layer.name} is at {actual}, expected configured pin {revision}"
            )
        recorded = resolved["sources"][name]["git-remote"]
        if recorded["rev"] != actual:
            recorded["rev"] = actual
            resolved_changed = True
        print(f"Verified {layer.name} at configured pin {revision}", flush=True)
    for name, source in config["sources"].items():
        if "git-remote" not in source:
            continue
        layer = setup / "layers" / source.get("path", name)
        uri = source["git-remote"]["uri"]
        if planner.git(layer, "remote", "get-url", "origin") != uri:
            print(f"Restoring configured origin for {name}: {uri}", flush=True)
            subprocess.run(
                ["git", "-C", str(layer), "remote", "set-url", "origin", uri],
                cwd=repo,
                check=True,
            )
    if resolved_changed:
        write_json(resolved_path, resolved)
        print("Updated resolved source revisions to match verified layer pins", flush=True)
    return setup


def build_command(setup: Path, arguments: list[str]) -> list[str]:
    """Wrap a command in the setup's initialized build environment.

    Inputs: setup directory and command arguments.
    Returns: Bash argv preserving arguments across init-build-env.
    """
    # init-build-env may replace the shell's positional arguments.
    return [
        "bash",
        "-c",
        'set -eo pipefail; readonly ci_env="$1"; shift; '
        'readonly -a ci_command=("$@"); source "$ci_env" >&2; "${ci_command[@]}"',
        "ci-validate",
        str(setup / "build/init-build-env"),
        *arguments,
    ]


def get_variable(repo: Path, setup: Path, recipe: str, name: str) -> str:
    """Query one resolved BitBake variable.

    Inputs: layer checkout, setup directory, recipe, and variable name.
    Returns: the stripped variable value, excluding environment banners.
    """
    return subprocess.check_output(
        build_command(setup, ["bitbake-getvar", "-r", recipe, "--value", name]),
        cwd=repo,
        text=True,
    ).strip()


def validate(
    repo: Path,
    setup: Path,
    target: str,
    *,
    extra_configuration: str = "",
) -> None:
    """Build and require successful runtime validation of one image.

    Inputs: repository, setup, target, and optional BitBake configuration.
    Returns: None; raises unless a completed successful OEQA summary was recorded.
    """
    with tempfile.TemporaryDirectory(prefix="ha-ci-image-") as temporary:
        directory = Path(temporary)
        run_testimage_batch(
            repo,
            setup,
            [target],
            directory,
            extra_configuration=extra_configuration,
        )
        result = directory / target
        status = result.read_text() if result.is_file() else "pending"
        if status != "passed":
            raise RuntimeError(f"Full-image testimage did not pass for {target}: {status}")


def testimage_status_from_log(target: str, logfile: str) -> str:
    """Verify the runtime-test summary rather than trusting task exit alone.

    Inputs: image target and its testimage task log.
    Returns: passed or failed; raises for unreadable or incomplete logs.
    """
    try:
        output = Path(logfile).read_text(errors="replace")
    except OSError as error:
        raise RuntimeError(f"Cannot read testimage task log for {target}: {error}") from error
    if any(f"{target} - {status} -" in output for status in ("FAIL", "FAILED")):
        return "failed"
    if f"{target} - OK - All required tests passed" not in output:
        raise RuntimeError(f"No successful testimage summary for {target} in {logfile}")
    return "passed"


def run_testimage_batch(
    repo: Path,
    setup: Path,
    targets: list[str],
    directory: Path,
    *,
    keep_going: bool = False,
    extra_configuration: str = "",
) -> int:
    """Build images together and collect independently verified test results.

    Inputs: checkout, setup, targets, empty result directory, and execution policy.
    Returns: BitBake's exit status; writes a status file for each completed target.
    """
    configuration = directory / "results.conf"
    configuration.write_text(
        f"HA_CI_PTEST_RESULTS = {json.dumps(str(directory))}\n"
        f"BBPATH:prepend = {json.dumps(str(directory) + ':')}\n"
        'INHERIT += "ha-ci-ptest-results"\n'
        f"{extra_configuration}"
    )
    classes = directory / "classes"
    classes.mkdir()
    (classes / "ha-ci-ptest-results.bbclass").write_text("""
addhandler ha_ci_ptest_result
ha_ci_ptest_result[eventmask] = "bb.build.TaskSucceeded bb.build.TaskFailed bb.build.TaskFailedSilent"
python ha_ci_ptest_result() {
    import json
    from pathlib import Path

    if e.task != "do_testimage":
        return
    status = "passed" if isinstance(e, bb.build.TaskSucceeded) else "failed"
    path = Path(d.getVar("HA_CI_PTEST_RESULTS")) / (e.pn + "." + status + ".json")
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"status": status, "logfile": e.logfile}))
    temporary.replace(path)
}
""")
    arguments = ["bitbake", "-q"]
    if keep_going:
        arguments.append("-k")
    arguments.extend(["-R", str(configuration), *targets])
    result = subprocess.run(
        build_command(setup, arguments),
        cwd=repo,
        check=not keep_going,
    )
    for target in targets:
        failed = directory / f"{target}.failed.json"
        succeeded = directory / f"{target}.passed.json"
        if failed.is_file():
            status = "failed"
        elif succeeded.is_file():
            try:
                event = json.loads(succeeded.read_text())
            except (OSError, json.JSONDecodeError) as error:
                raise RuntimeError(
                    f"Cannot read testimage event result for {target}: {error}"
                ) from error
            if (
                not isinstance(event, dict)
                or event.get("status") != "passed"
                or not isinstance(event.get("logfile"), str)
            ):
                raise RuntimeError(f"Invalid testimage event result for {target}")
            status = testimage_status_from_log(target, event["logfile"])
        else:
            continue
        (directory / target).write_text(status)
    return result.returncode


def run_ptest_batch(repo: Path, setup: Path, targets: list[str], directory: Path) -> int:
    """Run dependency images without stopping at the first failure.

    Inputs: repository, setup, target names, and an empty result directory.
    Returns: the keep-going BitBake status, with per-target result files.
    """
    return run_testimage_batch(repo, setup, targets, directory, keep_going=True)


def configuration_inputs(repo: Path, setup: Path, directories: tuple[Path, ...]) -> dict:
    """Read generated build inputs while excluding Git internals.

    Inputs: repository/setup paths and configuration directories to traverse.
    Returns: setup-relative filenames and contents with checkout paths normalized.
    """
    inputs = {}
    for directory in directories:
        for path in sorted(directory.rglob("*")):
            if path.is_file() and ".git" not in path.relative_to(directory).parts:
                inputs[str(path.relative_to(setup))] = (
                    path.read_text().replace(str(setup), "${SETUP}").replace(str(repo), "${REPO}")
                )
    return inputs


def ptest_environment(repo: Path, setup: Path, state: Path, revision: str) -> dict:
    """Verify and fingerprint inputs that invalidate every validation result.

    Inputs: repository, prepared setup, shared state, and planned revision.
    Returns: external layer provenance, global configuration, and runner identity.
    """
    config = json.loads((state / "configuration.conf.json").read_text())
    resolved = json.loads((setup / "config/sources-fixed-revisions.json").read_text())["sources"]
    layers = {}
    for name, source in config["sources"].items():
        layer = setup / "layers" / source.get("path", name)
        actual = planner.git(layer, "rev-parse", "HEAD")
        if planner.git(layer, "status", "--porcelain", "--untracked-files=no"):
            raise RuntimeError(
                f"Layer {name} has tracked modifications; cannot reuse ptest results"
            )
        if name == "meta-homeassistant":
            if layer.resolve() != repo.resolve() or actual != revision:
                raise RuntimeError("Home Assistant layer does not match the planned checkout")
            continue
        if "git-remote" in source:
            expected = resolved[name]["git-remote"]["rev"]
            pin = source["git-remote"]["rev"]
            if re.fullmatch(r"[0-9a-fA-F]{40}", pin) and expected.lower() != pin.lower():
                raise RuntimeError(
                    f"Layer {name} resolved to {expected}, expected configured pin {pin}"
                )
            if actual.lower() != expected.lower():
                raise RuntimeError(
                    f"Layer {name} is at {actual}, expected resolved revision {expected}"
                )
            origin = planner.git(layer, "remote", "get-url", "origin")
            layers[name] = {"configured": source, "origin": origin, "revision": actual}
        else:
            layers[name] = {"configured": source, "revision": actual}
    objects = planner.metadata_objects(repo, revision)
    shared = {
        name: blob
        for name, blob in objects.items()
        if name != "conf/include/ptest-packagelists-meta-homeassistant.inc"
        and (
            name.startswith(
                (
                    "conf/",
                    "classes/",
                    "classes-recipe/",
                    "classes-global/",
                    "lib/",
                    "tests/image/",
                    "tools/ci/",
                )
            )
            or name in ("pyproject.toml", "uv.lock")
            or (
                not any(part.startswith("recipes-") for part in Path(name).parts)
                and (name.startswith("dynamic-layers/") or name.endswith((".inc", ".bbclass")))
            )
        )
    }
    for name in ("local.conf", "bblayers.conf"):
        path = setup / "build/conf" / name
        if not path.is_file():
            raise RuntimeError(f"Missing required build configuration: {path}")
    build_config = configuration_inputs(repo, setup, (setup / "build/conf",))
    build_config["site.conf"] = (
        (setup.parent / "site.conf")
        .read_text()
        .replace(str(setup), "${SETUP}")
        .replace(str(repo), "${REPO}")
    )
    selected = next(
        item for item in config["bitbake-setup"]["configurations"] if item["name"] == CONFIGURATION
    )
    return {
        "version": PTEST_VALIDATION_CACHE_VERSION,
        "layers": layers,
        "configuration": selected,
        "build_config": build_config,
        "shared_metadata": shared,
        "host": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
        },
    }


def image_signatures(
    repo: Path,
    setup: Path,
    targets: list[str],
    *,
    extra_configuration: str = "",
) -> dict[str, str]:
    """Resolve image test inputs without compiling packages or booting QEMU.

    Inputs: checkout, setup, image targets, and optional BitBake configuration.
    Returns: target-to-digest mappings including transitive dependency task hashes.
    """
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="ha-ci-signatures-") as temporary:
        directory = Path(temporary)
        output = directory / "signatures.json"
        configuration = directory / "signatures.conf"
        configuration.write_text(
            'INHERIT += "ha_ci_signatures"\n'
            f"HA_CI_SIGNATURE_TARGETS = {json.dumps(' '.join(targets))}\n"
            f"HA_CI_SIGNATURE_OUTPUT = {json.dumps(str(output))}\n"
            f"{extra_configuration}"
        )
        subprocess.run(
            build_command(
                setup,
                [
                    "bitbake",
                    "-q",
                    "-R",
                    str(configuration),
                    "-S",
                    "none",
                    "-c",
                    "testimage",
                    *targets,
                ],
            ),
            cwd=repo,
            check=True,
        )
        if not output.is_file():
            raise RuntimeError("BitBake did not export CI image signatures")
        signatures = json.loads(output.read_text())
        if not isinstance(signatures, dict) or set(signatures) != set(targets):
            raise RuntimeError("BitBake CI signatures do not match the requested images")
        for target, inputs in signatures.items():
            if (
                not isinstance(inputs, dict)
                or not isinstance(inputs.get("basehash"), str)
                or not isinstance(inputs.get("file_checksums"), list)
                or not isinstance(inputs.get("dependencies"), dict)
                or f"{target}.do_image_complete" not in inputs["dependencies"]
                or any(not isinstance(value, str) for value in inputs["dependencies"].values())
            ):
                raise RuntimeError(f"Invalid BitBake CI signature for {target}")
        fingerprints = {
            target: hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
            for target, inputs in signatures.items()
        }
    print(
        f"Calculated BitBake signatures for {len(targets)} images "
        f"in {time.monotonic() - started:.1f}s",
        flush=True,
    )
    return fingerprints


def ptest_cache_path(state: Path, run_scope: dict, environment_key: str) -> Path:
    """Locate dependency results shared across branches.

    Inputs: state directory, run scope, and global environment digest.
    Returns: the repository/configuration-specific ptest cache directory.
    """
    cache_scope = {key: run_scope[key] for key in ("repository", "configuration")}
    namespace = hashlib.sha256(json.dumps(cache_scope, sort_keys=True).encode()).hexdigest()
    return state / "ptest-cache" / namespace / environment_key


def image_validation_fingerprint(
    repo: Path,
    setup: Path,
    state: Path,
    revision: str,
) -> str:
    """Fingerprint the full image's actual build and runtime-test inputs.

    Inputs: checkout, setup, state, and revision; reuses a matching run's scan.
    Returns: an environment-and-signature digest, not a whole-checkout digest.
    """
    environment = ptest_environment(repo, setup, state, revision)
    objects = planner.metadata_objects(repo, revision)
    image_inputs = {
        name: blob
        for name, blob in objects.items()
        if name != "README.md" and not name.startswith("docs/")
    }
    generated_config = configuration_inputs(
        repo,
        setup,
        (setup / "build/conf", setup / "config"),
    )
    inputs = {
        "version": IMAGE_VALIDATION_CACHE_VERSION,
        "target": TARGET,
        "environment": environment,
        "homeassistant_inputs": image_inputs,
        "generated_config": generated_config,
        "host": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
        },
    }
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def image_validation_cache_path(state: Path, run_scope: dict, fingerprint: str) -> Path:
    """Locate a full-image success entry shared across branches.

    Inputs: state directory, run scope, and image validation digest.
    Returns: the namespaced cache JSON path.
    """
    cache_scope = {key: run_scope[key] for key in ("repository", "configuration")}
    namespace = hashlib.sha256(json.dumps(cache_scope, sort_keys=True).encode()).hexdigest()
    return state / "image-validation-cache" / namespace / f"{fingerprint}.json"


def reusable_image_validation(path: Path, fingerprint: str) -> dict | None:
    """Load a verified successful full-image validation.

    Inputs: cache entry path and expected digest.
    Returns: the matching success or None if absent; invalid entries raise.
    """
    if not path.exists():
        return None
    if not path.is_file():
        raise RuntimeError(f"Invalid full-image validation cache entry: {path}")
    try:
        result = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(
            f"Cannot read full-image validation cache entry {path}: {error}"
        ) from error
    if (
        not isinstance(result, dict)
        or result.get("version") != IMAGE_VALIDATION_CACHE_VERSION
        or result.get("target") != TARGET
        or result.get("fingerprint") != fingerprint
        or result.get("status") != "passed"
    ):
        raise RuntimeError(f"Invalid full-image validation cache entry: {path}")
    return result


def validate_image(repo: Path, setup: Path, state: Path, report: dict) -> None:
    """Reuse or perform required full-image build and runtime checks.

    Inputs: repository, setup, state, and mutable run report.
    Returns: None; records the outcome and caches only verified successes.
    """
    fingerprint = image_validation_fingerprint(repo, setup, state, report["revision"])
    cache = image_validation_cache_path(state, report["scope"], fingerprint)
    cached = reusable_image_validation(cache, fingerprint)
    if cached:
        report["image_validation"] = {
            "fingerprint": fingerprint,
            "status": "reused",
            "validated_revision": cached["revision"],
        }
        print(
            f"Reusing successful full-image validation from {cached['revision']}",
            flush=True,
        )
        return

    report["image_validation"] = {"fingerprint": fingerprint, "status": "running"}
    write_json(state / "run.json", report)
    validate(repo, setup, TARGET)
    if image_validation_fingerprint(repo, setup, state, report["revision"]) != fingerprint:
        raise RuntimeError("Build environment changed during image validation; result not cached")
    cache.parent.mkdir(parents=True, exist_ok=True)
    write_json(
        cache,
        {
            "version": IMAGE_VALIDATION_CACHE_VERSION,
            "target": TARGET,
            "fingerprint": fingerprint,
            "status": "passed",
            "revision": report["revision"],
            "run": json.loads(owner()),
            "ref": report["scope"]["ref"],
        },
    )
    report["image_validation"] = {"fingerprint": fingerprint, "status": "built"}


def integration_ptest_fingerprint(
    repo: Path,
    setup: Path,
    state: Path,
    revision: str,
) -> tuple[str, dict]:
    """Fingerprint the independently advisory component test mode.

    Inputs: repository, prepared setup, state directory, and planned revision.
    Returns: the integration signature digest and verified environment mapping.
    """
    environment = ptest_environment(repo, setup, state, revision)
    signatures = image_signatures(
        repo,
        setup,
        [INTEGRATION_PTEST_TARGET],
        extra_configuration=INTEGRATION_PTEST_CONFIGURATION,
    )
    if ptest_environment(repo, setup, state, revision) != environment:
        raise RuntimeError("Build environment changed during signature calculation")
    fingerprint = hashlib.sha256(
        json.dumps(
            [environment, signatures[INTEGRATION_PTEST_TARGET]],
            sort_keys=True,
        ).encode()
    ).hexdigest()
    return fingerprint, environment


def integration_ptest_cache_path(state: Path, run_scope: dict, fingerprint: str) -> Path:
    """Locate a component-test success entry.

    Inputs: state directory, run scope, and integration validation digest.
    Returns: the branch-independent cache JSON path.
    """
    cache_scope = {key: run_scope[key] for key in ("repository", "configuration")}
    namespace = hashlib.sha256(json.dumps(cache_scope, sort_keys=True).encode()).hexdigest()
    return state / "integration-ptest-validation-cache" / namespace / f"{fingerprint}.json"


def reusable_integration_ptest(path: Path, fingerprint: str) -> dict | None:
    """Load a verified successful integration validation.

    Inputs: cache entry path and expected digest.
    Returns: the matching success or None if absent; invalid entries raise.
    """
    if not path.exists():
        return None
    if not path.is_file():
        raise RuntimeError(f"Invalid component integration ptest cache entry: {path}")
    try:
        result = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(
            f"Cannot read component integration ptest cache entry {path}: {error}"
        ) from error
    if (
        not isinstance(result, dict)
        or result.get("version") != INTEGRATION_PTEST_VALIDATION_CACHE_VERSION
        or result.get("target") != INTEGRATION_PTEST_TARGET
        or result.get("fingerprint") != fingerprint
        or result.get("status") != "passed"
    ):
        raise RuntimeError(f"Invalid component integration ptest cache entry: {path}")
    return result


def integration_ptests(repo: Path, setup: Path, state: Path, report: dict) -> None:
    """Run or reuse components without repeating required Core tests.

    Inputs: repository, shared setup/state, and mutable run report.
    Returns: None; records and caches successes independently of Core validation.
    """
    fingerprint, environment = integration_ptest_fingerprint(repo, setup, state, report["revision"])
    cache = integration_ptest_cache_path(state, report["scope"], fingerprint)
    cached = reusable_integration_ptest(cache, fingerprint)
    if cached:
        report["integration_ptest_validation"] = {
            "fingerprint": fingerprint,
            "status": "reused",
            "validated_revision": cached["revision"],
        }
        print(
            f"Reusing successful component integration ptest from {cached['revision']}",
            flush=True,
        )
        return

    report["integration_ptest_validation"] = {
        "fingerprint": fingerprint,
        "status": "running",
    }
    write_json(state / "run.json", report)
    validate(
        repo,
        setup,
        INTEGRATION_PTEST_TARGET,
        extra_configuration=INTEGRATION_PTEST_CONFIGURATION,
    )
    if ptest_environment(repo, setup, state, report["revision"]) != environment:
        raise RuntimeError(
            "Build environment changed during component integration ptests; result not cached"
        )
    cache.parent.mkdir(parents=True, exist_ok=True)
    write_json(
        cache,
        {
            "version": INTEGRATION_PTEST_VALIDATION_CACHE_VERSION,
            "target": INTEGRATION_PTEST_TARGET,
            "fingerprint": fingerprint,
            "status": "passed",
            "revision": report["revision"],
            "run": json.loads(owner()),
            "ref": report["scope"]["ref"],
        },
    )
    report["integration_ptest_validation"] = {"fingerprint": fingerprint, "status": "built"}


def reusable_ptest_results(cache: Path, environment_key: str, fingerprints: dict[str, str]) -> dict:
    """Select successful dependency results with matching provenance.

    Inputs: cache directory, environment digest, and recipe-to-digest mapping.
    Returns: reusable recipe results; failures and missing results are retried.
    """
    results = {}
    for recipe, fingerprint in fingerprints.items():
        path = cache / f"{fingerprint}.json"
        if not path.is_file():
            continue
        result = json.loads(path.read_text())
        if not isinstance(result, dict) or result.get("status") not in (
            "passed",
            "failed",
            "pending",
        ):
            raise RuntimeError(f"Invalid cached ptest result for {recipe}")
        if result.get("environment") != environment_key or result.get("fingerprint") != fingerprint:
            raise RuntimeError(f"Cached ptest provenance does not match its key for {recipe}")
        if result["status"] == "passed":
            results[recipe] = result
    return results


def ptests(repo: Path, setup: Path, state: Path, report: dict) -> None:
    """Validate only dependency and Core images whose inputs lack a success.

    Inputs: repository, setup, state, and mutable run report.
    Returns: None; persists per-image outcomes and raises for incomplete failures.
    """
    enabled = sorted(
        set(
            get_variable(
                repo, setup, "meta-homeassistant-image-ptest", "PTESTS_META_HOMEASSISTANT"
            ).split()
        )
    )
    if not enabled:
        raise RuntimeError("No enabled dependency ptests found; check the build configuration")
    environment = ptest_environment(repo, setup, state, report["revision"])
    environment_key = hashlib.sha256(json.dumps(environment, sort_keys=True).encode()).hexdigest()
    cache = ptest_cache_path(state, report["scope"], environment_key)
    cache.mkdir(parents=True, exist_ok=True)
    write_json(cache / "environment.json", environment)
    report["ptest_environment"] = environment_key
    targets = [f"meta-homeassistant-image-ptest-{recipe}" for recipe in enabled]
    started = time.monotonic()
    signatures = image_signatures(repo, setup, [*targets, TARGET])
    report["signature_scan_seconds"] = round(time.monotonic() - started, 1)
    report["image_signatures"] = signatures
    if ptest_environment(repo, setup, state, report["revision"]) != environment:
        raise RuntimeError("Build environment changed during signature calculation")
    recipe_inputs = planner.recipe_fingerprints(repo, report["revision"], enabled)
    fingerprints = {
        recipe: hashlib.sha256(
            json.dumps([recipe_inputs[recipe], signatures[target]]).encode()
        ).hexdigest()
        for recipe, target in zip(enabled, targets)
    }
    results = reusable_ptest_results(cache, environment_key, fingerprints)
    selected = [recipe for recipe in enabled if recipe not in results]
    report["reused_ptests"] = sorted(results)
    print(
        f"Ptest environment {environment_key}: reused {len(results)} of {len(enabled)} results",
        flush=True,
    )
    report["enabled_ptests"] = enabled
    report["selected_ptests"] = selected
    report["ptest_results"] = results
    for recipe in selected:
        results[recipe] = {
            "recipe": recipe,
            "fingerprint": fingerprints[recipe],
            "environment": environment_key,
            "revision": report["revision"],
            "run": json.loads(owner()),
            "ref": report["scope"]["ref"],
            "status": "pending",
        }
    write_json(state / "run.json", report)
    print(f"Selected dependency ptests: {', '.join(selected) or '(none)'}", flush=True)
    batch_status = 0
    if selected:
        targets = [f"meta-homeassistant-image-ptest-{recipe}" for recipe in selected]
        with tempfile.TemporaryDirectory(prefix="ptest-batch-", dir=state) as temporary:
            directory = Path(temporary)
            batch_status = run_ptest_batch(repo, setup, targets, directory)
            if ptest_environment(repo, setup, state, report["revision"]) != environment:
                raise RuntimeError(
                    "Build environment changed during ptests; results cannot be reused"
                )
            for recipe, target in zip(selected, targets):
                result = directory / target
                status = result.read_text() if result.is_file() else "pending"
                if status not in ("passed", "failed", "pending"):
                    raise RuntimeError(f"Invalid ptest task result for {target}: {status!r}")
                results[recipe]["status"] = status
                if status in ("passed", "failed"):
                    write_json(cache / f"{fingerprints[recipe]}.json", results[recipe])
            write_json(state / "run.json", report)
        if batch_status:
            print(f"Dependency ptest BitBake batch exited with status {batch_status}", flush=True)
    failed = [name for name in enabled if results.get(name, {}).get("status") == "failed"]
    pending = [name for name in enabled if results.get(name, {}).get("status") == "pending"]
    if failed or pending:
        details = []
        if failed:
            details.append(f"failed: {', '.join(failed)}")
        if pending:
            details.append(f"pending: {', '.join(pending)}")
        raise RuntimeError(f"Dependency ptests {'; '.join(details)}")
    if batch_status:
        raise RuntimeError(f"Dependency ptest BitBake batch failed with status {batch_status}")


def validation_summary(report: dict) -> str:
    """Render required and advisory results for workflow artifacts.

    Inputs: the run report, including any partial validation results.
    Returns: a Markdown summary with failures, reuse counts, and scan timing.
    """
    results = report.get("results", {})
    image = report.get("image_validation", {})
    image_result = results.get("image", "not run")
    if image_result == "passed":
        image_status = "**PASSED**"
        image_status += f" ({image.get('status', 'validated')})"
    elif image_result == "failed":
        image_status = "**FAILED**"
    else:
        image_status = "**NOT RUN**"
    ptest_results = report.get("ptest_results", {})
    failed_ptests = sorted(
        name for name, result in ptest_results.items() if result.get("status") == "failed"
    )
    pending_ptests = sorted(
        name for name, result in ptest_results.items() if result.get("status") == "pending"
    )
    passed_count = sum(result.get("status") == "passed" for result in ptest_results.values())
    ptest_status = results.get("ptests", "not run").upper()
    if failed_ptests:
        ptest_status = f"**FAILED** ({len(failed_ptests)} failed"
        if pending_ptests:
            ptest_status += f", {len(pending_ptests)} pending"
        ptest_status += ")"
    elif pending_ptests:
        ptest_status = f"**INCOMPLETE** ({len(pending_ptests)} pending)"
    elif ptest_status == "PASSED":
        ptest_status = f"**PASSED** ({passed_count} passed)"
    elif ptest_status == "FAILED":
        ptest_status = "**FAILED**"
    else:
        ptest_status = "**NOT RUN**"
    lines = [
        "# Home Assistant validation",
        "",
        f"- **Revision:** `{report['revision']}`",
        f"- **Ref:** `{report['scope']['ref']}`",
        "",
        "## Required validation",
        "",
        "| Validation | Result |",
        "|---|---|",
        f"| Preparation | {results.get('prepare', 'not run').upper()} |",
        (f"| `core-image-homeassistant-full` image and runtime tests | {image_status} |"),
        (f"| Dependency ptests (`meta-homeassistant-image-ptest-*`) | {ptest_status} |"),
    ]
    integration_result = results.get("integration-ptests", "not run").upper()
    integration = report.get("integration_ptest_validation", {})
    if integration_result == "PASSED":
        integration_result = f"**PASSED** ({integration.get('status', 'validated')})"
    elif integration_result == "FAILED":
        integration_result = "**FAILED**"
    else:
        integration_result = "**NOT RUN**"
    lines.extend(
        [
            "",
            "## Optional validation",
            "",
            "| Validation | Result |",
            "|---|---|",
            f"| Home Assistant component integration ptests | {integration_result} |",
        ]
    )
    if integration.get("validated_revision"):
        lines.extend(
            [
                f"Component integration ptest validation reused from "
                f"`{integration['validated_revision']}`.",
                "",
            ]
        )
    lines.append("")
    if failed_ptests:
        lines.extend(
            [
                f"> **Failed dependency ptests ({len(failed_ptests)}):** "
                + ", ".join(f"`{name}`" for name in failed_ptests),
                "",
            ]
        )
    if pending_ptests:
        lines.extend(
            [
                f"> **Dependency ptests without a result ({len(pending_ptests)}):** "
                + ", ".join(f"`{name}`" for name in pending_ptests),
                "",
            ]
        )
    if image.get("validated_revision"):
        lines.extend(
            [
                f"Full-image validation reused from `{image['validated_revision']}`.",
                "",
            ]
        )
    if ptest_results:
        lines.extend(
            [
                "## Dependency ptest results",
                "",
            ]
        )
        if "reused_ptests" in report:
            lines.extend(
                [
                    f"Reused {len(report['reused_ptests'])} of {len(ptest_results)} results; "
                    f"selected {len(report['selected_ptests'])} images for validation.",
                    f"BitBake signature scan: {report['signature_scan_seconds']:.1f}s.",
                    "",
                ]
            )
        lines.extend(
            [
                "| Dependency | Result |",
                "|---|---|",
            ]
        )
        for recipe, result in sorted(ptest_results.items()):
            status = result.get("status", "unknown").upper()
            if status == "FAILED":
                status = f"**{status}**"
            elif status == "PENDING":
                status = f"**{status}**"
            lines.append(f"| `{recipe}` | {status} |")
    else:
        lines.extend(["No dependency ptest results were recorded.", ""])
    return "\n".join(lines).rstrip() + "\n"


def finish(repo: Path, state: Path, report: dict) -> None:
    """Publish the report and promote only a validated checkout baseline.

    Inputs: repository, locked state, and completed or partial run report.
    Returns: None; writes report/baseline files or raises if required checks failed.
    """
    required = ("prepare", "image")
    passed = all(report["results"].get(stage) == "passed" for stage in required)
    print("Required validation stages:", flush=True)
    for stage in required:
        print(f"  {stage}: {report['results'].get(stage, 'not run')}", flush=True)
    summary_content = validation_summary(report)
    report_path = Path(os.environ.get("CI_REPORT_PATH", str(repo / "ci-validation-report.md")))
    if not report_path.is_absolute():
        report_path = repo / report_path
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(summary_content)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as stream:
            stream.write(summary_content)
    results = report.get("ptest_results", {})
    failed = [recipe for recipe, result in results.items() if result.get("status") == "failed"]
    pending = [recipe for recipe, result in results.items() if result.get("status") == "pending"]
    print(
        f"Dependency ptests: {len(results) - len(failed) - len(pending)} passed, "
        f"{len(failed)} failed, {len(pending)} pending"
        + (f" ({', '.join(sorted(failed + pending))})" if failed or pending else ""),
        flush=True,
    )
    if not passed:
        raise RuntimeError("Required image validation did not pass; image baseline unchanged")
    if planner.checkout_revision(repo) != report["revision"]:
        raise RuntimeError("Checkout changed during validation; baselines unchanged")
    path = baseline_path(state)
    path.parent.mkdir(exist_ok=True)
    baseline = {
        "policy": planner.POLICY,
        "scope": scope(),
        "revision": report["revision"],
        "enabled_ptests": report.get("enabled_ptests", report.get("baseline_ptests", [])),
        "ptest_results": results,
        "ptest_environment": report.get("ptest_environment"),
        "image_validation": report.get("image_validation"),
    }
    history = path.parent / "history"
    history.mkdir(exist_ok=True)
    write_json(history / f"{path.stem}-{report['revision']}.json", baseline)
    write_json(path, baseline)
    print("Full-image validation baseline advanced", flush=True)


def execute(stage: str, repo: Path, state: Path) -> None:
    """Dispatch an existing CI stage against serialized shared state.

    Inputs: stage name, repository, state directory, and CI environment.
    Returns: None; persists failure before execution and success after completion.
    """
    if stage == "acquire":
        acquire(state)
        return
    if stage == "release":
        release(state)
        return
    assert_owner(state)
    if stage == "plan":
        make_plan(repo, state)
        return
    report = json.loads((state / "run.json").read_text())
    if report["scope"] != scope() or report["revision"] != planner.checkout_revision(repo):
        raise RuntimeError("CI plan does not match this checkout")
    setup = state / "bitbake-builds" / CONFIGURATION
    if stage == "finish":
        finish(repo, state, report)
        return
    report["results"][stage] = "failed"
    write_json(state / "run.json", report)
    if stage == "prepare":
        with tempfile.TemporaryDirectory(prefix="ha-ci-bitbake-") as temporary:
            bootstrap = Path(temporary) / "bitbake"
            subprocess.run(
                [
                    "git",
                    "clone",
                    "--quiet",
                    "--depth",
                    "1",
                    "https://git.openembedded.org/bitbake",
                    str(bootstrap),
                ],
                check=True,
            )
            prepare(repo, state, bootstrap)
    elif stage == "ptests":
        ptests(repo, setup, state, report)
    elif stage == "image":
        validate_image(repo, setup, state, report)
    elif stage == "integration-ptests":
        integration_ptests(repo, setup, state, report)
    report["results"][stage] = "passed"
    write_json(state / "run.json", report)


def main() -> None:
    """Execute the requested CLI stage and expose failures to the workflow.

    Inputs: process argv and CI environment variables.
    Returns: None; exits with status one after reporting supported stage errors.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage",
        choices=(
            "acquire",
            "plan",
            "prepare",
            "ptests",
            "image",
            "integration-ptests",
            "finish",
            "release",
        ),
    )
    parser.add_argument("--state-root", type=Path, required=True)
    args = parser.parse_args()
    try:
        execute(args.stage, Path(__file__).resolve().parents[4], args.state_root.resolve())
    except (subprocess.CalledProcessError, RuntimeError, OSError) as error:
        if isinstance(error, subprocess.CalledProcessError):
            for output in (error.stdout, error.stderr):
                if output:
                    print(
                        output.decode(errors="replace") if isinstance(output, bytes) else output,
                        file=sys.stderr,
                        flush=True,
                    )
        print(f"CI {args.stage} failed: {error}", file=sys.stderr, flush=True)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
