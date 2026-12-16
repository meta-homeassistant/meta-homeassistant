"""Command execution and build-wrapper interaction."""

from __future__ import annotations

import codecs
import locale
import shlex
import signal
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from io import BufferedReader
from pathlib import Path
from typing import cast

from .reporting import RunLog

CommandRunner = Callable[[str, Sequence[str], Path], subprocess.CompletedProcess[str]]


class WorkflowBlocked(RuntimeError):
    def __init__(self, phase: str, blockers: Sequence[str]):
        """Capture a workflow's actionable stopping conditions.

        Inputs: phase label and blocking diagnostics.
        Returns: None; initializes the exception and retained blocker list.
        """
        self.phase = phase
        self.blockers = list(blockers)
        super().__init__(f"{phase} stopped: " + "; ".join(self.blockers))


def _stop_if_blocked(blockers: Sequence[str], phase: str) -> None:
    """Stop a workflow at a named validation gate.

    Inputs: blocking diagnostics and the current phase label.
    Returns: None; raises WorkflowBlocked when diagnostics are present.
    """
    if blockers:
        raise WorkflowBlocked(phase, blockers)


def _run(command: str, args: Sequence[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    """Stream a child process while retaining its combined output.

    Inputs: executable, arguments, and working directory.
    Returns: the completed process with decoded stdout; interruptions propagate.
    """
    process_args = [command, *args]
    process = subprocess.Popen(
        process_args,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    output: list[str] = []
    decoder = codecs.getincrementaldecoder(locale.getencoding())()
    try:
        if process.stdout is not None:
            stdout = cast(BufferedReader, process.stdout)
            with stdout:
                # Preserve CR and ANSI updates from pseudo-terminal helpers.
                while chunk := stdout.read1(65536):
                    text = decoder.decode(chunk)
                    sys.stdout.write(text)
                    sys.stdout.flush()
                    output.append(text)
                tail = decoder.decode(b"", final=True)
                if tail:
                    sys.stdout.write(tail)
                    sys.stdout.flush()
                    output.append(tail)
        returncode = process.wait()
    except KeyboardInterrupt:
        if process.poll() is None:
            process.send_signal(signal.SIGINT)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        raise
    return subprocess.CompletedProcess(process_args, returncode, "".join(output))


def _run_in_setup(
    setup_dir: Path,
    command: str,
    runner: CommandRunner,
    quiet_success: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Execute a shell command inside an initialized wrapper.

    Inputs: setup directory, shell command, runner, and output-quieting policy.
    Returns: the completed command result.
    """
    return BuildEnvironment(setup_dir=setup_dir, runner=runner).run(
        command=command, quiet_success=quiet_success
    )


def _git_output(args: Sequence[str], cwd: Path, runner: CommandRunner) -> str:
    """Run Git and require a successful result.

    Inputs: Git arguments, working directory, and command runner.
    Returns: stripped command output; raises on failure.
    """
    result = runner("git", args, cwd)
    if result.returncode:
        raise RuntimeError((result.stdout or "git command failed").strip())
    return (result.stdout or "").strip()


def _run_logged(
    label: str,
    command: str,
    setup_dir: Path,
    runner: CommandRunner,
    log: RunLog,
) -> subprocess.CompletedProcess[str]:
    """Run a labeled build command and record its diagnostics.

    Inputs: label, command, wrapper directory, runner, and mutable run log.
    Returns: the completed command result.
    """
    return BuildEnvironment(setup_dir=setup_dir, runner=runner).logged(
        label=label, command=command, log=log
    )


@dataclass
class BuildEnvironment:
    """BuildEnvironment state and operations for one upgrade run."""

    setup_dir: Path
    runner: CommandRunner

    def run(self, command: str, quiet_success: bool = False) -> subprocess.CompletedProcess[str]:
        """Source the wrapper and execute a command without changing caller state.

        Inputs: shell command and whether successful output should be suppressed.
        Returns: the runner's completed process, preserving failure diagnostics.
        """
        init_script = self.setup_dir / "build/init-build-env"
        print(f"\n[wrapper] {command}", flush=True)
        if quiet_success:
            command = (
                "output_file=$(mktemp) || exit $?; "
                "trap 'rm -f \"$output_file\"' EXIT; "
                f'{command} >"$output_file" 2>&1; '
                "status=$?; "
                'if [ "$status" -ne 0 ]; then cat "$output_file"; fi; '
                'exit "$status"'
            )
        shell_command = f"source {shlex.quote(str(init_script))} >/dev/null && {command}"
        return self.runner("bash", ["-lc", shell_command], self.setup_dir / "build")

    def logged(self, label: str, command: str, log: RunLog) -> subprocess.CompletedProcess[str]:
        """Execute a command with phase markers and failure-log capture.

        Inputs: phase label, shell command, and mutable run log.
        Returns: the completed process and appends start/completion outcomes.
        """
        print(f"\n=== {label} ===", flush=True)
        log.outcomes.append(f"Started: {label}")
        result = _run_in_setup(self.setup_dir, command, self.runner)
        log.record(label, ["bash", "-lc", command], result)
        log.outcomes.append(f"Completed: {label}")
        return result
