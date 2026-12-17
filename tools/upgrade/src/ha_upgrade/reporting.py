"""Upgrade reports and recipe validation results."""

from __future__ import annotations

import datetime as dt
import json
import re
import shlex
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class RecipeStatus:
    devtool_upgrade: str = "not required"
    compilation: str = "not run"
    ptest_present: str = "not checked"
    ptest_passed: str = "not run"


@dataclass
class UnsupportedIntegration:
    reasons: list[str]
    manifest: dict[str, object] | None


def _render_unsupported_integrations(
    integrations: dict[str, UnsupportedIntegration],
) -> list[str]:
    """Describe unsupported integrations and their manifest dependencies.

    Inputs: domain-to-details mapping.
    Returns: Markdown lines with reasons and available manifest facts.
    """
    lines = ["## Integrations not yet supported", ""]
    if not integrations:
        return [*lines, "- None"]
    for domain, integration in sorted(integrations.items()):
        lines.append(f"- `{domain}`")
        if integration.manifest is None:
            lines.append("  - Manifest dependency details unavailable.")
        else:
            for key, label in (
                ("requirements", "Python requirements"),
                ("dependencies", "Required integrations"),
                ("after_dependencies", "Optional ordering dependencies"),
            ):
                value = integration.manifest.get(key, [])
                if isinstance(value, list) and all(isinstance(item, str) for item in value):
                    rendered = ", ".join(f"`{item}`" for item in value) or "None"
                else:
                    rendered = f"Invalid manifest value: `{json.dumps(value)}`"
                lines.append(f"  - {label}: {rendered}")
        lines.append("  - Reason: " + "; ".join(integration.reasons))
    return lines


def _unsupported_integration_details(
    source_dir: Path, skipped: dict[str, list[str]]
) -> dict[str, UnsupportedIntegration]:
    """Attach upstream manifests to skipped integration diagnostics.

    Inputs: Core checkout and domain-to-reasons mapping.
    Returns: domain-to-details mapping for report rendering.
    """
    details = {domain: UnsupportedIntegration(reasons, None) for domain, reasons in skipped.items()}
    if not details:
        return details
    for path in sorted((source_dir / "homeassistant/components").glob("*/manifest.json")):
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(manifest, dict):
            continue
        domain = manifest.get("domain")
        if isinstance(domain, str) and domain in details:
            details[domain].manifest = manifest
    return details


@dataclass
class RunLog:
    release: str
    revision: str = ""
    planned_actions: list[str] = field(default_factory=list)
    commands: list[dict[str, object]] = field(default_factory=list)
    outcomes: list[str] = field(default_factory=list)
    open_tasks: list[str] = field(default_factory=list)
    manual_actions: list[str] = field(default_factory=list)
    recipe_status: dict[str, RecipeStatus] = field(default_factory=dict)
    unsupported_integrations: dict[str, UnsupportedIntegration] | None = None
    refresh_inventory: str = ""
    refresh_blockers: list[str] = field(default_factory=list)

    def render_refresh(self) -> str:
        """Render the current refresh facts without retaining prior runs.

        Inputs: this log's refresh inventory and blockers.
        Returns: the complete refresh Markdown log.
        """
        lines = (
            [self.refresh_inventory.rstrip()]
            if self.refresh_inventory
            else [f"# Home Assistant integration refresh: {self.release}"]
        )
        if self.refresh_inventory and self.unsupported_integrations is not None:
            before, separator, after = lines[0].partition(
                "## Upstream integrations not currently supported\n\n"
            )
            if separator:
                _, _, remaining = after.partition("\n\n")
                lines = [
                    before.rstrip(),
                    "",
                    "\n".join(_render_unsupported_integrations(self.unsupported_integrations)),
                    "",
                    remaining,
                ]
        if self.refresh_blockers:
            lines.extend(
                ["", "## Refresh blockers", ""]
                + [f"- {blocker}" for blocker in sorted(set(self.refresh_blockers))]
            )
        return "\n".join(lines).rstrip() + "\n"

    def recipe(self, name: str) -> RecipeStatus:
        """Look up or initialize mutable validation status for a recipe.

        Inputs: recipe or image target name.
        Returns: the status object retained in this run log.
        """
        if name not in self.recipe_status:
            self.recipe_status[name] = RecipeStatus()
        return self.recipe_status[name]

    def record(
        self, label: str, command: Sequence[str], result: subprocess.CompletedProcess[str]
    ) -> None:
        """Retain bounded diagnostics for unsuccessful commands.

        Inputs: command label, argv, and completed process.
        Returns: None; appends failure details without retaining successful output.
        """
        # Successful commands are summarized by outcomes; retain bounded failure
        # transcripts so a large BitBake log cannot swamp the review report.
        if result.returncode == 0:
            return
        output = result.stdout or ""
        if len(output) > 40000:
            output = (
                output[:4000]
                + "\n... output truncated; retaining beginning and final diagnostics ...\n"
                + output[-36000:]
            )
        self.commands.append(
            {
                "label": label,
                "command": shlex.join(command),
                "returncode": result.returncode,
                "output": output,
            }
        )

    def render(self) -> str:
        """Render the complete upgrade run and outstanding review actions.

        Inputs: this log's outcomes, recipe statuses, actions, and diagnostics.
        Returns: a Markdown report including incomplete and failed operations.
        """
        lines = [
            f"# Home Assistant upgrade run: {self.release}",
            "",
            f"Timestamp: `{dt.datetime.now().astimezone().isoformat(timespec='seconds')}`",
            f"Source commit: `{self.revision or 'unresolved'}`",
            "",
        ]
        lines.extend(f"- {outcome}" for outcome in self.outcomes)
        lines.extend(["", "## Planned actions", ""])
        if self.planned_actions:
            lines.extend(f"- {action}" for action in self.planned_actions)
        else:
            lines.append("- No actions were planned before the workflow stopped.")
        lines.extend(["", "## Open tasks requiring attention", ""])
        if self.open_tasks:
            lines.extend(f"- {task}" for task in sorted(set(self.open_tasks)))
        else:
            lines.append("- None")
        if self.unsupported_integrations is not None:
            lines.extend(["", *_render_unsupported_integrations(self.unsupported_integrations)])
        lines.extend(
            [
                "",
                "## Recipe Validation Summary",
                "",
                "| Recipe or target | devtool upgrade | compilation | ptest present | ptest passed |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        if self.recipe_status:
            for name, status in sorted(self.recipe_status.items()):
                cells = (
                    name,
                    status.devtool_upgrade,
                    status.compilation,
                    status.ptest_present,
                    status.ptest_passed,
                )
                escaped = [str(cell).replace("|", "\\|").replace("\n", " ") for cell in cells]
                lines.append("| " + " | ".join(escaped) + " |")
        else:
            lines.append("| None | - | - | - | - |")
        lines.extend(["", "## Manual Finish After Review", ""])
        if self.manual_actions:
            lines.append("The workflow did not execute these commands:")
            lines.extend(f"- `{action}`" for action in self.manual_actions)
        else:
            lines.append("- Not ready; validation has not completed successfully.")
        for entry in self.commands:
            lines.extend(
                [
                    "",
                    f"## {entry['label']} (exit {entry['returncode']})",
                    "",
                    f"`{entry['command']}`",
                    "",
                    "```text",
                    str(entry["output"]).rstrip(),
                    "```",
                ]
            )
        return "\n".join(lines).rstrip() + "\n"


def _ensure_fresh_artifacts(layer_dir: Path, release: str) -> tuple[Path, Path]:
    """Derive safe report and log destinations for a release.

    Inputs: layer directory and release identifier.
    Returns: inventory report and upgrade log paths; creates no files.
    """
    safe_release = re.sub(r"[^A-Za-z0-9._+-]", "_", release)
    report_path = layer_dir / f"integration-summary-{safe_release}.md"
    log_path = layer_dir / "upgrade-logs" / f"{safe_release}.md"
    return report_path, log_path


def _prepare_run_log(log_path: Path) -> None:
    """Reserve a clean log destination for the current attempt.

    Inputs: upgrade log path.
    Returns: None; creates its parent directory and replaces any prior log.
    """
    # The path is reserved at startup, not a completion marker. run_upgrade's
    # finally block writes the terminal result, including handled interruptions.
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if log_path.exists():
        log_path.unlink()
    log_path.touch()


def _append_report_results(
    report: str,
    log: RunLog,
    blockers: Sequence[str],
    metadata_changes: Sequence[str] = (),
    review_actions: Sequence[str] = (),
) -> str:
    """Append upgrade outcomes and review instructions to an inventory.

    Inputs: inventory text, run log, blockers, metadata diff, and manual actions.
    Returns: the combined Markdown report.
    """
    lines = [report.rstrip()]
    if log.unsupported_integrations is not None:
        lines.extend(["", *_render_unsupported_integrations(log.unsupported_integrations)])
    lines.extend(["", "## Upgrade workflow results", ""])
    lines.extend(f"- {outcome}" for outcome in log.outcomes)
    lines.extend(f"- BLOCKED: {blocker}" for blocker in blockers)
    if review_actions:
        lines.extend(["", "## Manual Finish After Review", ""])
        lines.append("The workflow intentionally did not run these commands.")
        lines.extend(f"- `{command}`" for command in review_actions)
    if metadata_changes:
        lines.extend(["", "## Metadata changes", "", "```diff"])
        lines.extend(metadata_changes)
        lines.append("```")
    return "\n".join(lines).rstrip() + "\n"
