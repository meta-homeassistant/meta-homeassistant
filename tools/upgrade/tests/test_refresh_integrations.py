"""Tests for refreshing integration metadata without upgrading Core."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ha_upgrade.commands import WorkflowBlocked
from ha_upgrade.metadata import _reconcile_manifest_integration_dependencies
from ha_upgrade.refresh import refresh_integrations, try_refresh_current_release
from ha_upgrade.reporting import RunLog
from ha_upgrade.workflow import run_upgrade


class RefreshIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.layer = self.root / "layer"
        self.source = self.root / "core"
        metadata = self.layer / "recipes-homeassistant/homeassistant/python3-homeassistant"
        metadata.mkdir(parents=True)
        self.revision = "a" * 40
        self.recipe = metadata.parent / "python3-homeassistant_2026.1.1.bb"
        self.recipe.write_text(f'SRCREV = "{self.revision}"\n')
        self.integrations = metadata / "integrations.inc"
        self.original = (
            'INTEGRATIONS = "\\\n    ${PN}-green \\\n    ${PN}-hardware \\\n"\n'
            'ALLOW_EMPTY:${PN}-green = "1"\n'
            'ALLOW_EMPTY:${PN}-hardware = "1"\n'
            'RRECOMMENDS:${PN} += "${INTEGRATIONS}"\n'
        )
        self.integrations.write_text(self.original)
        (metadata / "integrations-tests.inc").write_text("")
        for domain, dependencies in (("green", ["hardware"]), ("hardware", [])):
            directory = self.source / "homeassistant/components" / domain
            directory.mkdir(parents=True)
            (directory / "manifest.json").write_text(
                json.dumps({"domain": domain, "dependencies": dependencies})
            )
        (self.source / "tests/components").mkdir(parents=True)
        self.log = RunLog("2026.1.1")
        self.args = {
            "release": "2026.1.1",
            "layer_dir": self.layer,
            "setup_dir": self.root / "setup",
            "wrapper": "test",
            "target": "image",
            "source_dir": self.source,
            "runner": lambda *args: subprocess.CompletedProcess(args, 0, ""),
            "log": self.log,
        }
        self.git = self.enterContext(
            patch("ha_upgrade.refresh._git_output", side_effect=[self.revision, "", self.revision])
        )
        self.enterContext(patch("ha_upgrade.refresh._verify_local_source_mapping"))
        self.enterContext(patch("ha_upgrade.refresh._verify_wrapper", return_value=([], [])))
        self.env = self.enterContext(
            patch(
                "ha_upgrade.refresh._run_in_setup",
                side_effect=[
                    subprocess.CompletedProcess(
                        [], 0, f'FILE="{self.recipe}"\nPV="2026.1.1"\nSRCREV="{self.revision}"\n'
                    ),
                    subprocess.CompletedProcess([], 0, ""),
                ],
            )
        )

    def test_refreshes_and_reports_without_upgrading(self):
        directory = self.source / "homeassistant/components/missing"
        directory.mkdir()
        (directory / "manifest.json").write_text(
            json.dumps(
                {
                    "domain": "missing",
                    "requirements": ["example==1.0"],
                    "dependencies": ["green"],
                    "after_dependencies": ["hardware"],
                }
            )
        )
        refresh_integrations(**self.args)
        self.assertIn(
            'RDEPENDS:${PN}-green = "\\\n    ${PN}-hardware \\\n"',
            self.integrations.read_text(),
        )
        report = self.log.render_refresh()
        self.assertIn("no build or tests were run", report)
        self.assertIn("## Integrations not yet supported\n\n- `missing`", report)
        self.assertIn("Python requirements: `example==1.0`", report)
        self.assertIn("Required integrations: `green`", report)
        self.assertIn("Optional ordering dependencies: `hardware`", report)
        self.assertIn("Reason: Not packaged; refresh does not add integrations", report)
        self.assertNotIn("## Upstream integrations not currently supported", report)
        self.assertFalse((self.layer / "integration-summary-2026.1.1.md").exists())
        self.assertEqual(self.env.call_count, 2)

    def test_wrong_checkout_leaves_metadata_untouched(self):
        self.git.side_effect = ["b" * 40]
        with self.assertRaisesRegex(ValueError, "does not match recipe SRCREV"):
            refresh_integrations(**self.args)
        self.assertEqual(self.integrations.read_text(), self.original)
        self.env.assert_not_called()

    def test_missing_package_is_reported_once_and_metadata_is_unchanged(self):
        manifest = self.source / "homeassistant/components/green/manifest.json"
        manifest.write_text(json.dumps({"domain": "green", "dependencies": ["absent"]}))
        with self.assertRaisesRegex(RuntimeError, "required integration absent is not packaged"):
            refresh_integrations(**self.args)
        self.assertEqual(self.integrations.read_text(), self.original)
        report = self.log.render_refresh()
        self.assertIn("Refresh blocked; integration metadata was not changed.", report)
        self.assertEqual(report.count("`green` requires `absent`"), 1)
        self.assertNotIn("green: required integration absent is not packaged", report)

    def test_provider_blocker_is_included_once_in_log(self):
        directory = self.source / "homeassistant/components/missing"
        directory.mkdir()
        (directory / "manifest.json").write_text(
            json.dumps({"domain": "missing", "requirements": ["example==1.0"]})
        )
        blocker = "python3-client provider 1.0 is below required 2.0"
        with patch("ha_upgrade.refresh._check_provider_versions", return_value=[blocker]):
            with self.assertRaisesRegex(RuntimeError, blocker):
                refresh_integrations(**self.args)
        self.assertEqual(self.log.render_refresh().count(blocker), 1)
        self.assertIn("Python requirements: `example==1.0`", self.log.render_refresh())
        self.assertEqual(self.integrations.read_text(), self.original)

    def test_invalid_manifest_is_reported_as_a_refresh_blocker(self):
        directory = self.source / "homeassistant/components/invalid"
        directory.mkdir()
        (directory / "manifest.json").write_text("{")
        with self.assertRaisesRegex(WorkflowBlocked, "invalid manifest"):
            refresh_integrations(**self.args)
        self.assertIn("invalid manifest", self.log.render_refresh())

    def test_concurrent_metadata_edit_is_not_overwritten(self):
        edited = self.original + "# user change\n"

        def reconcile(candidate, source, supported):
            self.integrations.write_text(edited)
            return _reconcile_manifest_integration_dependencies(candidate, source, supported)

        with patch(
            "ha_upgrade.refresh._reconcile_manifest_integration_dependencies",
            side_effect=reconcile,
        ):
            with self.assertRaisesRegex(RuntimeError, "changed"):
                refresh_integrations(**self.args)
        self.assertEqual(self.integrations.read_text(), edited)


class AutomaticRefreshTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.layer = self.root / "layer"
        self.layer.mkdir()
        self.setup = self.root / "wrapper"
        (self.setup / "build").mkdir(parents=True)
        (self.setup / "build/init-build-env").touch()
        self.source = self.root / "source"
        (self.source / ".git").mkdir(parents=True)
        self.recipe = (
            self.layer / "recipes-homeassistant/homeassistant/python3-homeassistant_2026.1.1.bb"
        )
        self.revision = "a" * 40
        self.selected = (
            f'FILE="{self.recipe}"\nPV="2026.1.1"\nSRCREV="{self.revision}"\nS="{self.source}"\n'
        )
        self.args = {
            "release": "2026.1.1",
            "layer_dir": self.layer,
            "setup_dir": self.setup,
            "wrapper": "test",
            "target": "image",
            "runner": self.run_command,
            "log": RunLog("2026.1.1"),
        }
        self.commands = []
        self.env = self.enterContext(patch("ha_upgrade.refresh._run_in_setup"))
        self.git = self.enterContext(
            patch("ha_upgrade.refresh._git_output", return_value=self.revision)
        )
        self.refresh = self.enterContext(patch("ha_upgrade.refresh.refresh_integrations"))

    def run_command(self, command, args, cwd):
        self.commands.append((command, args))
        if args[0] == "clone":
            Path(args[-1]).mkdir()
        return subprocess.CompletedProcess([command, *args], 0, "")

    def test_same_release_automatically_refreshes(self):
        self.env.side_effect = [
            subprocess.CompletedProcess([], 0, self.selected),
            subprocess.CompletedProcess([], 0, ""),
        ]
        self.assertTrue(try_refresh_current_release(**self.args))
        self.assertEqual([args[0] for _, args in self.commands], ["clone", "checkout"])
        self.refresh.assert_called_once()
        self.assertEqual(self.refresh.call_args.kwargs["release"], "2026.1.1")

    def test_new_release_runs_normal_upgrade(self):
        self.env.return_value = subprocess.CompletedProcess([], 0, self.selected)
        self.args["release"] = "2026.2.0"
        self.assertFalse(try_refresh_current_release(**self.args))
        self.refresh.assert_not_called()
        self.assertEqual(self.env.call_count, 1)

    def test_existing_devtool_stage_is_resumed_not_refreshed(self):
        self.env.side_effect = [
            subprocess.CompletedProcess([], 0, self.selected),
            subprocess.CompletedProcess([], 0, "python3-homeassistant: /workspace/source\n"),
        ]
        self.assertFalse(try_refresh_current_release(**self.args))
        self.refresh.assert_not_called()
        self.assertEqual(self.commands, [])

    def test_mismatched_release_tag_never_refreshes(self):
        self.env.side_effect = [
            subprocess.CompletedProcess([], 0, self.selected),
            subprocess.CompletedProcess([], 0, ""),
        ]
        self.git.return_value = "b" * 40
        with self.assertRaisesRegex(RuntimeError, "does not match"):
            try_refresh_current_release(**self.args)
        self.refresh.assert_not_called()
        self.assertEqual(self.commands, [])

    def test_same_version_from_another_layer_is_not_refreshed(self):
        self.env.side_effect = [
            subprocess.CompletedProcess(
                [], 0, self.selected.replace(str(self.recipe), str(self.root / "other.bb"))
            ),
            subprocess.CompletedProcess([], 0, ""),
        ]
        with self.assertRaisesRegex(RuntimeError, "does not belong to the chosen layer"):
            try_refresh_current_release(**self.args)
        self.refresh.assert_not_called()
        self.assertEqual(self.commands, [])

    def test_missing_source_is_unpacked_before_refresh(self):
        source = self.root / "not-yet-unpacked"
        self.selected = self.selected.replace(str(self.source), str(source))

        def run_in_setup(_setup, command, _runner):
            if command.startswith("set -o pipefail"):
                return subprocess.CompletedProcess([], 0, self.selected)
            if command == "devtool status":
                return subprocess.CompletedProcess([], 0, "")
            self.assertEqual(command, "bitbake -c unpack python3-homeassistant")
            (source / ".git").mkdir(parents=True)
            return subprocess.CompletedProcess([], 0, "")

        self.env.side_effect = run_in_setup
        with (
            patch("ha_upgrade.refresh._verify_local_source_mapping"),
            patch("ha_upgrade.refresh._verify_wrapper", return_value=([], [])),
        ):
            self.assertTrue(try_refresh_current_release(**self.args))
        self.refresh.assert_called_once()

    def test_upgrade_entrypoint_returns_after_automatic_refresh(self):
        log_path = self.layer / "upgrade-logs/2026.1.1.md"
        log_path.parent.mkdir()
        log_path.write_text("old facts")

        def refresh(**kwargs):
            kwargs["log"].refresh_inventory = "# Current integration facts\n\n- green\n"
            return True

        with (
            patch("ha_upgrade.workflow.try_refresh_current_release", side_effect=refresh),
            patch("ha_upgrade.workflow.UpgradeWorkflow") as workflow,
        ):
            self.assertEqual(run_upgrade(**{k: v for k, v in self.args.items() if k != "log"}), 0)
        workflow.assert_not_called()
        self.assertEqual(log_path.read_text(), "# Current integration facts\n\n- green\n")
        self.assertFalse((self.layer / "integration-summary-2026.1.1.md").exists())

    def test_blocked_refresh_writes_existing_log_without_duplicating_findings(self):
        def refresh(**kwargs):
            kwargs["log"].refresh_inventory = "# Integration facts\n\n- missing prerequisite\n"
            raise WorkflowBlocked("Refresh", ["missing prerequisite"])

        with patch("ha_upgrade.workflow.try_refresh_current_release", side_effect=refresh):
            self.assertEqual(run_upgrade(**{k: v for k, v in self.args.items() if k != "log"}), 1)
        log = (self.layer / "upgrade-logs/2026.1.1.md").read_text()
        self.assertEqual(log.count("missing prerequisite"), 1)

    def test_preflight_failure_is_recorded_in_log(self):
        with patch(
            "ha_upgrade.workflow.try_refresh_current_release",
            side_effect=RuntimeError("Could not inspect the active recipe"),
        ):
            self.assertEqual(run_upgrade(**{k: v for k, v in self.args.items() if k != "log"}), 1)
        log = (self.layer / "upgrade-logs/2026.1.1.md").read_text()
        self.assertEqual(log.count("Could not inspect the active recipe"), 1)
