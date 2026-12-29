"""Offline unit tests for the Home Assistant Core upgrade workflow."""

import json
import re
import shlex
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from ha_upgrade.commands import _run, _run_in_setup
from ha_upgrade.constants import _verify_local_source_mapping
from ha_upgrade.metadata import (
    _add_new_regular_tests,
    _add_resolvable_integrations,
    _reconcile_core_recipe,
    _reconcile_manifest_integration_dependencies,
    _remove_removed_integrations,
    _replace_integration_dependencies,
)
from ha_upgrade.providers import (
    _active_layer_paths,
    _check_provider_versions,
    _check_recipe_output_package,
    _parse_active_recipe_versions,
    _parse_devtool_workspace_recipes,
    _provider_plan_actions,
    _required_recipe_versions,
    _resolve_provider_srcrev,
    _stage_insufficient_providers,
)
from ha_upgrade.reporting import (
    RunLog,
    UnsupportedIntegration,
    _ensure_fresh_artifacts,
    _prepare_run_log,
    _render_unsupported_integrations,
    _unsupported_integration_details,
)
from ha_upgrade.validation import _run_dependency_ptests, _verify_wrapper
from ha_upgrade.workflow import run_upgrade
from ha_upgrade.workspace import (
    _discard_pristine_failed_upgrade,
    _load_upgrade_state,
    _redirect_staged_integration_requires,
    _save_upgrade_state,
    _staged_integration_metadata_paths,
    _staged_source_matches_release,
    resolve_release_commit,
)


class NewIntegrationPackageTests(unittest.TestCase):
    def test_unsupported_report_handles_missing_and_invalid_manifest_data(self):
        rendered = "\n".join(
            _render_unsupported_integrations(
                {
                    "missing": UnsupportedIntegration(["missing manifest"], None),
                    "invalid": UnsupportedIntegration(
                        ["invalid metadata"], {"dependencies": "sensor"}
                    ),
                }
            )
        )
        self.assertIn("Manifest dependency details unavailable", rendered)
        self.assertIn('Required integrations: Invalid manifest value: `"sensor"`', rendered)
        self.assertIn("Python requirements: None", rendered)
        self.assertEqual(_render_unsupported_integrations({})[-1], "- None")

    def test_reads_dependencies_from_manifest_with_different_directory_name(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir)
            directory = source / "homeassistant/components/other_name"
            directory.mkdir(parents=True)
            (directory / "manifest.json").write_text(
                json.dumps({"domain": "example", "requirements": ["example==1.0"]}),
                encoding="utf-8",
            )
            details = _unsupported_integration_details(
                source, {"example": ["manifest is not in the expected domain directory"]}
            )

        report = "\n".join(_render_unsupported_integrations(details))
        self.assertIn("Python requirements: `example==1.0`", report)
        self.assertIn("manifest is not in the expected domain directory", report)

    def test_only_stages_resolvable_packages_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            metadata = root / "integrations.inc"
            metadata.write_text(
                'INTEGRATIONS = "\\\n    ${PN}-existing \\\n"\n'
                'PACKAGES += "${INTEGRATIONS}"\n'
                'ALLOW_EMPTY:${PN}-existing = "1"\n\n'
                'RRECOMMENDS:${PN} += "${INTEGRATIONS}"\n',
                encoding="utf-8",
            )
            manifests = {
                "simple": {},
                "with_library": {"requirements": ["example-lib==2.0"]},
                "missing": {"requirements": ["missing-lib==1.0"]},
                "old": {"requirements": ["old-lib==2.0"]},
                "extra": {"requirements": ["example-lib[feature]==2.0"]},
                "split": {"requirements": ["split-lib==1.0"]},
                "dependent": {"dependencies": ["existing"]},
            }
            for domain, data in manifests.items():
                directory = root / "homeassistant/components" / domain
                directory.mkdir(parents=True)
                (directory / "manifest.json").write_text(
                    json.dumps({"domain": domain, **data}), encoding="utf-8"
                )
            upstream = {
                "existing": {},
                "simple": {},
                "with_library": {"python3-example-lib": "2.0"},
                "missing": {"python3-missing-lib": "1.0"},
                "old": {"python3-old-lib": "2.0"},
                "extra": {"python3-example-lib": "2.0"},
                "split": {"python3-split-lib": "1.0"},
                "dependent": {},
            }
            active = {
                "python3-example-lib": "2.1",
                "python3-old-lib": "1.0",
                "python3-split-lib": "1.0",
            }

            def output_package_error(recipe):
                if recipe == "python3-split-lib":
                    return "python3-split-lib recipe does not declare the matching output package"
                return None

            added, skipped = _add_resolvable_integrations(
                metadata, root, upstream, {"existing"}, active, output_package_error
            )
            updated = metadata.read_text(encoding="utf-8")
            added_again, skipped_again = _add_resolvable_integrations(
                metadata, root, upstream, {"existing"} | added, active, output_package_error
            )

            self.assertEqual(added, {"dependent", "simple", "with_library"})
            self.assertEqual(added_again, set())
            self.assertEqual(skipped_again, skipped)
            self.assertEqual(metadata.read_text(encoding="utf-8"), updated)
            self.assertIn('ALLOW_EMPTY:${PN}-simple = "1"', updated)
            self.assertIn('ALLOW_EMPTY:${PN}-with-library = "1"', updated)
            self.assertEqual(
                re.findall(r"(?m)^(ALLOW_EMPTY:\S+|RRECOMMENDS)", updated),
                [
                    "ALLOW_EMPTY:${PN}-dependent",
                    "ALLOW_EMPTY:${PN}-existing",
                    "ALLOW_EMPTY:${PN}-simple",
                    "ALLOW_EMPTY:${PN}-with-library",
                    "RRECOMMENDS",
                ],
            )
            self.assertIn("python3-example-lib (>=2.0)", updated)
            self.assertIn("no exact active provider", skipped["missing"][0])
            self.assertIn("below required", skipped["old"][0])
            self.assertIn("extras need review", skipped["extra"][0])
            self.assertIn("does not declare", skipped["split"][0])
            for domain in skipped:
                self.assertNotIn(f"${{PN}}-{domain}", updated)
            self.assertEqual(
                _replace_integration_dependencies(metadata, upstream, {"existing"} | added, active),
                [],
            )
            reconciled = metadata.read_text(encoding="utf-8")
            self.assertIn("python3-example-lib (>=2.0)", reconciled)
            self.assertIn('ALLOW_EMPTY:${PN}-simple = "1"', reconciled)

    def test_skips_unsafe_and_conflicting_package_names(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            metadata = root / "integrations.inc"
            metadata.write_text('INTEGRATIONS = "\\\n    ${PN}-existing \\\n"\n')
            added, skipped = _add_resolvable_integrations(
                metadata,
                root,
                {"existing": {}, "../invalid": {}, "ptest": {}, "missing_manifest": {}},
                {"existing"},
                {},
                lambda recipe: None,
            )
        self.assertEqual(added, set())
        self.assertIn("cannot be safely mapped", skipped["../invalid"][0])
        self.assertIn("reserved", skipped["ptest"][0])
        self.assertIn("manifest is not", skipped["missing_manifest"][0])


class ManifestIntegrationDependencyTests(unittest.TestCase):
    def test_unavailable_requirement_does_not_remove_existing_dependencies(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            metadata = Path(temp_dir) / "integrations.inc"
            original = (
                'INTEGRATIONS = "\\\n    ${PN}-green \\\n"\n'
                'RDEPENDS:${PN}-green = "\\\n    python3-old (>=1.0) \\\n"\n'
            )
            metadata.write_text(original)
            blockers = _replace_integration_dependencies(
                metadata, {"green": {"python3-missing": "1.0"}}, {"green"}, {}
            )
            self.assertTrue(blockers)
            self.assertEqual(metadata.read_text(), original)

    def test_adds_missing_python_dependency_stanza(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            metadata = Path(temp_dir) / "integrations.inc"
            metadata.write_text(
                'INTEGRATIONS = "\\\n    ${PN}-green \\\n"\nALLOW_EMPTY:${PN}-green = "1"\n'
            )
            blockers = _replace_integration_dependencies(
                metadata, {"green": {"python3-client": "1.0"}}, {"green"}, {"python3-client": "1.0"}
            )
            self.assertEqual(blockers, [])
            self.assertIn(
                'RDEPENDS:${PN}-green = "\\\n    python3-client (>=1.0)', metadata.read_text()
            )

    def test_generates_required_edges_and_preserves_manual_dependencies(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            metadata = root / "integrations.inc"
            metadata.write_text(
                'INTEGRATIONS = "\\\n    ${PN}-green \\\n    ${PN}-hardware \\\n'
                '    ${PN}-other-device \\\n"\n'
                'RDEPENDS:${PN}-green += "${PN}-hardware"\n'
                "# BEGIN generated manifest integration dependencies\n"
                'RDEPENDS:${PN}-green += "${PN}-other-device"\n'
                "# END generated manifest integration dependencies\n"
                'RRECOMMENDS:${PN} += "${INTEGRATIONS}"\n'
            )
            for domain, dependencies in (
                ("green", ["hardware", "other_device"]),
                ("hardware", []),
                ("other_device", []),
            ):
                directory = root / "homeassistant/components" / domain
                directory.mkdir(parents=True)
                (directory / "manifest.json").write_text(
                    json.dumps(
                        {
                            "domain": domain,
                            "dependencies": dependencies,
                            "after_dependencies": ["not_packaged"],
                        }
                    )
                )
            supported = {"green", "hardware", "other_device"}
            self.assertEqual(
                _reconcile_manifest_integration_dependencies(metadata, root, supported), []
            )
            first = metadata.read_text()
            self.assertIn(
                'RDEPENDS:${PN}-green += "\\\n    ${PN}-hardware \\\n    ${PN}-other-device \\\n"',
                first,
            )
            self.assertNotIn("BEGIN generated manifest integration dependencies", first)
            self.assertNotIn("${PN}-not-packaged", first)
            self.assertEqual(
                _reconcile_manifest_integration_dependencies(metadata, root, supported), []
            )
            self.assertEqual(metadata.read_text(), first)
            (root / "homeassistant/components/green/manifest.json").write_text(
                json.dumps({"domain": "green", "dependencies": ["hardware"]})
            )
            self.assertEqual(
                _reconcile_manifest_integration_dependencies(metadata, root, supported), []
            )
            updated = metadata.read_text()
            green_dependencies = updated.split("RDEPENDS:${PN}-green", 1)[1].split(
                "RRECOMMENDS", 1
            )[0]
            self.assertNotIn("${PN}-other-device", green_dependencies)
            self.assertIn("${PN}-hardware", green_dependencies)
            self.assertNotIn("BEGIN generated manifest integration dependencies", updated)

    def test_missing_dependency_blocks_without_modifying_metadata(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            metadata = root / "integrations.inc"
            original = 'INTEGRATIONS = "\\\n    ${PN}-green \\\n"\n'
            metadata.write_text(original)
            directory = root / "homeassistant/components/green"
            directory.mkdir(parents=True)
            (directory / "manifest.json").write_text(
                json.dumps({"domain": "green", "dependencies": ["not_packaged"]})
            )
            blockers = _reconcile_manifest_integration_dependencies(metadata, root, {"green"})
            self.assertEqual(blockers, ["green: required integration not_packaged is not packaged"])
            self.assertEqual(metadata.read_text(), original)

    def test_keeps_layer_specific_edges_without_manifest_requirements(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            metadata = root / "integrations.inc"
            metadata.write_text(
                'INTEGRATIONS = "\\\n'
                "    ${PN}-broadlink \\\n"
                '    ${PN}-kitchen-sink \\\n"\n'
                'ALLOW_EMPTY:${PN}-broadlink = "1"\n'
                'ALLOW_EMPTY:${PN}-kitchen-sink = "1"\n'
            )
            for domain in ("broadlink", "kitchen_sink"):
                manifest = root / "homeassistant/components" / domain / "manifest.json"
                manifest.parent.mkdir(parents=True)
                manifest.write_text(json.dumps({"domain": domain, "dependencies": []}))

            blockers = _reconcile_manifest_integration_dependencies(
                metadata, root, {"broadlink", "kitchen_sink"}
            )
            updated = metadata.read_text()

        self.assertEqual(blockers, [])
        self.assertIn(
            'RDEPENDS:${PN}-broadlink = "\\\n'
            "    ${PN}-infrared \\\n"
            "    ${PN}-radio-frequency \\\n"
            '"',
            updated,
        )
        self.assertIn(
            'RDEPENDS:${PN}-kitchen-sink = "\\\n'
            "    ${PN}-infrared \\\n"
            "    ${PN}-radio-frequency \\\n"
            '"',
            updated,
        )

    def test_merges_manifest_and_layer_specific_edges(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            metadata = root / "integrations.inc"
            metadata.write_text(
                'INTEGRATIONS = "\\\n    ${PN}-zha \\\n    ${PN}-homeassistant-hardware \\\n"\n'
                'ALLOW_EMPTY:${PN}-zha = "1"\n'
                'ALLOW_EMPTY:${PN}-homeassistant-hardware = "1"\n'
            )
            zha_manifest = root / "homeassistant/components/zha/manifest.json"
            zha_manifest.parent.mkdir(parents=True)
            zha_manifest.write_text(
                json.dumps({"domain": "zha", "dependencies": ["homeassistant_hardware"]})
            )
            hardware_manifest = (
                root / "homeassistant/components/homeassistant_hardware/manifest.json"
            )
            hardware_manifest.parent.mkdir(parents=True)
            hardware_manifest.write_text(
                json.dumps({"domain": "homeassistant_hardware", "dependencies": []})
            )

            blockers = _reconcile_manifest_integration_dependencies(
                metadata, root, {"zha", "homeassistant_hardware"}
            )
            updated = metadata.read_text()

        self.assertEqual(blockers, [])
        self.assertIn(
            'RDEPENDS:${PN}-zha = "\\\n'
            "    ${PN}-homeassistant-hardware \\\n"
            "    ${PN}-infrared \\\n"
            '"',
            updated,
        )


class ProviderCatalogTests(unittest.TestCase):
    def test_invalid_saved_provider_state_is_not_silently_discarded(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            setup = Path(temp_dir)
            workspace = setup / "build/workspace"
            workspace.mkdir(parents=True)
            (workspace / ".ha-upgrade-2026.1.1.json").write_text(
                json.dumps({"release": "2026.1.1", "staged_dependencies": []})
            )
            with self.assertRaisesRegex(RuntimeError, "staged_dependencies"):
                _stage_insufficient_providers(
                    {}, {}, setup, "2026.1.1", [], _run, RunLog("2026.1.1")
                )

    def test_partial_workspace_with_ignored_files_is_preserved(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir)
            subprocess.run(["git", "init", "-q"], cwd=source, check=True)
            (source / ".gitignore").write_text("local.txt\n")
            subprocess.run(["git", "add", ".gitignore"], cwd=source, check=True)
            subprocess.run(
                [
                    "git",
                    "-c",
                    "user.name=Test",
                    "-c",
                    "user.email=test@example.com",
                    "commit",
                    "-qm",
                    "base",
                ],
                cwd=source,
                check=True,
            )
            subprocess.run(["git", "tag", "devtool-base-2.0"], cwd=source, check=True)
            (source / "local.txt").write_text("keep me")

            def runner(command, args, cwd):
                return subprocess.run([command, *args], cwd=cwd, capture_output=True, text=True)

            blocker = _discard_pristine_failed_upgrade(source, "2.0", runner)
            self.assertIsNotNone(blocker)
            self.assertEqual((source / "local.txt").read_text(), "keep me")

    def test_release_resolution_uses_the_peeled_exact_tag(self):
        tag_hash, commit_hash = "a" * 40, "b" * 40
        output = f"{commit_hash}\trefs/tags/2026.1.1^{{}}\n{tag_hash}\trefs/tags/2026.1.1\n"

        def runner(*_args):
            return subprocess.CompletedProcess([], 0, output)

        self.assertEqual(resolve_release_commit("2026.1.1", Path("/"), runner), commit_hash)

    def test_invalid_release_resolution_is_rejected(self):
        def runner(*_args):
            return subprocess.CompletedProcess([], 0, "bogus refs/tags/2026.1.1\n")

        with self.assertRaises(RuntimeError):
            resolve_release_commit("2026.1.1", Path("/"), runner)

    def test_checks_declared_and_renamed_recipe_output_packages(self):
        log = RunLog("2026.1")
        for outputs, expected in (
            (["python3-test python3-test-dev", ""], None),
            (["python3-test-dev"], "does not declare the matching output package"),
            (["python3-test", "python3-other"], "renamed to python3-other"),
        ):
            with self.subTest(outputs=outputs):
                results = [subprocess.CompletedProcess([], 0, output) for output in outputs]
                with patch("ha_upgrade.providers._run_in_setup", side_effect=results):
                    error = _check_recipe_output_package("python3-test", Path("/setup"), _run, log)
                if expected is None:
                    self.assertIsNone(error)
                else:
                    self.assertIn(expected, error)

    def test_failed_recipe_output_query_stops_workflow(self):
        with (
            patch(
                "ha_upgrade.providers._run_in_setup",
                return_value=subprocess.CompletedProcess([], 1, "query failed"),
            ),
            self.assertRaisesRegex(RuntimeError, "query failed"),
        ):
            _check_recipe_output_package("python3-test", Path("/setup"), _run, RunLog("2026.1"))

    def test_parses_bitbake_layer_path_column(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            layer = Path(temp_dir) / "layer"
            layer.mkdir()
            paths = _active_layer_paths(f"layer-name {layer} 8\n")
        self.assertEqual(paths, [layer.resolve()])

    def test_parses_bitbake_recipe_summary(self):
        self.assertEqual(
            _parse_active_recipe_versions(
                "python3-alpha :1.2.3\npython3-beta :4.5-r0\nother-recipe :2.0\n"
            ),
            {"python3-alpha": "1.2.3", "python3-beta": "4.5"},
        )

    def test_parses_devtool_workspace_recipe_listing(self):
        self.assertEqual(
            _parse_devtool_workspace_recipes(
                "NOTE: Starting bitbake server...\n"
                "python3-alpha: /workspace/sources/python3-alpha "
                "(/workspace/recipes/python3-alpha/python3-alpha.bb)\n"
                "python3-beta: /workspace/sources/python3-beta "
                "(/workspace/recipes/python3-beta/python3-beta.bb)\n"
            ),
            {"python3-alpha", "python3-beta"},
        )

    def test_bitbake_recipe_revision_does_not_break_provider_version_check(self):
        active_recipes = _parse_active_recipe_versions(
            "python3-anel-pwrctrl-homeassistant :0.0.1.dev2-r0\n"
        )

        blockers = _check_provider_versions(
            {"anel_pwrctrl": {"python3-anel-pwrctrl-homeassistant": "0.0.1.dev2"}},
            {"anel_pwrctrl"},
            active_recipes,
        )
        staged, staging_blockers = _stage_insufficient_providers(
            {"python3-anel-pwrctrl-homeassistant": "0.0.1.dev2"},
            active_recipes,
            Path("/unused/setup"),
            "2026.3.1",
            [],
            lambda *_args: self.fail("an up-to-date provider must not be upgraded"),
            RunLog("2026.3.1"),
        )

        self.assertEqual(blockers, [])
        self.assertEqual(staged, [])
        self.assertEqual(staging_blockers, [])

    def test_provider_plan_summarizes_satisfied_versions_and_lists_actions(self):
        actions = _provider_plan_actions(
            {
                "python3-ready": "1.0",
                "python3-update": "2.0",
                "python3-missing": "1.0",
            },
            {"python3-ready": "1.1", "python3-update": "1.9"},
        )

        self.assertEqual(len(actions), 4)
        self.assertIn("Reuse 1 providers", actions[1])
        self.assertIn("python3-update (1.9 -> 2.0)", actions[2])
        self.assertIn("python3-missing (no exact active provider)", actions[3])
        self.assertNotIn("Reuse python3-ready", "\n".join(actions))

    def test_required_versions_are_pep440_normalized(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            core_recipe = Path(temp_dir) / "python3-homeassistant.bb"
            core_recipe.write_text(
                'RDEPENDS:${PN} = "\\\n    python3-zeroconf (>=0.154.00) \\\n"\n',
                encoding="utf-8",
            )
            required = _required_recipe_versions(
                {"simplisafe": {"python3-simplisafe-python": "2026.09.0"}},
                {"simplisafe"},
                core_recipe,
            )

        # PyPI publishes simplisafe-python==2026.09.0 as 2026.9.0, so devtool
        # must ask for the normalized version to find the release file.
        self.assertEqual(required["python3-simplisafe-python"], "2026.9.0")
        self.assertEqual(required["python3-zeroconf"], "0.154.0")

    def test_resolves_requested_git_tag_to_commit_without_mutating_remote(self):
        with (
            patch(
                "ha_upgrade.providers._run_in_setup",
                side_effect=[
                    subprocess.CompletedProcess([], 0, "old-commit\n"),
                    subprocess.CompletedProcess(
                        [],
                        0,
                        "git://github.com/example/provider.git;protocol=https;tag=0.46.0;branch=main\n",
                    ),
                    subprocess.CompletedProcess([], 0, "0.46.0\n"),
                ],
            ),
            patch(
                "ha_upgrade.commands._run",
                return_value=subprocess.CompletedProcess(
                    [],
                    0,
                    "0123456789abcdef0123456789abcdef01234567\trefs/tags/0.46.2\n",
                ),
            ) as run_git,
        ):
            revision, branch, blocker = _resolve_provider_srcrev(
                "python3-provider",
                "0.46.2",
                Path("/setup"),
                lambda command, args, cwd: run_git(command, args, cwd),
                RunLog("2026.3.1"),
            )

        self.assertEqual(revision, "0123456789abcdef0123456789abcdef01234567")
        self.assertIsNone(blocker)
        self.assertEqual(branch, "main")
        self.assertEqual(run_git.call_args.args[0], "git")
        self.assertEqual(run_git.call_args.args[1][0], "ls-remote")

    def test_blocks_git_source_without_versioned_tag(self):
        with patch(
            "ha_upgrade.providers._run_in_setup",
            side_effect=[
                subprocess.CompletedProcess([], 0, "old-commit\n"),
                subprocess.CompletedProcess(
                    [],
                    0,
                    "git://github.com/example/provider.git;protocol=https;branch=main\n",
                ),
                subprocess.CompletedProcess([], 0, "0.46.0\n"),
            ],
        ):
            revision, branch, blocker = _resolve_provider_srcrev(
                "python3-provider",
                "0.46.2",
                Path("/setup"),
                lambda *_args: self.fail("must not query an ambiguous Git ref"),
                RunLog("2026.3.1"),
            )

        self.assertIsNone(revision)
        self.assertIn("derive the requested Git tag", blocker or "")


class UpgradeArtifactTests(unittest.TestCase):
    def test_log_path_is_stable_and_named_for_release(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            report_path, log_path = _ensure_fresh_artifacts(Path(temp_dir), "2026.3.1")

        self.assertEqual(report_path.name, "integration-summary-2026.3.1.md")
        self.assertEqual(log_path.name, "2026.3.1.md")
        self.assertEqual(log_path.parent.name, "upgrade-logs")

    def test_preparing_log_replaces_previous_same_release_log(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            log_path = Path(temp_dir) / "upgrade-logs/2026.3.1.md"
            log_path.parent.mkdir()
            log_path.write_text("previous run", encoding="utf-8")

            _prepare_run_log(log_path)

            self.assertTrue(log_path.is_file())
            self.assertEqual(log_path.read_text(encoding="utf-8"), "")

    def test_reports_missing_and_insufficient_active_providers(self):
        blockers = _check_provider_versions(
            {"sensor": {"python3-sensor": "2.0", "python3-missing": "1.0"}},
            {"sensor"},
            {"python3-sensor": "1.9"},
        )
        self.assertEqual(
            blockers,
            [
                "No exact active provider for python3-missing",
                "python3-sensor provider 1.9 is below required 2.0",
            ],
        )

    def test_validates_local_source_mapping_relative_to_config_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            layer = root / "sources/meta-homeassistant"
            layer.mkdir(parents=True)
            config_dir = root / "configurations"
            config_dir.mkdir()
            (config_dir / "local-sources.json").write_text(
                '{"sources":{"meta-homeassistant":{"local":{"path":"../sources/meta-homeassistant"}}}}',
                encoding="utf-8",
            )
            _verify_local_source_mapping(layer)

    def test_wrapper_target_failure_is_returned_as_blocker_not_exception(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            layer = root / "layer"
            layer.mkdir()
            setup = root / "setup"
            (setup / "build").mkdir(parents=True)
            (setup / "build/init-build-env").write_text("", encoding="utf-8")
            (setup / "layer").mkdir()
            calls = [
                subprocess.CompletedProcess([], 0, f"homeassistant {layer}\n"),
                subprocess.CompletedProcess([], 1, "missing dependency"),
            ]
            with patch("ha_upgrade.validation._run_in_setup", side_effect=calls):
                active_layers, blockers = _verify_wrapper(
                    layer,
                    setup,
                    "wrapper",
                    "homeassistant-image",
                    lambda *_args: subprocess.CompletedProcess([], 0, ""),
                    RunLog("2026.3.1"),
                )

        self.assertEqual(active_layers, [layer.resolve()])
        self.assertEqual(len(blockers), 1)
        self.assertIn("currently unbuildable", blockers[0])


class CommandOutputTests(unittest.TestCase):
    def test_quiet_setup_command_emits_output_only_on_failure(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            setup_dir = Path(temp_dir)
            build_dir = setup_dir / "build"
            build_dir.mkdir()
            (build_dir / "init-build-env").write_text("", encoding="utf-8")

            with redirect_stdout(StringIO()):
                success = _run_in_setup(
                    setup_dir,
                    "printf 'quiet-success-output'",
                    _run,
                    quiet_success=True,
                )
                failure = _run_in_setup(
                    setup_dir,
                    "printf 'quiet-failure-diagnostic'; exit 7",
                    _run,
                    quiet_success=True,
                )

        self.assertEqual(success.returncode, 0)
        self.assertEqual(success.stdout, "")
        self.assertEqual(failure.returncode, 7)
        self.assertIn("quiet-failure-diagnostic", failure.stdout)


class UpgradeStateTests(unittest.TestCase):
    def test_run_log_omits_successful_command_transcripts(self):
        log = RunLog("2026.3.1")
        log.planned_actions.append("Build homeassistant-image after compiling changed recipes.")
        log.record(
            "Query active recipe catalog",
            ["bitbake", "-s"],
            subprocess.CompletedProcess([], 0, "thousands of recipe rows"),
        )
        rendered = log.render()

        self.assertNotIn("Query active recipe catalog", rendered)
        self.assertNotIn("thousands of recipe rows", rendered)
        self.assertIn("## Planned actions", rendered)
        self.assertIn("Build homeassistant-image after compiling changed recipes.", rendered)

    def test_run_log_retains_failed_command_diagnostics(self):
        log = RunLog("2026.3.1")
        log.record(
            "Build image",
            ["bitbake", "homeassistant-image"],
            subprocess.CompletedProcess([], 1, "ERROR: No provider for missing-recipe"),
        )
        rendered = log.render()

        self.assertIn("## Build image (exit 1)", rendered)
        self.assertIn("ERROR: No provider for missing-recipe", rendered)

    def test_state_round_trip_supports_resuming_staged_recipes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            setup = Path(temp_dir)
            state = _load_upgrade_state(setup, "2026.3.1")
            state["staged_dependencies"] = {
                "python3-provider": {"owner": "/layers/meta-ha", "requested": "1.2.3"}
            }
            _save_upgrade_state(setup, "2026.3.1", state)
            resumed = _load_upgrade_state(setup, "2026.3.1")

        self.assertEqual(resumed, state)

    def test_resumes_a_staged_provider_using_saved_owner(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            setup = root / "setup"
            recipe_dir = setup / "build/workspace/recipes/python3-provider"
            recipe_dir.mkdir(parents=True)
            owner = root / "layers/meta-provider"
            owner.mkdir(parents=True)
            state = _load_upgrade_state(setup, "2026.3.1")
            state["staged_dependencies"] = {
                "python3-provider": {
                    "owner": str(owner),
                    "requested": "1.2.0",
                    "status": "staged",
                }
            }
            _save_upgrade_state(setup, "2026.3.1", state)

            staged, blockers = _stage_insufficient_providers(
                {"python3-provider": "1.2.0"},
                {"python3-provider": "1.2.0"},
                setup,
                "2026.3.1",
                [owner],
                lambda *_args: self.fail("resuming a staged provider must not rerun devtool"),
                RunLog("2026.3.1"),
            )

        self.assertEqual(staged, [("python3-provider", owner)])
        self.assertEqual(blockers, [])

    def test_preserves_existing_modify_workspace_without_rerunning_devtool(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            setup = root / "setup"
            (setup / "build/workspace/sources/python3-provider").mkdir(parents=True)
            appends = setup / "build/workspace/appends"
            appends.mkdir(parents=True)
            (appends / "python3-provider_1.0.bbappend").write_text("", encoding="utf-8")
            owner = root / "layers/meta-provider"
            owner.mkdir(parents=True)
            state = _load_upgrade_state(setup, "2026.3.1")
            state["staged_dependencies"] = {
                "python3-provider": {
                    "owner": str(owner),
                    "requested": "2.0.0",
                    "status": "staging",
                }
            }
            _save_upgrade_state(setup, "2026.3.1", state)
            log = RunLog("2026.3.1")

            staged, blockers = _stage_insufficient_providers(
                {"python3-provider": "2.0.0"},
                {"python3-provider": "1.0.0"},
                setup,
                "2026.3.1",
                [owner],
                lambda *_args: self.fail("must not rerun devtool for an existing source workspace"),
                log,
            )

        self.assertEqual(staged, [])
        self.assertEqual(len(blockers), 1)
        self.assertIn("Existing devtool workspace", blockers[0])
        self.assertIn("preserved for review", blockers[0])
        self.assertEqual(
            log.recipe("python3-provider").devtool_upgrade,
            "incomplete; workspace preserved",
        )

    def test_retries_pristine_partial_upgrade_without_creating_backup(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            setup = root / "setup"
            source_dir = setup / "build/workspace/sources/python3-provider"
            source_dir.mkdir(parents=True)
            owner = root / "layers/meta-provider"
            owner.mkdir(parents=True)
            recipe_file = owner / "recipes/python3-provider/python3-provider.bb"
            recipe_file.parent.mkdir(parents=True)
            recipe_file.write_text("", encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=source_dir, check=True)
            (source_dir / "source.txt").write_text("upstream source", encoding="utf-8")
            subprocess.run(["git", "add", "source.txt"], cwd=source_dir, check=True)
            subprocess.run(
                [
                    "git",
                    "-c",
                    "user.name=Test",
                    "-c",
                    "user.email=test@example.com",
                    "commit",
                    "-qm",
                    "upstream source",
                ],
                cwd=source_dir,
                check=True,
            )
            subprocess.run(["git", "tag", "devtool-base-2.0.0"], cwd=source_dir, check=True)
            state = _load_upgrade_state(setup, "2026.3.1")
            state["staged_dependencies"] = {
                "python3-provider": {
                    "owner": str(owner),
                    "requested": "2.0.0",
                    "status": "staging",
                }
            }
            _save_upgrade_state(setup, "2026.3.1", state)

            def runner(command, args, cwd):
                if command == "git":
                    result = subprocess.run(
                        [command, *args], cwd=cwd, capture_output=True, text=True
                    )
                    return subprocess.CompletedProcess(
                        [command, *args], result.returncode, result.stdout + result.stderr
                    )
                shell_command = args[-1]
                if "bitbake-getvar FILE" in shell_command:
                    return subprocess.CompletedProcess(args, 0, f"{recipe_file}\n")
                if "bitbake -s" in shell_command:
                    return subprocess.CompletedProcess(args, 0, "python3-provider :2.0.0\n")
                self.fail(f"Unexpected command: {shell_command}")

            def retry_upgrade(_label, _command, _setup, _runner, _log):
                self.assertFalse(source_dir.exists())
                source_dir.mkdir(parents=True)
                (source_dir / "fresh-retry.txt").write_text("retry", encoding="utf-8")
                return subprocess.CompletedProcess([], 0, "")

            with (
                patch(
                    "ha_upgrade.providers._resolve_provider_srcrev",
                    return_value=(None, None, None),
                ),
                patch(
                    "ha_upgrade.providers._run_logged",
                    side_effect=retry_upgrade,
                ) as run_logged,
            ):
                log = RunLog("2026.3.1")
                staged, blockers = _stage_insufficient_providers(
                    {"python3-provider": "2.0.0"},
                    {"python3-provider": "1.0.0"},
                    setup,
                    "2026.3.1",
                    [owner],
                    runner,
                    log,
                )

            original_source_discarded = not (
                source_dir.parent / "python3-provider.failed-2026.3.1"
            ).exists()
            retry_source_created = (source_dir / "fresh-retry.txt").is_file()

        self.assertEqual(blockers, [], blockers)
        self.assertEqual(staged, [("python3-provider", owner)])
        self.assertEqual(run_logged.call_count, 1)
        self.assertTrue(original_source_discarded)
        self.assertTrue(retry_source_created)
        self.assertTrue(any("Discarded pristine partial" in item for item in log.outcomes))

    def test_does_not_retry_dirty_partial_upgrade_workspace(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            setup = root / "setup"
            source_dir = setup / "build/workspace/sources/python3-provider"
            source_dir.mkdir(parents=True)
            owner = root / "layers/meta-provider"
            owner.mkdir(parents=True)
            subprocess.run(["git", "init", "-q"], cwd=source_dir, check=True)
            (source_dir / "local-change.txt").write_text("keep me", encoding="utf-8")
            state = _load_upgrade_state(setup, "2026.3.1")
            state["staged_dependencies"] = {
                "python3-provider": {
                    "owner": str(owner),
                    "requested": "2.0.0",
                    "status": "staging",
                }
            }
            _save_upgrade_state(setup, "2026.3.1", state)

            def runner(command, args, cwd):
                if command != "git":
                    self.fail(f"Unexpected command: {command} {args}")
                result = subprocess.run([command, *args], cwd=cwd, capture_output=True, text=True)
                return subprocess.CompletedProcess(
                    [command, *args], result.returncode, result.stdout + result.stderr
                )

            with patch(
                "ha_upgrade.providers._run_logged",
                side_effect=AssertionError("dirty workspace must not be retried"),
            ):
                staged, blockers = _stage_insufficient_providers(
                    {"python3-provider": "2.0.0"},
                    {"python3-provider": "1.0.0"},
                    setup,
                    "2026.3.1",
                    [owner],
                    runner,
                    RunLog("2026.3.1"),
                )
                self.assertTrue((source_dir / "local-change.txt").is_file())

        self.assertEqual(staged, [])
        self.assertIn("has local changes", blockers[0])

    def test_accepts_new_sufficient_provider_without_layer_owner(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            setup = Path(temp_dir)
            recipe_dir = setup / "build/workspace/recipes/python3-fitbit-web-api"
            recipe_dir.mkdir(parents=True)
            log = RunLog("2026.3.1")

            staged, blockers = _stage_insufficient_providers(
                {"python3-fitbit-web-api": "2.15.0"},
                {"python3-fitbit-web-api": "2.15.0"},
                setup,
                "2026.3.1",
                [],
                lambda *_args: self.fail("an adequate new provider must not be upgraded"),
                log,
            )

        self.assertEqual(staged, [("python3-fitbit-web-api", None)])
        self.assertEqual(blockers, [])
        self.assertEqual(
            log.recipe("python3-fitbit-web-api").devtool_upgrade,
            "existing provider accepted (new recipe; no layer owner)",
        )
        self.assertEqual(len(log.open_tasks), 1)
        task = log.open_tasks[0]
        self.assertIn("Choose a destination layer for new provider python3-fitbit-web-api", task)
        self.assertIn("after successful validation and review", task)
        self.assertIn("devtool finish python3-fitbit-web-api <destination-layer>", task)
        self.assertIn("devtool finish moves the recipe and associated files into that layer", task)
        self.assertIn("do not move them manually beforehand", task)

    def test_stops_provider_staging_after_first_upgrade_failure(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            setup = root / "setup"
            setup.mkdir()
            owner = root / "layer"
            owner.mkdir()
            recipe_file = owner / "recipes/python3-a/python3-a.bb"
            recipe_file.parent.mkdir(parents=True)
            recipe_file.write_text("", encoding="utf-8")
            failed = subprocess.CompletedProcess([], 1, "devtool failure")
            provider_info = subprocess.CompletedProcess([], 0, f"{recipe_file}\n")
            with (
                patch(
                    "ha_upgrade.providers._run_in_setup",
                    return_value=provider_info,
                ) as run_setup,
                patch(
                    "ha_upgrade.providers._resolve_provider_srcrev",
                    return_value=("0123456789abcdef0123456789abcdef01234567", "main", None),
                ),
                patch(
                    "ha_upgrade.providers._run_logged",
                    return_value=failed,
                ) as run_logged,
            ):
                staged, blockers = _stage_insufficient_providers(
                    {"python3-a": "2.0", "python3-b": "2.0"},
                    {"python3-a": "1.0", "python3-b": "1.0"},
                    setup,
                    "2026.3.1",
                    [owner],
                    lambda *_args: self.fail("provider shell command should be mocked"),
                    RunLog("2026.3.1"),
                )

        self.assertEqual(staged, [])
        self.assertEqual(len(blockers), 1)
        self.assertIn("could not upgrade python3-a", blockers[0])
        self.assertEqual(run_setup.call_count, 1)
        self.assertEqual(run_logged.call_count, 1)
        self.assertIn(
            "--srcrev 0123456789abcdef0123456789abcdef01234567", run_logged.call_args.args[1]
        )
        self.assertIn("--srcbranch main", run_logged.call_args.args[1])

    def test_run_log_lists_attention_tasks_without_duplicate_completed_steps(self):
        log = RunLog("2026.3.1")
        log.outcomes.append("Completed: inspect providers (exit 0)")
        log.open_tasks.append("Add a provider for python3-missing")
        log.manual_actions.append(
            "source setup/build/init-build-env && devtool finish python3-homeassistant layer"
        )
        log.recipe("python3-homeassistant").devtool_upgrade = "passed (to 2026.3.1)"
        log.recipe("python3-homeassistant").compilation = "passed"
        log.recipe("python3-homeassistant").ptest_present = "yes"
        log.recipe("python3-homeassistant").ptest_passed = "yes"
        rendered = log.render()

        self.assertIn("## Open tasks requiring attention", rendered)
        self.assertIn("Add a provider for python3-missing", rendered)
        self.assertIn("## Manual Finish After Review", rendered)
        self.assertIn("The workflow did not execute these commands", rendered)
        self.assertIn("devtool finish python3-homeassistant layer", rendered)
        self.assertNotIn("## Completed steps", rendered)
        self.assertIn("- Completed: inspect providers (exit 0)", rendered)
        self.assertIn("## Recipe Validation Summary", rendered)
        self.assertIn(
            "| python3-homeassistant | passed (to 2026.3.1) | passed | yes | yes |", rendered
        )


class StagedSourceRevisionTests(unittest.TestCase):
    def test_accepts_requested_release_with_declared_recipe_patch_only(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "source"
            source_dir.mkdir()

            def git(*args: str) -> subprocess.CompletedProcess[str]:
                return subprocess.run(
                    ["git", *args],
                    cwd=source_dir,
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    check=False,
                )

            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Test")
            (source_dir / "pyproject.toml").write_text(
                "[build-system]\n"
                'requires = ["setuptools==84.0.0"]\n'
                'build-backend = "setuptools.build_meta"\n\n'
                "[project]\ndependencies = []\n",
                encoding="utf-8",
            )
            component = source_dir / "homeassistant/components/example"
            component.mkdir(parents=True)
            (component / "manifest.json").write_text('{"domain":"example"}\n', encoding="utf-8")
            test_dir = source_dir / "tests/components/example"
            test_dir.mkdir(parents=True)
            (test_dir / "test_example.py").write_text(
                "def test_example(): pass\n", encoding="utf-8"
            )
            (source_dir / "requirements_test.txt").write_text("pytest==9.0\n", encoding="utf-8")
            self.assertEqual(git("add", ".").returncode, 0)
            self.assertEqual(git("commit", "-qm", "release").returncode, 0)
            revision = git("rev-parse", "HEAD").stdout.strip()

            layer_dir = root / "layer"
            patch_dir = layer_dir / "recipes-homeassistant/homeassistant/python3-homeassistant"
            patch_dir.mkdir(parents=True)
            patch_path = patch_dir / "0001-relax-setuptools.patch"
            actual_patch = (
                Path(__file__).resolve().parents[3]
                / "recipes-homeassistant/homeassistant/python3-homeassistant/0001-Relax-setuptools.patch"
            )
            patch_path.write_text(actual_patch.read_text(encoding="utf-8"), encoding="utf-8")
            recipe_path = root / "python3-homeassistant_2026.3.1.bb"
            recipe_path.write_text(
                f'SRCREV = "{revision}"\nSRC_URI = "file://0001-relax-setuptools.patch"\n',
                encoding="utf-8",
            )
            (source_dir / "pyproject.toml").write_text(
                "[build-system]\n"
                'requires = ["setuptools>=84.0.0"]\n'
                'build-backend = "setuptools.build_meta"\n\n'
                "[project]\ndependencies = []\n",
                encoding="utf-8",
            )
            self.assertEqual(git("add", ".").returncode, 0)
            self.assertEqual(git("commit", "-qm", "apply recipe patch").returncode, 0)
            self.assertEqual(git("merge-base", "--is-ancestor", revision, "HEAD").returncode, 0)
            self.assertEqual(git("status", "--porcelain").stdout, "")
            reverse_patch = git("apply", "--reverse", "--check", str(patch_path))
            self.assertEqual(reverse_patch.returncode, 0, reverse_patch.stdout)

            self.assertTrue(
                _staged_source_matches_release(
                    source_dir,
                    revision,
                    recipe_path,
                    layer_dir,
                    lambda command, args, cwd: subprocess.run(
                        [command, *args],
                        cwd=cwd,
                        text=True,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        check=False,
                    ),
                )
            )

            (component / "manifest.json").write_text('{"domain":"changed"}\n', encoding="utf-8")
            self.assertEqual(git("add", ".").returncode, 0)
            self.assertEqual(git("commit", "-qm", "unexpected source change").returncode, 0)
            self.assertFalse(
                _staged_source_matches_release(
                    source_dir,
                    revision,
                    recipe_path,
                    layer_dir,
                    lambda command, args, cwd: subprocess.run(
                        [command, *args],
                        cwd=cwd,
                        text=True,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        check=False,
                    ),
                )
            )

    def test_accepts_declared_patches_that_touch_adjacent_lines(self):
        # Each patch alone does not reverse-apply against HEAD here, because
        # the other one changed its context; together they restore the release.
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "source"
            source_dir.mkdir()

            def git(*args: str) -> subprocess.CompletedProcess[str]:
                return subprocess.run(
                    ["git", *args],
                    cwd=source_dir,
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    check=False,
                )

            def runner(command, args, cwd):
                return subprocess.run(
                    [command, *args],
                    cwd=cwd,
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    check=False,
                )

            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Test")
            test_file = source_dir / "test_example.py"
            test_file.write_text(
                "def test_one():\n    assert old\n\n\ndef test_two():\n    pass\n",
                encoding="utf-8",
            )
            self.assertEqual(git("add", ".").returncode, 0)
            self.assertEqual(git("commit", "-qm", "release").returncode, 0)
            revision = git("rev-parse", "HEAD").stdout.strip()

            layer_dir = root / "layer"
            patch_dir = layer_dir / "recipes-homeassistant/homeassistant/python3-homeassistant"
            patch_dir.mkdir(parents=True)
            test_file.write_text(
                "def test_one():\n    assert new\n\n\ndef test_two():\n    pass\n",
                encoding="utf-8",
            )
            self.assertEqual(git("commit", "-qam", "repair test_one").returncode, 0)
            test_file.write_text(
                "def test_one():\n    assert new\n\n\n@skip\ndef test_two():\n    pass\n",
                encoding="utf-8",
            )
            self.assertEqual(git("commit", "-qam", "skip test_two").returncode, 0)
            formatted = git("format-patch", "-q", "-o", str(patch_dir), f"{revision}..HEAD")
            self.assertEqual(formatted.returncode, 0, formatted.stdout)
            patch_names = sorted(path.name for path in patch_dir.iterdir())
            self.assertNotEqual(
                git("apply", "--reverse", "--check", str(patch_dir / patch_names[0])).returncode,
                0,
            )
            recipe_path = root / "python3-homeassistant_2026.11.0.bb"
            recipe_path.write_text(
                f'SRCREV = "{revision}"\nSRC_URI = "'
                + " ".join(f"file://{name}" for name in patch_names)
                + '"\n',
                encoding="utf-8",
            )

            self.assertTrue(
                _staged_source_matches_release(source_dir, revision, recipe_path, layer_dir, runner)
            )
            self.assertEqual(git("worktree", "list", "--porcelain").stdout.count("worktree "), 1)

            # Declaring only one of the two patches must not match.
            recipe_path.write_text(
                f'SRCREV = "{revision}"\nSRC_URI = "file://{patch_names[1]}"\n',
                encoding="utf-8",
            )
            self.assertFalse(
                _staged_source_matches_release(source_dir, revision, recipe_path, layer_dir, runner)
            )


class IntegrationReconciliationTests(unittest.TestCase):
    def test_reconciles_devtool_metadata_without_touching_layer_checkout(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            setup = root / "setup"
            layer_metadata_dir = (
                root / "layer/recipes-homeassistant/homeassistant/python3-homeassistant"
            )
            layer_metadata_dir.mkdir(parents=True)
            staged_recipe_dir = setup / "build/workspace/recipes/python3-homeassistant"
            staged_recipe_dir.mkdir(parents=True)
            staged_metadata_dir = staged_recipe_dir / "python3-homeassistant"
            staged_metadata_dir.mkdir()

            layer_integrations = layer_metadata_dir / "integrations.inc"
            layer_tests = layer_metadata_dir / "integrations-tests.inc"
            layer_integrations.write_text("original layer integrations\n", encoding="utf-8")
            layer_tests.write_text("original layer tests\n", encoding="utf-8")
            staged_integrations = staged_metadata_dir / "integrations.inc"
            staged_integrations.write_text(
                'INTEGRATIONS = "\\\n    ${PN}-sensor \\\n"\n'
                'RDEPENDS:${PN}-sensor = "\\\n    python3-sensor (>=1.0) \\\n"\n',
                encoding="utf-8",
            )
            staged_tests = staged_metadata_dir / "integrations-tests.inc"
            staged_tests.write_text(
                'COMPONENT_TEST_PACKAGES:append = "\\\n'
                "    ${PN}-sensor \\\n"
                "    ${@bb.utils.contains('PACKAGECONFIG', 'integration-tests', '', '', d)}\"\n",
                encoding="utf-8",
            )
            staged_recipe = staged_recipe_dir / "python3-homeassistant_2026.3.1.bb"
            staged_recipe.write_text(
                "require recipes-homeassistant/homeassistant/python3-homeassistant/integrations.inc\n"
                "require recipes-homeassistant/homeassistant/python3-homeassistant/integrations-tests.inc\n",
                encoding="utf-8",
            )

            integration_path, tests_path = _staged_integration_metadata_paths(setup)
            recipe_before = _redirect_staged_integration_requires(staged_recipe)
            blockers = _replace_integration_dependencies(
                integration_path,
                {"sensor": {"python3-sensor": "2.0"}},
                {"sensor"},
                {"python3-sensor": "2.1"},
            )
            _add_new_regular_tests(tests_path, {"sensor", "new_domain"}, {"sensor"})

            staged_recipe_text = staged_recipe.read_text(encoding="utf-8")
            staged_integrations_text = staged_integrations.read_text(encoding="utf-8")
            staged_tests_text = staged_tests.read_text(encoding="utf-8")
            original_layer_integrations = layer_integrations.read_text(encoding="utf-8")
            original_layer_tests = layer_tests.read_text(encoding="utf-8")

        self.assertEqual(integration_path, staged_integrations)
        self.assertEqual(tests_path, staged_tests)
        self.assertIn("${THISDIR}/python3-homeassistant/integrations.inc", staged_recipe_text)
        self.assertIn("${THISDIR}/python3-homeassistant/integrations-tests.inc", staged_recipe_text)
        self.assertIn("recipes-homeassistant/homeassistant", recipe_before)
        self.assertEqual(blockers, [])
        self.assertIn("python3-sensor (>=2.0)", staged_integrations_text)
        self.assertIn("${PN}-new-domain", staged_tests_text)
        self.assertEqual(original_layer_integrations, "original layer integrations\n")
        self.assertEqual(original_layer_tests, "original layer tests\n")

    def test_reconciles_each_integration_to_only_its_manifest_dependencies(self):
        metadata = """INTEGRATIONS = "\\
    ${PN}-blue-current \\
    ${PN}-blockchain \\
"
RDEPENDS:${PN}-blue-current = "\\
    python3-python-blockchain-api (>=0.0.1) \\
"
RDEPENDS:${PN}-blockchain = "\\
    python3-bluecurrent-api (>=1.3.1) \\
"
"""
        with tempfile.TemporaryDirectory() as temp_dir:
            integrations_path = Path(temp_dir) / "integrations.inc"
            integrations_path.write_text(metadata, encoding="utf-8")
            blockers = _replace_integration_dependencies(
                integrations_path,
                {
                    "blockchain": {"python3-python-blockchain-api": "0.0.2"},
                    "blue_current": {"python3-bluecurrent-api": "1.3.2"},
                },
                {"blockchain", "blue_current"},
                {
                    "python3-python-blockchain-api": "0.0.2",
                    "python3-bluecurrent-api": "1.3.3",
                },
            )
            updated = integrations_path.read_text(encoding="utf-8")

        self.assertEqual(blockers, [])
        self.assertIn(
            'RDEPENDS:${PN}-blue-current = "\\\n    python3-bluecurrent-api (>=1.3.2)', updated
        )
        self.assertNotIn("python3-python-blockchain-api (>=0.0.1)", updated)
        self.assertIn(
            'RDEPENDS:${PN}-blockchain = "\\\n    python3-python-blockchain-api (>=0.0.2)',
            updated,
        )
        self.assertNotIn("python3-bluecurrent-api (>=1.3.1)", updated)
        self.assertIn("python3-python-blockchain-api (>=0.0.2)", updated)
        self.assertNotIn("python3-bluecurrent-api (>=1.3.1)", updated)

    def test_preserves_sorted_local_integration_dependencies(self):
        metadata = """INTEGRATIONS = "\\
    ${PN}-zha \\
"
RDEPENDS:${PN}-zha = "\\
    python3-zha (>=2.4.2) \\
"
"""
        with tempfile.TemporaryDirectory() as temp_dir:
            integrations_path = Path(temp_dir) / "integrations.inc"
            integrations_path.write_text(metadata, encoding="utf-8")
            blockers = _replace_integration_dependencies(
                integrations_path,
                {"zha": {"python3-zha": "2.4.2"}},
                {"zha"},
                {"python3-zha": "2.4.2"},
            )
            updated = integrations_path.read_text(encoding="utf-8")

        self.assertEqual(blockers, [])
        self.assertIn(
            'RDEPENDS:${PN}-zha = "\\\n    ${PN}-infrared \\\n    python3-zha (>=2.4.2) \\\n',
            updated,
        )

    def test_removes_manifest_obsolete_packages_from_existing_integration(self):
        metadata = """INTEGRATIONS = "\\
    ${PN}-matter \\
"
ALLOW_EMPTY:${PN}-matter = "1"
RDEPENDS:${PN}-matter = "\\
    python3-obsolete-matter-client (>=1.0) \\
    python3-python-matter-server (>=8.1.0) \\
"
"""
        with tempfile.TemporaryDirectory() as temp_dir:
            integrations_path = Path(temp_dir) / "integrations.inc"
            integrations_path.write_text(metadata, encoding="utf-8")
            blockers = _replace_integration_dependencies(
                integrations_path,
                {"matter": {"python3-python-matter-server": "8.2.0"}},
                {"matter"},
                {"python3-python-matter-server": "8.2.0"},
            )
            updated = integrations_path.read_text(encoding="utf-8")

        self.assertEqual(blockers, [])
        self.assertIn("python3-python-matter-server (>=8.2.0)", updated)
        self.assertNotIn("python3-obsolete-matter-client", updated)

    def test_removes_integrations_missing_upstream_and_their_tests(self):
        integrations = """INTEGRATIONS = "\\
    ${PN}-matter \\
    ${PN}-sensor \\
"
ALLOW_EMPTY:${PN}-matter = "1"
RDEPENDS:${PN}-matter = "\\
    python3-python-matter-server (>=8.1.0) \\
"
ALLOW_EMPTY:${PN}-sensor = "1"
"""
        tests = """COMPONENT_TEST_PACKAGES_FLAKY:append = "\\
    ${PN}-matter \\
    ${PN}-sensor \\
"
COMPONENT_TEST_PACKAGES:append = "\\
    ${PN}-matter \\
    ${PN}-sensor \\
"
"""
        image_integrations = """IMAGE_INSTALL:append = "\\
    python3-homeassistant-matter \\
    python3-homeassistant-sensor \\
"
"""
        with tempfile.TemporaryDirectory() as temp_dir:
            integrations_path = Path(temp_dir) / "integrations.inc"
            tests_path = Path(temp_dir) / "integrations-tests.inc"
            image_integrations_path = Path(temp_dir) / "homeassistant-integrations.inc"
            integrations_path.write_text(integrations, encoding="utf-8")
            tests_path.write_text(tests, encoding="utf-8")
            image_integrations_path.write_text(image_integrations, encoding="utf-8")

            removed = _remove_removed_integrations(
                integrations_path, tests_path, image_integrations_path, {"sensor"}
            )
            updated_integrations = integrations_path.read_text(encoding="utf-8")
            updated_tests = tests_path.read_text(encoding="utf-8")
            updated_image_integrations = image_integrations_path.read_text(encoding="utf-8")

        self.assertEqual(removed, ["matter"])
        self.assertNotIn("${PN}-matter", updated_integrations)
        self.assertNotIn("ALLOW_EMPTY:${PN}-matter", updated_integrations)
        self.assertNotIn("RDEPENDS:${PN}-matter", updated_integrations)
        self.assertIn("${PN}-sensor", updated_integrations)
        self.assertNotIn("${PN}-matter", updated_tests)
        self.assertEqual(updated_tests.count("${PN}-sensor"), 2)
        self.assertNotIn("python3-homeassistant-matter", updated_image_integrations)
        self.assertIn("python3-homeassistant-sensor", updated_image_integrations)

    def test_removes_stale_image_entry_after_core_metadata_is_already_reconciled(self):
        integrations = """INTEGRATIONS = "\\
    ${PN}-sensor \\
"
ALLOW_EMPTY:${PN}-sensor = "1"
"""
        tests = """COMPONENT_TEST_PACKAGES:append = "\\
    ${PN}-sensor \\
"
"""
        image_integrations = """IMAGE_INSTALL:append = "\\
    python3-homeassistant-matter \\
    python3-homeassistant-sensor \\
"
"""
        with tempfile.TemporaryDirectory() as temp_dir:
            integrations_path = Path(temp_dir) / "integrations.inc"
            tests_path = Path(temp_dir) / "integrations-tests.inc"
            image_integrations_path = Path(temp_dir) / "homeassistant-integrations.inc"
            integrations_path.write_text(integrations, encoding="utf-8")
            tests_path.write_text(tests, encoding="utf-8")
            image_integrations_path.write_text(image_integrations, encoding="utf-8")

            removed = _remove_removed_integrations(
                integrations_path, tests_path, image_integrations_path, {"sensor"}
            )
            updated_image_integrations = image_integrations_path.read_text(encoding="utf-8")

        self.assertEqual(removed, ["matter"])
        self.assertNotIn("python3-homeassistant-matter", updated_image_integrations)
        self.assertIn("python3-homeassistant-sensor", updated_image_integrations)

    def test_shared_dependency_is_added_without_owner_blocker(self):
        metadata = """INTEGRATIONS = "\\
    ${PN}-acer-projector \\
    ${PN}-crownstone \\
    ${PN}-zwave-js \\
"
RDEPENDS:${PN}-acer-projector = "\\
"
RDEPENDS:${PN}-crownstone = "\\
    python3-pyserial (>=3.4) \\
"
RDEPENDS:${PN}-zwave-js = "\\
    python3-pyserial (>=3.5) \\
"
"""
        with tempfile.TemporaryDirectory() as temp_dir:
            integrations_path = Path(temp_dir) / "integrations.inc"
            integrations_path.write_text(metadata, encoding="utf-8")
            blockers = _replace_integration_dependencies(
                integrations_path,
                {"acer_projector": {"python3-pyserial": "3.5"}},
                {"acer_projector", "crownstone", "zwave_js"},
                {"python3-pyserial": "3.5"},
            )
            updated = integrations_path.read_text(encoding="utf-8")

        self.assertEqual(blockers, [])
        self.assertIn(
            'RDEPENDS:${PN}-acer-projector = "\\\n    python3-pyserial (>=3.5)',
            updated,
        )
        self.assertIn('RDEPENDS:${PN}-crownstone = "\\\n    python3-pyserial (>=3.4)', updated)
        self.assertIn('RDEPENDS:${PN}-zwave-js = "\\\n    python3-pyserial (>=3.5)', updated)

    def test_preserves_a_stronger_existing_floor(self):
        metadata = """INTEGRATIONS = "\\
    ${PN}-sensor \\
"
RDEPENDS:${PN}-sensor = "\\
    python3-sensor (>=3.0) \\
"
"""
        with tempfile.TemporaryDirectory() as temp_dir:
            integrations_path = Path(temp_dir) / "integrations.inc"
            integrations_path.write_text(metadata, encoding="utf-8")
            blockers = _replace_integration_dependencies(
                integrations_path,
                {"sensor": {"python3-sensor": "2.0"}},
                {"sensor"},
                {"python3-sensor": "3.1"},
            )
            updated = integrations_path.read_text(encoding="utf-8")

        self.assertEqual(blockers, [])
        self.assertIn("python3-sensor (>=3.0)", updated)

    def test_adds_new_tests_only_to_regular_list(self):
        tests = """COMPONENT_TEST_PACKAGES_FLAKY:append = "\\
    ${PN}-flaky \\
    ${@bb.utils.contains('PACKAGECONFIG', 'integration-tests', '', '', d)}"
COMPONENT_TEST_PACKAGES:append = "\\
    ${PN}-existing \\
    ${@bb.utils.contains('PACKAGECONFIG', 'integration-tests', '', '', d)}"
"""
        with tempfile.TemporaryDirectory() as temp_dir:
            tests_path = Path(temp_dir) / "integrations-tests.inc"
            tests_path.write_text(tests, encoding="utf-8")
            _add_new_regular_tests(
                tests_path, {"flaky", "existing", "new_domain"}, {"flaky", "existing"}
            )
            updated = tests_path.read_text(encoding="utf-8")

        self.assertIn("${PN}-flaky", updated)
        self.assertIn("${PN}-new-domain", updated)
        self.assertEqual(updated.count("${PN}-new-domain"), 1)
        self.assertEqual(updated.count("${PN}-flaky"), 1)

    def test_adds_tests_inside_the_packageconfig_conditional_in_order(self):
        # The current integrations-tests.inc keeps the list inside the
        # PACKAGECONFIG conditional instead of before an empty one.
        with tempfile.TemporaryDirectory() as temp_dir:
            tests_path = Path(temp_dir) / "integrations-tests.inc"
            tests_path.write_text(
                'COMPONENT_TEST_PACKAGES_FLAKY:append = "\\\n'
                "    ${@bb.utils.contains('PACKAGECONFIG', 'integration-tests', '\\\n"
                "    ${PN}-flaky \\\n"
                "', '', d)}\"\n\n"
                'COMPONENT_TEST_PACKAGES:append = "\\\n'
                "    ${@bb.utils.contains('PACKAGECONFIG', 'integration-tests', '\\\n"
                "    ${PN}-alpha \\\n"
                "    ${PN}-zulu \\\n"
                "', '', d)}\"\n",
                encoding="utf-8",
            )

            _add_new_regular_tests(tests_path, {"alpha", "new_domain"}, {"alpha", "zulu"})
            text = tests_path.read_text(encoding="utf-8")

        self.assertEqual(
            text,
            'COMPONENT_TEST_PACKAGES_FLAKY:append = "\\\n'
            "    ${@bb.utils.contains('PACKAGECONFIG', 'integration-tests', '\\\n"
            "    ${PN}-flaky \\\n"
            "', '', d)}\"\n\n"
            'COMPONENT_TEST_PACKAGES:append = "\\\n'
            "    ${@bb.utils.contains('PACKAGECONFIG', 'integration-tests', '\\\n"
            "    ${PN}-alpha \\\n"
            "    ${PN}-new-domain \\\n"
            "    ${PN}-zulu \\\n"
            "', '', d)}\"\n",
        )


class CoreRecipeReconciliationTests(unittest.TestCase):
    def test_missing_provider_blocker_identifies_upstream_requirement(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "source"
            source_dir.mkdir()
            (source_dir / "pyproject.toml").write_text(
                '[project]\nrequires-python = ">=3.14"\ndependencies = []\n',
                encoding="utf-8",
            )
            (source_dir / "requirements_test.txt").write_text(
                "pylint-per-file-ignores==1.0\n",
                encoding="utf-8",
            )
            (source_dir / "requirements_test_pre_commit.txt").write_text(
                "ruff==1.0\n", encoding="utf-8"
            )
            recipe_path = root / "python3-homeassistant_2026.3.1.bb"
            recipe_path.write_text(
                'RDEPENDS:${PN} += "\\\n"\nRDEPENDS:${PN}-ptest = "\\\n    bash \\\n"\n',
                encoding="utf-8",
            )
            original = recipe_path.read_text(encoding="utf-8")

            blockers = _reconcile_core_recipe(recipe_path, source_dir, {"python3-ruff": "1.0"})
            self.assertEqual(recipe_path.read_text(encoding="utf-8"), original)

        self.assertEqual(len(blockers), 1)
        self.assertIn("requirements_test.txt", blockers[0])
        self.assertIn("pylint-per-file-ignores", blockers[0])
        self.assertIn("python3-pylint-per-file-ignores", blockers[0])
        self.assertIn("no exact active recipe provider", blockers[0])

    def test_applies_runtime_and_filtered_ptest_requirements(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "source"
            source_dir.mkdir()
            (source_dir / "pyproject.toml").write_text(
                '[project]\nrequires-python = ">=3.14.2"\ndependencies = ["core-dep==2.0"]\n',
                encoding="utf-8",
            )
            (source_dir / "requirements_test_pre_commit.txt").write_text(
                "ruff==2.0\ncodespell==1.0\nyamllint==1.0\n", encoding="utf-8"
            )
            (source_dir / "requirements_test.txt").write_text(
                "-c package_constraints.txt\n"
                "-r requirements_test_pre_commit.txt\n"
                "pytest==9.0\n"
                "pytest-cov==7.0\n"
                "pylint==4.0\n"
                "mypy==1.0\n"
                "types-example==1.0\n",
                encoding="utf-8",
            )
            recipe_path = root / "python3-homeassistant_2026.3.1.bb"
            recipe_path.write_text(
                'RDEPENDS:${PN} += "\\\n'
                "    python3-old-dependency (>=1.0) \\\n"
                "    python3-statistics \\\n"
                '"\n'
                'RDEPENDS:${PN}-ptest += "\\\n'
                "    python3-old-test (>=1.0) \\\n"
                "    python3-mypy (>=0.9) \\\n"
                "    python3-ruff (>=1.0) \\\n"
                "    python3-go2rtc-client (>=0.4.0) \\\n"
                "    bash \\\n"
                "    tzdata \\\n"
                "    ${@bb.utils.contains('PACKAGECONFIG', 'integration-tests', 'python3-pytest-rerunfailures', '', d)} \\\n"
                '"\n',
                encoding="utf-8",
            )

            blockers = _reconcile_core_recipe(
                recipe_path,
                source_dir,
                {
                    "python3-core-dep": "2.1",
                    "python3-pytest-cov": "7.1",
                    "python3-pylint": "4.1",
                    "python3-mypy": "1.1",
                    "python3-ruff": "2.1",
                },
            )
            updated = recipe_path.read_text(encoding="utf-8")

        self.assertEqual(blockers, [])
        self.assertIn("python3-core-dep (>=2.0)", updated)
        self.assertIn("python3-core (>=3.14.2)", updated)
        self.assertIn("python3-statistics", updated)
        self.assertIn("python3-go2rtc-client", updated)
        self.assertIn("python3-pylint (>=4.0)", updated)
        self.assertIn("python3-pytest-cov (>=7.0)", updated)
        self.assertIn("python3-mypy (>=1.0)", updated)
        self.assertIn("python3-ruff (>=2.0)", updated)
        self.assertNotIn("python3-types-example", updated)
        self.assertNotIn("python3-codespell", updated)
        self.assertNotIn("python3-yamllint", updated)
        self.assertNotIn("python3-mypy (>=0.9)", updated)
        self.assertNotIn("python3-ruff (>=1.0)", updated)
        self.assertIn("python3-pytest-rerunfailures", updated)
        self.assertIn('RDEPENDS:${PN}-ptest += "\\\n', updated)
        self.assertNotIn("python3-old-test", updated)
        ptest = updated.split("RDEPENDS:${PN}-ptest", 1)[1]
        self.assertLess(ptest.index("    bash"), ptest.index("python3-go2rtc-client"))
        self.assertLess(
            ptest.index("python3-pytest-cov"),
            ptest.index("python3-pytest-rerunfailures"),
        )
        self.assertLess(ptest.index("python3-pytest-rerunfailures"), ptest.index("    tzdata"))

    def test_required_precommit_tool_reports_missing_pin_or_provider(self):
        for requirements, providers, expected in (
            (None, {"python3-ruff": "2.0"}, "missing upstream version pin"),
            ("codespell==1.0\n", {"python3-ruff": "2.0"}, "missing upstream version pin"),
            ("ruff\n", {"python3-ruff": "2.0"}, "missing upstream version pin"),
            ("ruff==2.0\n", {}, "no exact active recipe provider"),
        ):
            with self.subTest(requirements=requirements), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                (root / "pyproject.toml").write_text(
                    '[project]\nrequires-python = ">=3.14"\ndependencies = []\n',
                    encoding="utf-8",
                )
                (root / "requirements_test.txt").write_text("", encoding="utf-8")
                if requirements is not None:
                    (root / "requirements_test_pre_commit.txt").write_text(
                        requirements, encoding="utf-8"
                    )
                recipe = root / "python3-homeassistant.bb"
                recipe.write_text(
                    'RDEPENDS:${PN} += "\\\n"\nRDEPENDS:${PN}-ptest += "\\\n    bash \\\n"\n',
                    encoding="utf-8",
                )

                blockers = _reconcile_core_recipe(recipe, root, providers)

                self.assertEqual(len(blockers), 1)
                self.assertIn("python3-ruff", blockers[0])
                self.assertIn("requirements_test_pre_commit.txt", blockers[0])
                self.assertIn(expected, blockers[0])


class UpgradeWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.layer = self.root / "layer with spaces"
        self.setup = self.root / "setup with spaces"
        self.integration_ptest_helper = self.root / "homeassistant-integration-ptest.sh"
        self.integration_ptest_helper.touch()
        metadata = (
            self.setup / "build/workspace/recipes/python3-homeassistant/python3-homeassistant"
        )
        metadata.mkdir(parents=True)
        self.recipe = metadata.parent / "python3-homeassistant_2026.3.1.bb"
        self.recipe.write_text(
            "require original/integrations.inc\nrequire original/integrations-tests.inc\n",
            encoding="utf-8",
        )
        (metadata / "integrations.inc").write_text(
            'INTEGRATIONS = "\\\n    ${PN}-sensor \\\n"\n',
            encoding="utf-8",
        )
        (metadata / "integrations-tests.inc").write_text("", encoding="utf-8")
        images = self.layer / "recipes-homeassistant/images"
        images.mkdir(parents=True)
        (images / "homeassistant-integrations.inc").write_text(
            'IMAGE_INSTALL:append = "\\\n    python3-homeassistant-sensor \\\n"\n',
            encoding="utf-8",
        )
        self.events = []
        self.failed_command = None
        self.dependency_blockers = []
        self.core_returncode = 0
        self.devtool_status_outputs = ["", ""]
        self.devtool_status_calls = 0
        self.dependency_ptest_dependencies = []
        self.dependency_ptest_tracked_recipes = []
        self.enterContext(redirect_stdout(StringIO()))
        self.enterContext(patch("sys.stderr", new=StringIO()))

        mocks = {
            "_verify_local_source_mapping": None,
            "resolve_release_commit": "revision",
            "_verify_wrapper": ([self.layer], []),
            "_existing_stage_matches": True,
            "_staged_source_matches_release": True,
            "_git_output": "patched-head",
            "_reconcile_core_recipe": [],
            "_reconcile_manifest_integration_dependencies": [],
            "build_report": "# Integration inventory\n",
        }
        for name, result in mocks.items():
            self.enterContext(patch(f"ha_upgrade.workflow.{name}", return_value=result))
        self.enterContext(
            patch("ha_upgrade.workflow.try_refresh_current_release", return_value=False)
        )
        self.upstream = self.enterContext(
            patch(
                "ha_upgrade.workflow.read_upstream_integrations",
                return_value=({"sensor": {}}, set(), []),
            )
        )
        self.enterContext(patch("ha_upgrade.workflow._run_in_setup", side_effect=self.run_setup))
        self.enterContext(patch("ha_upgrade.commands._run_in_setup", side_effect=self.run_setup))
        self.enterContext(patch("ha_upgrade.providers._run_in_setup", side_effect=self.run_setup))
        self.enterContext(
            patch(
                "ha_upgrade.workflow._stage_insufficient_providers",
                side_effect=self.stage_providers,
            )
        )
        self.enterContext(
            patch(
                "ha_upgrade.workflow._run_dependency_ptests",
                side_effect=self.dependency_ptests,
            )
        )
        self.enterContext(
            patch(
                "ha_upgrade.workflow._run_image_runtime_tests",
                side_effect=self.image_runtime_tests,
            )
        )

    def stage_providers(self, *args):
        args[-1].recipe("python3-provider").devtool_upgrade = "resumed staged upgrade"
        return [("python3-provider", self.layer)], []

    def run_setup(self, setup_dir, command, runner, quiet_success=False):
        self.assertEqual(setup_dir, self.setup)
        self.events.append(command)
        if command == "devtool status":
            output = self.devtool_status_outputs[
                min(self.devtool_status_calls, len(self.devtool_status_outputs) - 1)
            ]
            self.devtool_status_calls += 1
            return subprocess.CompletedProcess([], 0, output)
        if command.startswith("bitbake-getvar -r python3-provider"):
            output = "python3-provider python3-provider-dev" if command.endswith("PACKAGES") else ""
            return subprocess.CompletedProcess([], 0, output)
        return subprocess.CompletedProcess(
            [], int(command == self.failed_command), "python3-provider :1.0\n"
        )

    def dependency_ptests(self, *args, **kwargs):
        if kwargs.get("required"):
            self.events.append("Core ptest")
            self.assertEqual(args[0], [("python3-homeassistant", self.layer)])
            self.assertTrue(args[5]["python3-homeassistant"])
            self.assertEqual(args[6], ["python3-homeassistant"])
            if self.core_returncode:
                return [f"Core ptest image failed (exit {self.core_returncode})"]
            return []
        self.events.append("dependency ptests")
        self.dependency_ptest_dependencies = args[0]
        self.dependency_ptest_tracked_recipes = args[6]
        return self.dependency_blockers

    def image_runtime_tests(self, target, setup_dir, runner, log):
        self.assertEqual(target, "selected-image")
        self.assertEqual(setup_dir, self.setup)
        command = f"bitbake {target}"
        self.events.append(command)
        if self.failed_command == command:
            return ["Image runtime validation failed"]
        return []

    def run_workflow(self, image_test_helper=None, integration_ptest_helper=None):
        return run_upgrade(
            release="2026.3.1",
            layer_dir=self.layer,
            setup_dir=self.setup,
            wrapper="selected-wrapper",
            target="selected-image",
            image_test_helper=image_test_helper,
            integration_ptest_helper=(integration_ptest_helper or self.integration_ptest_helper),
        )

    def test_success_preserves_gate_order_and_only_suggests_finish(self):
        self.assertEqual(self.run_workflow(), 0)
        self.assertEqual(
            self.events,
            [
                "devtool status",
                "bitbake -s",
                "devtool status",
                "bitbake python3-provider",
                "dependency ptests",
                "bitbake python3-homeassistant",
                "Core ptest",
                shlex.join(
                    [
                        "bash",
                        str(self.integration_ptest_helper),
                        "--setup-dir",
                        str(self.setup),
                        "--wrapper",
                        "selected-wrapper",
                        "--target",
                        "selected-image",
                    ]
                ),
                "bitbake selected-image",
            ],
        )
        self.upstream.assert_called_once()
        report = (self.layer / "integration-summary-2026.3.1.md").read_text()
        self.assertIn("devtool finish python3-provider", report)
        self.assertIn("devtool finish python3-homeassistant", report)
        self.assertIn("## Integrations not yet supported\n\n- None", report)
        self.assertIn(
            "Home Assistant component integration ptests passed for selected-image.", report
        )
        self.assertTrue(self.recipe.is_file())
        log = (self.layer / "upgrade-logs/2026.3.1.md").read_text()
        self.assertIn("upgrade is ready for manual review", log)
        self.assertIn("Home Assistant component integration ptests passed for selected-image.", log)
        self.assertEqual(self.events.count("Core ptest"), 1)

    def test_missing_component_ptest_helper_blocks_the_upgrade(self):
        self.assertEqual(
            run_upgrade(
                release="2026.3.1",
                layer_dir=self.layer,
                setup_dir=self.setup,
                wrapper="selected-wrapper",
                target="selected-image",
            ),
            1,
        )

        log = (self.layer / "upgrade-logs/2026.3.1.md").read_text()
        self.assertIn("Home Assistant component integration ptest helper is required", log)
        self.assertEqual(self.events, [])

    def test_stages_resolvable_integrations_and_reports_unresolved_without_installing_them(self):
        source = self.setup / "build/workspace/sources/python3-homeassistant"
        for domain, requirements in (
            ("new_integration", []),
            ("with_library", ["provider==1.0"]),
            ("unavailable", ["missing-lib==1.0"]),
            ("conditional", ['some-lib==1.0; python_version < "3.14"']),
            ("dependent", ["some-lib[extra]==2.0"]),
        ):
            directory = source / "homeassistant/components" / domain
            directory.mkdir(parents=True)
            manifest = {"domain": domain, "requirements": requirements}
            if domain == "dependent":
                manifest["dependencies"] = ["sensor"]
                manifest["after_dependencies"] = ["other"]
            (directory / "manifest.json").write_text(
                json.dumps(manifest),
                encoding="utf-8",
            )
        self.upstream.return_value = (
            {
                "sensor": {},
                "new_integration": {},
                "with_library": {"python3-provider": "1.0"},
                "unavailable": {"python3-missing-lib": "1.0"},
                "conditional": {},
                "dependent": {"python3-some-lib": "2.0"},
            },
            set(),
            ["conditional: unsupported conditional requirement"],
        )

        self.assertEqual(self.run_workflow(), 0)

        metadata = self.recipe.parent / "python3-homeassistant/integrations.inc"
        self.assertIn("${PN}-new-integration", metadata.read_text())
        self.assertIn("${PN}-with-library", metadata.read_text())
        self.assertIn("python3-provider (>=1.0)", metadata.read_text())
        self.assertNotIn("${PN}-unavailable", metadata.read_text())
        image = self.layer / "recipes-homeassistant/images/homeassistant-integrations.inc"
        self.assertNotIn("python3-homeassistant-new-integration", image.read_text())
        log = (self.layer / "upgrade-logs/2026.3.1.md").read_text()
        self.assertIn("Staged new integration dependency packages", log)
        self.assertIn("Integration unavailable was not packaged", log)
        self.assertIn("no exact active provider for python3-missing-lib", log)
        self.assertIn(
            "Integration conditional was not packaged: unsupported conditional requirement", log
        )
        report = (self.layer / "integration-summary-2026.3.1.md").read_text()
        section = report.split("## Integrations not yet supported", 1)[1].split(
            "## Upgrade workflow results", 1
        )[0]
        self.assertIn("`unavailable`", section)
        self.assertIn("Python requirements: `missing-lib==1.0`", section)
        self.assertIn('`some-lib==1.0; python_version < "3.14"`', section)
        self.assertIn("Python requirements: `some-lib[extra]==2.0`", section)
        self.assertIn("Required integrations: `sensor`", section)
        self.assertIn("Optional ordering dependencies: `other`", section)
        self.assertIn("requirement extras need review", section)
        self.assertNotIn("`new_integration`", section)
        self.assertNotIn("`with_library`", section)
        self.assertIn("## Integrations not yet supported", log)
        self.assertIn("Python requirements: `missing-lib==1.0`", log)

    def test_failed_upgrade_log_retains_unsupported_integration_details(self):
        source = self.setup / "build/workspace/sources/python3-homeassistant"
        directory = source / "homeassistant/components/unavailable"
        directory.mkdir(parents=True)
        (directory / "manifest.json").write_text(
            json.dumps({"domain": "unavailable", "requirements": ["missing-lib==1.0"]}),
            encoding="utf-8",
        )
        self.upstream.return_value = (
            {"sensor": {}, "unavailable": {"python3-missing-lib": "1.0"}},
            set(),
            [],
        )
        self.failed_command = "bitbake python3-provider"

        self.assertEqual(self.run_workflow(), 1)

        log = (self.layer / "upgrade-logs/2026.3.1.md").read_text()
        self.assertIn("## Integrations not yet supported", log)
        self.assertIn("Python requirements: `missing-lib==1.0`", log)
        self.assertIn("no exact active provider for python3-missing-lib", log)

    def test_existing_integration_with_unresolved_source_metadata_blocks(self):
        self.upstream.return_value = (
            {"sensor": {}},
            set(),
            ["sensor: unsupported conditional requirement"],
        )

        self.assertEqual(self.run_workflow(), 1)
        log = (self.layer / "upgrade-logs/2026.3.1.md").read_text()
        self.assertIn("sensor: unsupported conditional requirement", log)

    def test_external_image_helper_runs_selected_image_in_base_mode(self):
        helper = self.root / "external project/tests/run-testimage.sh"
        helper.parent.mkdir(parents=True)
        helper.touch()

        self.assertEqual(self.run_workflow(helper), 0)

        self.assertIn(
            shlex.join(
                [
                    "bash",
                    str(helper),
                    "--wrapper",
                    "selected-wrapper",
                    "--setup-dir",
                    str(self.setup),
                    "--target",
                    "selected-image",
                    "--mode",
                    "base",
                ]
            ),
            self.events,
        )
        self.assertNotIn("bitbake selected-image", self.events)
        self.assertIn("Core ptest", self.events)

    def test_new_workspace_recipes_are_planned_built_and_tested_as_dependencies(self):
        self.devtool_status_outputs = [
            "",
            "python3-workspace-added: /workspace/sources/python3-workspace-added "
            "(/workspace/recipes/python3-workspace-added/python3-workspace-added.bb)\n",
        ]

        self.assertEqual(self.run_workflow(), 0)

        self.assertIn("bitbake python3-workspace-added", self.events)
        self.assertEqual(
            self.dependency_ptest_dependencies,
            [
                ("python3-provider", self.layer),
                ("python3-workspace-added", None),
            ],
        )
        self.assertEqual(
            self.dependency_ptest_tracked_recipes,
            ["python3-provider", "python3-workspace-added"],
        )
        log = (self.layer / "upgrade-logs/2026.3.1.md").read_text()
        self.assertIn(
            "Compile workspace dependency recipes and run their available fast/slow ptests: "
            "python3-provider, python3-workspace-added.",
            log,
        )
        self.assertIn("Review the owner and destination layer for workspace recipe", log)

    def test_preexisting_workspace_recipes_are_included_in_dependency_validation(self):
        workspace = (
            "python3-homeassistant: /workspace/sources/python3-homeassistant\n"
            "python3-provider: /workspace/sources/python3-provider\n"
            "python3-aiointercept: /external source/python3-aiointercept\n"
            "python3-ddt: /workspace/sources/python3-ddt\n"
        )
        self.devtool_status_outputs = [workspace, workspace]

        self.assertEqual(self.run_workflow(), 0)

        self.assertEqual(
            self.dependency_ptest_dependencies,
            [
                ("python3-aiointercept", None),
                ("python3-ddt", None),
                ("python3-provider", self.layer),
            ],
        )
        for recipe in ("python3-aiointercept", "python3-ddt", "python3-provider"):
            self.assertEqual(self.events.count(f"bitbake {recipe}"), 1)
            self.assertLess(
                self.events.index(f"bitbake {recipe}"),
                self.events.index("dependency ptests"),
            )
            self.assertIn(recipe, self.dependency_ptest_tracked_recipes)
        self.assertEqual(self.events.count("bitbake python3-homeassistant"), 1)
        log = (self.layer / "upgrade-logs/2026.3.1.md").read_text()
        self.assertIn(
            "Compile workspace dependency recipes and run their available fast/slow ptests: "
            "python3-aiointercept, python3-ddt, python3-provider.",
            log,
        )
        self.assertIn("| python3-aiointercept |", log)
        self.assertIn("| python3-ddt |", log)

    def test_saved_initial_inventory_does_not_exclude_workspace_recipes_on_resume(self):
        workspace = "python3-ddt: /workspace/sources/python3-ddt\n"
        self.devtool_status_outputs = [workspace, workspace]
        state = _load_upgrade_state(self.setup, "2026.3.1")
        state["initial_workspace_recipes"] = ["python3-ddt"]
        state["staged_dependencies"] = {
            "python3-ddt": {"owner": str(self.layer), "status": "staged"},
        }
        _save_upgrade_state(self.setup, "2026.3.1", state)

        self.assertEqual(self.run_workflow(), 0)

        self.assertIn(("python3-ddt", self.layer), self.dependency_ptest_dependencies)
        self.assertEqual(self.events.count("bitbake python3-ddt"), 1)
        report = (self.layer / "integration-summary-2026.3.1.md").read_text()
        self.assertIn("devtool finish python3-ddt", report)

    def test_build_failure_stops_before_later_builds_and_ptests(self):
        for failed in (
            "bitbake python3-provider",
            "bitbake python3-homeassistant",
            "bitbake selected-image",
        ):
            with self.subTest(command=failed):
                self.events.clear()
                self.failed_command = failed
                self.assertEqual(self.run_workflow(), 1)
                self.assertEqual(self.events[-1], failed)
                self.assertFalse((self.layer / "integration-summary-2026.3.1.md").exists())
                self.assertTrue(self.recipe.is_file())

    def test_dependency_failure_prevents_core_and_image_builds_and_ptest(self):
        self.dependency_blockers = ["Dependency ptest failed for python3-provider"]
        self.assertEqual(self.run_workflow(), 1)
        self.assertEqual(
            self.events,
            [
                "devtool status",
                "bitbake -s",
                "devtool status",
                "bitbake python3-provider",
                "dependency ptests",
            ],
        )
        self.assertFalse((self.layer / "integration-summary-2026.3.1.md").exists())
        self.assertTrue(self.recipe.is_file())

    def test_reconciliation_failure_does_not_change_layer_image_metadata(self):
        image = self.layer / "recipes-homeassistant/images/homeassistant-integrations.inc"
        original = 'IMAGE_INSTALL:append = "\\\n    python3-homeassistant-removed \\\n"\n'
        image.write_text(original)
        with patch(
            "ha_upgrade.workflow._stage_insufficient_providers",
            return_value=([], ["provider blocked"]),
        ):
            self.assertEqual(self.run_workflow(), 1)
        self.assertEqual(image.read_text(), original)

    def test_successful_reconciliation_removes_stale_image_integration(self):
        image = self.layer / "recipes-homeassistant/images/homeassistant-integrations.inc"
        image.write_text(
            'IMAGE_INSTALL:append = "\\\n'
            "    python3-homeassistant-removed \\\n"
            "    python3-homeassistant-sensor \\\n"
            '"\n'
        )
        self.assertEqual(self.run_workflow(), 0)
        self.assertNotIn("python3-homeassistant-removed", image.read_text())
        self.assertIn("python3-homeassistant-sensor", image.read_text())

    def test_core_failure_is_logged_without_publishing_success(self):
        self.core_returncode = 7
        self.assertEqual(self.run_workflow(), 1)
        self.assertEqual(self.events[-1], "Core ptest")
        self.assertNotIn("bitbake selected-image", self.events)
        self.assertFalse((self.layer / "integration-summary-2026.3.1.md").exists())
        log = (self.layer / "upgrade-logs/2026.3.1.md").read_text()
        self.assertIn("Core ptest image failed", log)
        self.assertIn("exit 7", log)

    def test_component_ptest_failure_stops_before_image_validation(self):
        helper_command = shlex.join(
            [
                "bash",
                str(self.integration_ptest_helper),
                "--setup-dir",
                str(self.setup),
                "--wrapper",
                "selected-wrapper",
                "--target",
                "selected-image",
            ]
        )
        self.failed_command = helper_command

        self.assertEqual(self.run_workflow(), 1)

        self.assertEqual(self.events[-1], self.failed_command)
        self.assertNotIn("bitbake selected-image", self.events)
        log = (self.layer / "upgrade-logs/2026.3.1.md").read_text()
        self.assertIn("Home Assistant component integration ptests failed", log)
        self.assertIn("Component integration ptests failed for selected-image", log)

    def test_interruption_preserves_workspace_and_writes_log(self):
        with patch(
            "ha_upgrade.workflow._run_dependency_ptests",
            side_effect=KeyboardInterrupt,
        ):
            self.assertEqual(self.run_workflow(), 130)
        self.assertNotIn("Core ptest", self.events)
        self.assertNotIn("bitbake python3-homeassistant", self.events)
        self.assertNotIn("bitbake selected-image", self.events)
        self.assertTrue(self.recipe.is_file())
        self.assertFalse((self.layer / "integration-summary-2026.3.1.md").exists())
        log = (self.layer / "upgrade-logs/2026.3.1.md").read_text()
        self.assertIn("Interrupted by user", log)

    def test_successful_upgrade_replaces_existing_report(self):
        report = self.layer / "integration-summary-2026.3.1.md"
        report.write_text("previous success", encoding="utf-8")
        self.assertEqual(self.run_workflow(), 0)
        self.assertNotEqual(report.read_text(), "previous success")


class DependencyPtestTests(unittest.TestCase):
    def test_fragment_is_disabled_when_dependency_ptest_fails(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            layer_dir = Path(temp_dir) / "layer"
            include_dir = layer_dir / "conf/include"
            include_dir.mkdir(parents=True)
            (include_dir / "ptest-packagelists-meta-homeassistant.inc").write_text(
                'PTESTS_FAST_META_HOMEASSISTANT = "\\\n'
                "    python3-fast-package \\\n"
                "    python3-second-package \\\n"
                '"\n'
                'PTESTS_SLOW_META_HOMEASSISTANT = "\\\n"\n',
                encoding="utf-8",
            )
            run_log = RunLog("2026.3.1")
            successful = subprocess.CompletedProcess([], 0, "")
            failed = subprocess.CompletedProcess([], 1, "ptest failure")
            with (
                patch(
                    "ha_upgrade.validation._run_in_setup", side_effect=[successful, successful]
                ) as run_setup,
                patch("ha_upgrade.validation._run_logged", return_value=failed) as run_logged,
            ):
                blockers = _run_dependency_ptests(
                    [
                        ("python3-fast-package", layer_dir),
                        ("python3-second-package", layer_dir),
                    ],
                    layer_dir,
                    Path(temp_dir) / "setup",
                    lambda *_args: successful,
                    run_log,
                    {
                        "python3-fast-package": True,
                        "python3-second-package": True,
                    },
                    ["python3-fast-package", "python3-second-package"],
                )

        self.assertEqual(blockers, ["Ptest image validation failed for python3-fast-package"])
        self.assertEqual(run_setup.call_count, 2)
        self.assertIn("disable-fragment", run_setup.call_args.args[1])
        self.assertEqual(run_logged.call_count, 1)
        self.assertEqual(run_log.recipe("python3-fast-package").ptest_present, "yes")
        self.assertEqual(
            run_log.recipe("python3-fast-package").ptest_passed,
            "not passed (image validation)",
        )
        self.assertEqual(run_log.recipe("python3-second-package").ptest_passed, "not run")

    def test_reports_missing_ptest_support_for_staged_dependency(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            layer_dir = Path(temp_dir) / "layer"
            include_dir = layer_dir / "conf/include"
            include_dir.mkdir(parents=True)
            (include_dir / "ptest-packagelists-meta-homeassistant.inc").write_text(
                'PTESTS_FAST_META_HOMEASSISTANT = "\\\n    python3-other \\\n"\n'
                'PTESTS_SLOW_META_HOMEASSISTANT = "\\\n"\n',
                encoding="utf-8",
            )
            log = RunLog("2026.3.1")
            blockers = _run_dependency_ptests(
                [("python3-no-ptest", Path(temp_dir))],
                layer_dir,
                Path(temp_dir) / "setup",
                lambda *_args: self.fail("no ptest command should run"),
                log,
                {"python3-no-ptest": True},
                ["python3-no-ptest"],
            )

        self.assertEqual(blockers, [])
        self.assertEqual(log.recipe("python3-no-ptest").ptest_present, "no")
        self.assertEqual(log.recipe("python3-no-ptest").ptest_passed, "not available")
        self.assertTrue(any("Review ptest coverage" in task for task in log.open_tasks))


if __name__ == "__main__":
    unittest.main()
