#!/usr/bin/env python3
"""Offline tests for CI planning, shared builds, and independent stages."""

import ast
import contextlib
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ha_ci import plan as planner
from ha_ci import validate as ci

RUN_PTEST_BATCH = ci.run_ptest_batch
PTEST_ENVIRONMENT = ci.ptest_environment
IMAGE_SIGNATURES = ci.image_signatures
REAL_RUN = subprocess.run


class ValidationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ha-ci-test-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "CI tests")
        self.git("config", "user.email", "ci@example.invalid")
        self.git("remote", "add", "origin", str(self.repo))
        self.initial = self.commit("README.md", "initial")
        self.state = self.root / "state"
        self.state.mkdir()
        self.environment = patch.dict(
            os.environ,
            {
                "CI_REPOSITORY": "test/ha",
                "CI_REF": "refs/heads/main",
                "CI_RUN_ID": "1",
                "CI_RUN_ATTEMPT": "1",
                "GITHUB_STEP_SUMMARY": "",
            },
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)
        cleanup = patch.object(ci, "clean_image")
        self.addCleanup(cleanup.stop)
        self.ptest_statuses = {}
        self.homeassistant_suites = {"core": 0, "integrations": 0}
        self.batch_status = 0
        batch = patch.object(ci, "run_ptest_batch", side_effect=self.run_ptest_batch)
        self.batch = batch.start()
        self.addCleanup(batch.stop)
        self.environment_inputs = {"version": 1, "layers": {"dependency": {"revision": "a" * 40}}}
        environment = patch.object(
            ci, "ptest_environment", side_effect=lambda *args: self.environment_inputs
        )
        self.environment_query = environment.start()
        self.addCleanup(environment.stop)
        self.signature_inputs = {}
        signatures = patch.object(
            ci,
            "image_signatures",
            side_effect=lambda repo, setup, targets, **kwargs: {
                target: self.signature_inputs.get(target, "signature") for target in targets
            },
        )
        self.signatures = signatures.start()
        self.addCleanup(signatures.stop)

    def fingerprints(self, revision, recipes):
        return {
            recipe: ci.hashlib.sha256(
                json.dumps(
                    [
                        fingerprint,
                        self.signature_inputs.get(
                            f"meta-homeassistant-image-ptest-{recipe}", "signature"
                        ),
                    ]
                ).encode()
            ).hexdigest()
            for recipe, fingerprint in planner.recipe_fingerprints(
                self.repo,
                revision,
                recipes,
            ).items()
        }

    def run_ptest_batch(self, repo, setup, targets, directory):
        for target in targets:
            recipe = target.removeprefix("meta-homeassistant-image-ptest-")
            status = self.ptest_statuses.get(recipe, "passed")
            if status is not None:
                (directory / target).write_text(status)
                if (
                    target == ci.HOMEASSISTANT_PTEST_TARGET
                    and self.homeassistant_suites is not None
                ):
                    ci.write_json(directory / f"{target}.suites.json", self.homeassistant_suites)
        return self.batch_status

    def git(self, *args):
        return planner.git(self.repo, *args)

    def commit(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        self.git("add", "--", name)
        self.git("commit", "-qm", text)
        return self.git("rev-parse", "HEAD")

    def bitbake_testimage_stub(self, commands):
        return (
            "bitbake() {\n"
            '    test "$#" -eq 4 && test "$1" = -q && test "$2" = -R && '
            'test "$4" = core-image-homeassistant-full || return 1\n'
            '    local directory="${3%/*}"\n'
            '    printf "%s\\n" "$4" >> ' + shlex.quote(str(commands)) + "\n"
            '    printf "%s - OK - All required tests passed\\n" "$4" > "$directory/testimage.log"\n'
            '    printf \'{"status":"passed","logfile":"%s/testimage.log"}\\n\' '
            '"$directory" > "$directory/$4.passed.json"\n'
            "}\n"
        )

    def baseline(self, revision=None, ref=None):
        revision = revision or self.initial
        recipes = ["python3-one", "python3-two"]
        fingerprints = self.fingerprints(revision, recipes) if revision != "0" * 40 else {}
        return {
            "policy": planner.POLICY,
            "scope": {**ci.scope(), "ref": ref or os.environ["CI_REF"]},
            "revision": revision,
            "enabled_ptests": recipes,
            "ptest_results": {
                recipe: {
                    "fingerprint": fingerprints.get(recipe, "unavailable"),
                    "status": "passed",
                    "environment": ci.hashlib.sha256(
                        json.dumps(self.environment_inputs, sort_keys=True).encode()
                    ).hexdigest(),
                }
                for recipe in recipes
            },
        }

    def save_baseline(self, baseline, name="main"):
        directory = self.state / "baselines"
        directory.mkdir(exist_ok=True)
        ci.write_json(directory / f"{name}.json", baseline)

    def report(self, **values):
        report = planner.plan(self.repo, self.baseline(), self.git("rev-parse", "HEAD"))
        report.update(scope=ci.scope(), revision=self.git("rev-parse", "HEAD"), results={})
        report["ptest_results"] = self.baseline()["ptest_results"]
        report.update(values)
        environment_key = ci.hashlib.sha256(
            json.dumps(self.environment_inputs, sort_keys=True).encode()
        ).hexdigest()
        fingerprints = self.fingerprints(
            report["revision"],
            list(report["ptest_results"]),
        )
        cache = ci.ptest_cache_path(self.state, report["scope"], environment_key)
        for recipe, result in report["ptest_results"].items():
            if (
                result.get("environment") == environment_key
                and result.get("fingerprint") == fingerprints[recipe]
                and result.get("status") in ("passed", "failed")
            ):
                path = cache / f"{fingerprints[recipe]}.json"
                if not path.exists():
                    cache.mkdir(parents=True, exist_ok=True)
                    ci.write_json(path, result)
        return report

    def test_accumulated_recipe_change_survives_documentation_commit(self):
        self.commit("recipes-devtools/python/python3-one_1.bb", "recipe")
        self.commit("README.md", "docs last")
        report = planner.plan(self.repo, self.baseline(), self.git("rev-parse", "HEAD"))
        self.assertEqual(report["recipes"], ["python3-one"])
        self.assertIn("README.md", report["changed_files"])

    def test_docs_and_shared_configuration_are_reported_as_non_recipe_changes(self):
        self.commit("conf/distro/homeassistant.conf", 'DISTRO_FEATURES = ""')
        self.commit("README.md", "documentation")
        report = planner.plan(self.repo, self.baseline(), self.git("rev-parse", "HEAD"))
        self.assertEqual(report["recipes"], [])
        self.assertEqual(report["changed_files"], ["README.md", "conf/distro/homeassistant.conf"])
        self.assertIn("configuration changed", report["reason"])

    def test_homeassistant_build_configuration_change_is_reported(self):
        self.commit("configurations/homeassistant.conf.json", '{"version": "1"}')
        report = planner.plan(self.repo, self.baseline(), self.git("rev-parse", "HEAD"))
        self.assertEqual(report["recipes"], [])
        self.assertEqual(report["changed_files"], ["configurations/homeassistant.conf.json"])
        self.assertIn("configuration changed", report["reason"])

    def test_recipe_local_files_and_shared_include_chains(self):
        self.commit("recipes-devtools/python/python3-one_1.bb", "require common.inc")
        self.commit("recipes-devtools/python/python3-two_1.bb", "require wrapper.inc")
        self.commit("recipes-devtools/python/wrapper.inc", "require common.inc")
        self.commit("recipes-devtools/python/common.inc", "initial include")
        previous = self.baseline(self.git("rev-parse", "HEAD"))
        self.commit("recipes-devtools/python/common.inc", "updated include")
        self.commit("recipes-devtools/python/python3-one/run-ptest", "runner")
        report = planner.plan(self.repo, previous, self.git("rev-parse", "HEAD"))
        self.assertEqual(report["recipes"], ["python3-one", "python3-two"])

    def test_thisdir_include_chain_selects_only_consuming_recipes(self):
        self.commit("recipes-devtools/python/python3-one_1.bb", "require ${THISDIR}/wrapper.inc")
        self.commit("recipes-devtools/python/python3-two_1.bb", "require unrelated.inc")
        self.commit("recipes-devtools/python/wrapper.inc", "require ${THISDIR}/shared/common.inc")
        self.commit("recipes-devtools/python/shared/common.inc", "initial")
        previous = self.baseline(self.git("rev-parse", "HEAD"))
        self.commit("recipes-devtools/python/shared/common.inc", "changed")
        report = planner.plan(self.repo, previous, self.git("rev-parse", "HEAD"))
        self.assertEqual(report["recipes"], ["python3-one"])
        self.assertNotIn("configuration changed", report["reason"])

    def test_rename_and_deleted_recipe_are_detected(self):
        self.commit("recipes-devtools/python/python3-one_1.bb", "recipe")
        previous = self.baseline(self.git("rev-parse", "HEAD"))
        self.git(
            "mv",
            "recipes-devtools/python/python3-one_1.bb",
            "recipes-devtools/python/python3-one_2.bb",
        )
        self.git("commit", "-qm", "upgrade")
        self.assertEqual(
            planner.plan(self.repo, previous, self.git("rev-parse", "HEAD"))["recipes"],
            ["python3-one"],
        )
        previous = self.baseline(self.git("rev-parse", "HEAD"))
        self.git("rm", "recipes-devtools/python/python3-one_2.bb")
        self.git("commit", "-qm", "delete")
        self.assertEqual(
            planner.plan(self.repo, previous, self.git("rev-parse", "HEAD"))["recipes"],
            ["python3-one"],
        )

    def test_first_run_has_no_validated_ancestor(self):
        report = planner.plan(self.repo, None, self.initial)
        self.assertIsNone(report["baseline_revision"])
        self.assertEqual(report["ptest_results"], {})

    def test_branch_uses_own_validated_ancestor(self):
        self.save_baseline(self.baseline())
        newer = self.commit("README.md", "newer")
        self.save_baseline(self.baseline(newer, "refs/heads/other"), "other")
        baseline = planner.find_baseline(self.repo, self.state / "baselines", ci.scope(), newer)
        self.assertEqual(baseline["revision"], self.initial)

    def test_new_branch_uses_nearest_validated_ancestor(self):
        self.save_baseline(self.baseline())
        newer = self.commit("README.md", "newer")
        self.save_baseline(self.baseline(newer, "refs/heads/other"), "other")
        with patch.dict(os.environ, {"CI_REF": "refs/heads/new"}):
            baseline = planner.find_baseline(self.repo, self.state / "baselines", ci.scope(), newer)
        self.assertEqual(baseline["revision"], newer)

    def test_superseded_run_cannot_regress_branch_baseline(self):
        newer = self.commit("README.md", "newer")
        self.save_baseline(self.baseline(newer))
        with self.assertRaisesRegex(RuntimeError, "Superseded"):
            planner.find_baseline(self.repo, self.state / "baselines", ci.scope(), self.initial)

    def test_new_branch_can_reuse_old_fork_after_main_has_advanced(self):
        baseline = self.baseline()
        history = self.state / "baselines/history"
        history.mkdir(parents=True)
        ci.write_json(history / "initial.json", baseline)
        newer = self.commit("README.md", "main advanced")
        self.save_baseline(self.baseline(newer))
        self.git("switch", "-qc", "feature", self.initial)
        feature = self.commit("README.md", "feature diverged")
        with patch.dict(os.environ, {"CI_REF": "refs/heads/feature"}):
            result = planner.find_baseline(
                self.repo,
                self.state / "baselines",
                ci.scope(),
                feature,
            )
        self.assertEqual(result["revision"], self.initial)

    def test_intentional_branch_rollback_can_be_validated(self):
        newer = self.commit("README.md", "newer")
        self.save_baseline(self.baseline(newer))
        self.git("switch", "-qc", "rollback", self.initial)
        with patch.dict(os.environ, {"CI_REF": "refs/heads/rollback"}):
            self.save_baseline(self.baseline(newer), "rollback")
            self.assertIsNone(
                planner.find_baseline(
                    self.repo,
                    self.state / "baselines",
                    ci.scope(),
                    self.initial,
                )
            )

    def test_diverged_unavailable_invalid_and_foreign_baselines_are_not_reused(self):
        other = self.commit("README.md", "other branch")
        self.save_baseline(self.baseline(other))
        self.git("switch", "-qc", "diverged", self.initial)
        self.commit("README.md", "diverged")
        self.save_baseline(self.baseline("0" * 40), "missing")
        self.save_baseline({**self.baseline(), "scope": {}}, "foreign")
        self.save_baseline({"policy": 0}, "old")
        (self.state / "baselines/broken.json").write_text("{")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertIsNone(
                planner.find_baseline(
                    self.repo, self.state / "baselines", ci.scope(), self.git("rev-parse", "HEAD")
                )
            )

    def test_lock_excludes_other_runs_and_only_owner_can_release(self):
        (self.state / "validation.lock").touch()
        ci.acquire(self.state, timeout=0)
        with patch.dict(os.environ, {"CI_RUN_ID": "2"}):
            with self.assertRaisesRegex(RuntimeError, "locked"):
                ci.acquire(self.state, timeout=0)
            with self.assertRaisesRegex(RuntimeError, "does not own"):
                ci.assert_owner(self.state)
            ci.release(self.state)
        self.assertTrue((self.state / "build.lock").exists())
        ci.release(self.state)
        ci.acquire(self.state, timeout=0)
        ci.release(self.state)

    def test_changed_and_newly_enabled_ptests_only(self):
        self.commit("recipes-devtools/python/python3-one_1.bb", "changed recipe")
        report = self.report(recipes=["python3-one", "python3-disabled"])
        with (
            patch.object(ci, "get_variable", return_value="python3-two python3-one python3-new"),
            patch.object(ci, "validate") as build,
        ):
            ci.ptests(self.repo, self.root, self.state, report)
        self.assertEqual(report["selected_ptests"], ["python3-new", "python3-one"])
        self.assertEqual(
            self.batch.call_args.args[2],
            [
                "meta-homeassistant-image-ptest-python3-new",
                "meta-homeassistant-image-ptest-python3-one",
            ],
        )
        self.batch.assert_called_once()
        build.assert_not_called()

    def test_no_changes_does_not_retest_dependencies(self):
        with (
            patch.object(ci, "get_variable", return_value="python3-one python3-two"),
            patch.object(ci, "validate") as build,
        ):
            ci.ptests(self.repo, self.root, self.state, self.report())
        build.assert_not_called()
        self.batch.assert_not_called()

    def test_legacy_results_without_provenance_are_revalidated(self):
        report = self.report(
            ptest_results={
                recipe: {"fingerprint": "previous", "status": "passed"}
                for recipe in ("python3-one", "python3-two")
            }
        )
        with patch.object(ci, "get_variable", return_value="python3-one python3-two"):
            ci.ptests(self.repo, self.root, self.state, report)
        self.assertEqual(report["selected_ptests"], ["python3-one", "python3-two"])
        environments = list((self.state / "ptest-cache").glob("*/*/environment.json"))
        self.assertEqual(len(environments), 1)
        self.assertEqual(json.loads(environments[0].read_text()), self.environment_inputs)
        saved = json.loads(
            next(
                environments[0].parent.glob(
                    report["ptest_results"]["python3-one"]["fingerprint"] + ".json"
                )
            ).read_text()
        )
        self.assertEqual(saved, report["ptest_results"]["python3-one"])
        self.assertEqual(saved["run"], ["test/ha", "1", "1"])

    def test_cache_provenance_mismatch_is_reported_instead_of_reused(self):
        cache = self.state / "ptest-cache"
        cache.mkdir()
        ci.write_json(
            cache / "fingerprint.json",
            {
                "status": "passed",
                "fingerprint": "fingerprint",
                "environment": "wrong",
            },
        )
        with self.assertRaisesRegex(RuntimeError, "provenance does not match"):
            ci.reusable_ptest_results(cache, "expected", {"python3-one": "fingerprint"})

    def test_returning_layer_combination_reuses_history_across_branches(self):
        first = self.report(ptest_results={})
        with patch.object(ci, "get_variable", return_value="python3-one python3-two"):
            ci.ptests(self.repo, self.root, self.state, first)
            self.environment_inputs = {
                **self.environment_inputs,
                "layers": {"dependency": {"revision": "b" * 40}},
            }
            second = self.report(ptest_results=first["ptest_results"])
            ci.ptests(self.repo, self.root, self.state, second)
            self.assertEqual(second["selected_ptests"], ["python3-one", "python3-two"])
            self.assertNotEqual(first["ptest_environment"], second["ptest_environment"])
            self.environment_inputs = {
                **self.environment_inputs,
                "layers": {"dependency": {"revision": "a" * 40}},
            }
            self.commit("README.md", "unrelated documentation")
            with patch.dict(os.environ, {"CI_REF": "refs/heads/returning", "CI_RUN_ID": "2"}):
                returning = self.report(ptest_results={}, baseline_ptests=[])
                self.batch.reset_mock()
                ci.ptests(self.repo, self.root, self.state, returning)
        self.assertEqual(returning["selected_ptests"], [])
        self.batch.assert_not_called()
        self.assertEqual(returning["ptest_results"], first["ptest_results"])
        self.assertEqual(len(list((self.state / "ptest-cache").glob("*/*/environment.json"))), 2)

    def test_recipe_content_change_retests_only_that_recipe_and_can_be_reverted(self):
        recipe_path = "recipes-devtools/python/python3-one_1.bb"
        self.commit(recipe_path, "initial recipe")
        first = self.report(ptest_results={})
        with patch.object(ci, "get_variable", return_value="python3-one python3-two"):
            ci.ptests(self.repo, self.root, self.state, first)
            self.commit(recipe_path, "changed recipe")
            self.commit("README.md", "unrelated documentation")
            changed = self.report(ptest_results=first["ptest_results"])
            ci.ptests(self.repo, self.root, self.state, changed)
            self.assertEqual(changed["selected_ptests"], ["python3-one"])
            self.commit(recipe_path, "initial recipe")
            reverted = self.report(ptest_results=changed["ptest_results"])
            self.batch.reset_mock()
            ci.ptests(self.repo, self.root, self.state, reverted)
        self.batch.assert_not_called()
        self.assertEqual(reverted["ptest_results"], first["ptest_results"])

    def test_recipe_runner_permissions_and_content_are_fingerprinted(self):
        self.git("config", "core.filemode", "true")
        self.commit("recipes-devtools/python/python3-one_1.bb", "recipe")
        runner = "recipes-devtools/python/python3-one/run-ptest"
        self.commit(runner, "#!/bin/sh\n")
        recipes = ["python3-one", "python3-two"]
        before = planner.recipe_fingerprints(self.repo, self.git("rev-parse", "HEAD"), recipes)
        docs = self.commit("README.md", "documentation only")
        self.assertEqual(planner.recipe_fingerprints(self.repo, docs, recipes), before)
        self.git("update-index", "--chmod=+x", runner)
        self.git("commit", "-qm", "make test runner executable")
        permissions = planner.recipe_fingerprints(self.repo, self.git("rev-parse", "HEAD"), recipes)
        self.assertNotEqual(permissions["python3-one"], before["python3-one"])
        self.assertEqual(permissions["python3-two"], before["python3-two"])
        content = self.commit(runner, "#!/bin/sh\nexit 1\n")
        after = planner.recipe_fingerprints(self.repo, content, recipes)
        self.assertNotEqual(after["python3-one"], permissions["python3-one"])
        self.assertEqual(after["python3-two"], permissions["python3-two"])

    def test_pending_result_is_retried_but_successful_sibling_is_reused(self):
        first = self.report(ptest_results={})
        self.ptest_statuses = {"python3-one": None}
        with patch.object(ci, "get_variable", return_value="python3-one python3-two"):
            with self.assertRaisesRegex(RuntimeError, "python3-one"):
                ci.ptests(self.repo, self.root, self.state, first)
            self.ptest_statuses = {}
            following = self.report(ptest_results=first["ptest_results"])
            ci.ptests(self.repo, self.root, self.state, following)
        self.assertEqual(following["selected_ptests"], ["python3-one"])
        self.assertEqual(
            following["ptest_results"]["python3-two"], first["ptest_results"]["python3-two"]
        )

    def test_environment_change_during_tests_does_not_archive_results(self):
        def change_environment(*args):
            self.environment_inputs = {**self.environment_inputs, "changed": True}
            return self.run_ptest_batch(*args)

        self.batch.side_effect = change_environment
        with patch.object(ci, "get_variable", return_value="python3-one"):
            with self.assertRaisesRegex(RuntimeError, "environment changed"):
                ci.ptests(self.repo, self.root, self.state, self.report(ptest_results={}))
        self.assertEqual(
            list((self.state / "ptest-cache").glob("*/*/*.json")),
            list((self.state / "ptest-cache").glob("*/*/environment.json")),
        )

    def environment_setup(self):
        setup = self.state / "bitbake-builds" / ci.CONFIGURATION
        (setup / "build/conf").mkdir(parents=True)
        (setup / "config").mkdir()
        (setup / "layers").mkdir()
        (setup / "layers/meta-homeassistant").symlink_to(self.repo)
        ci.write_json(
            self.state / "configuration.conf.json",
            {
                "sources": {"meta-homeassistant": {"local": {"path": str(self.repo)}}},
                "bitbake-setup": {
                    "configurations": [
                        {
                            "name": ci.CONFIGURATION,
                            "oe-fragments": [],
                        }
                    ]
                },
            },
        )
        ci.write_json(setup / "config/sources-fixed-revisions.json", {"sources": {}})
        (setup / "build/conf/local.conf").write_text("require conf/toolcfg.conf\n")
        (setup / "build/conf/bblayers.conf").write_text(f'BBLAYERS = "{setup}/layers"\n')
        (setup.parent / "site.conf").write_text('DL_DIR = "/cache/downloads"\n')
        return setup

    def test_ptest_list_changes_only_validate_affected_images(self):
        setup = self.environment_setup()
        package_list = "conf/include/ptest-packagelists-meta-homeassistant.inc"
        self.commit(package_list, 'PTESTS_FAST_META_HOMEASSISTANT = "python3-one python3-two"')
        self.commit("recipes-devtools/python/python3-one_1.bb", 'PV = "1"')
        with (
            patch.object(ci, "ptest_environment", side_effect=PTEST_ENVIRONMENT),
            patch.object(ci, "get_variable", return_value="python3-one python3-two") as enabled,
        ):
            initial = self.report(ptest_results={})
            ci.ptests(self.repo, setup, self.state, initial)

            self.commit(
                package_list,
                'PTESTS_FAST_META_HOMEASSISTANT = "python3-one python3-two python3-new"',
            )
            enabled.return_value = "python3-one python3-two python3-new"
            added = self.report(ptest_results={})
            ci.ptests(self.repo, setup, self.state, added)
            self.assertEqual(added["selected_ptests"], ["python3-new"])
            self.assertEqual(added["ptest_environment"], initial["ptest_environment"])

            self.commit(package_list, 'PTESTS_FAST_META_HOMEASSISTANT = "python3-one python3-new"')
            self.commit("recipes-devtools/python/python3-one_1.bb", 'PV = "2"')
            enabled.return_value = "python3-one python3-new"
            changed = self.report(ptest_results={})
            ci.ptests(self.repo, setup, self.state, changed)
            self.assertEqual(changed["selected_ptests"], ["python3-one"])
            self.assertEqual(changed["reused_ptests"], ["python3-new"])
            self.assertNotIn("python3-two", changed["ptest_results"])

    def test_tooling_edits_reuse_results_but_explicit_policy_changes_invalidate_them(self):
        setup = self.environment_setup()
        self.commit(
            "recipes-devtools/python/python3-consumer_1.bb", 'RDEPENDS:${PN} = "python3-helper"\n'
        )
        inputs = {
            "tools/ci/src/ha_ci/validate.py": "# validation policy\n",
            "tools/ci/src/ha_ci/plan.py": "# recipe fingerprint policy\n",
        }
        for path, content in inputs.items():
            revision = self.commit(path, content)

        legacy = PTEST_ENVIRONMENT(self.repo, setup, self.state, revision)
        legacy["version"] = 1
        legacy_key = ci.hashlib.sha256(json.dumps(legacy, sort_keys=True).encode()).hexdigest()
        legacy_cache = ci.ptest_cache_path(self.state, ci.scope(), legacy_key)
        legacy_cache.mkdir(parents=True)
        fingerprint = planner.recipe_fingerprints(
            self.repo,
            revision,
            ["python3-consumer"],
        )["python3-consumer"]
        ci.write_json(
            legacy_cache / f"{fingerprint}.json",
            {
                "status": "passed",
                "environment": legacy_key,
                "fingerprint": fingerprint,
            },
        )

        with (
            patch.object(ci, "ptest_environment", side_effect=PTEST_ENVIRONMENT),
            patch.object(ci, "get_variable", return_value="python3-consumer"),
        ):
            initial = self.report(ptest_results={})
            ci.ptests(self.repo, setup, self.state, initial)
            self.assertEqual(initial["selected_ptests"], ["python3-consumer"])
            for path, content in inputs.items():
                with self.subTest(path=path):
                    changed_content = (
                        'PV = "2"\n' if path.endswith(".bb") else content + "# changed\n"
                    )
                    self.commit(path, changed_content)
                    changed = self.report(ptest_results={})
                    ci.ptests(self.repo, setup, self.state, changed)
                    self.assertEqual(changed["selected_ptests"], [])
                    self.assertEqual(changed["ptest_environment"], initial["ptest_environment"])
                    self.commit(path, content)
                    restored = self.report(ptest_results={})
                    ci.ptests(self.repo, setup, self.state, restored)
                    self.assertEqual(restored["selected_ptests"], [])
                    self.assertEqual(restored["ptest_environment"], initial["ptest_environment"])
            self.commit("docs/testing.md", "documentation only")
            documentation = self.report(ptest_results={})
            ci.ptests(self.repo, setup, self.state, documentation)
            self.assertEqual(documentation["selected_ptests"], [])
            with patch.object(
                ci, "PTEST_VALIDATION_CACHE_VERSION", ci.PTEST_VALIDATION_CACHE_VERSION + 1
            ):
                policy = self.report(ptest_results={})
                ci.ptests(self.repo, setup, self.state, policy)
                self.assertEqual(policy["selected_ptests"], ["python3-consumer"])
                self.assertNotEqual(policy["ptest_environment"], initial["ptest_environment"])
        self.assertEqual(self.batch.call_count, 2)

    def test_dependency_signature_change_retests_consumer_not_unrelated_image(self):
        first = self.report(ptest_results={})
        with patch.object(ci, "get_variable", return_value="python3-one python3-two"):
            ci.ptests(self.repo, self.root, self.state, first)
            self.commit("recipes-devtools/python/python3-helper_1.bb", 'PV = "2"\n')
            self.signature_inputs["meta-homeassistant-image-ptest-python3-one"] = "new dependency"
            following = self.report(ptest_results=first["ptest_results"])
            ci.ptests(self.repo, self.root, self.state, following)
        self.assertEqual(following["selected_ptests"], ["python3-one"])
        self.assertEqual(first["ptest_environment"], following["ptest_environment"])
        self.assertEqual(
            following["ptest_results"]["python3-two"],
            first["ptest_results"]["python3-two"],
        )
        self.assertEqual(
            self.signatures.call_args.args[2],
            [
                "meta-homeassistant-image-ptest-python3-one",
                "meta-homeassistant-image-ptest-python3-two",
                ci.TARGET,
            ],
        )
        self.assertIn("Reused 1 of 2 results; selected 1 images", ci.validation_summary(following))

    def test_recipe_inputs_are_not_part_of_global_environment(self):
        setup = self.environment_setup()
        initial = PTEST_ENVIRONMENT(self.repo, setup, self.state, self.initial)
        for path in (
            "recipes-devtools/python/python3-one_1.bb",
            "recipes-devtools/python/python3-one/run-ptest",
            "recipes-devtools/python/python3-one.inc",
            "recipes-devtools/python/common.inc",
            "recipes-homeassistant/images/meta-homeassistant-image-ptest.bb",
            "dynamic-layers/test/recipes-python/python3-one_%.bbappend",
            "conf/include/shared.inc",
            "classes/unrelated.bbclass",
            "lib/unrelated.py",
            "tools/ci/tests/test_ci_validation.py",
            "pyproject.toml",
        ):
            with self.subTest(path=path):
                revision = self.commit(path, "# changed recipe input\n")
                self.assertEqual(
                    PTEST_ENVIRONMENT(self.repo, setup, self.state, revision),
                    initial,
                )

    def test_signature_export_uses_one_signature_only_invocation(self):
        targets = ["meta-homeassistant-image-ptest-python3-one", ci.TARGET]
        inputs = {
            target: {
                "basehash": "base",
                "file_checksums": [],
                "dependencies": {f"{target}.do_image_complete": "image hash"},
            }
            for target in targets
        }

        def export(command, **kwargs):
            arguments = command[5:]
            self.assertEqual(arguments[0], "bitbake")
            self.assertEqual(arguments[1], "-q")
            self.assertEqual(arguments[4:], ["-S", "none", "-c", "testimage", *targets])
            configuration = Path(arguments[3]).read_text()
            output = json.loads(
                next(
                    line.split(" = ", 1)[1]
                    for line in configuration.splitlines()
                    if line.startswith("HA_CI_SIGNATURE_OUTPUT = ")
                )
            )
            ci.write_json(Path(output), inputs)

        with patch.object(ci.subprocess, "run", side_effect=export) as run:
            first = IMAGE_SIGNATURES(self.repo, self.root, targets)
            self.assertEqual(first, IMAGE_SIGNATURES(self.repo, self.root, targets))
            inputs[targets[0]]["dependencies"][f"{targets[0]}.do_image_complete"] = "changed"
            changed = IMAGE_SIGNATURES(self.repo, self.root, targets)
        self.assertNotEqual(first[targets[0]], changed[targets[0]])
        self.assertEqual(first[ci.TARGET], changed[ci.TARGET])
        self.assertEqual(run.call_count, 3)

    def test_signature_export_rejects_missing_or_incomplete_output(self):
        targets = [ci.TARGET]
        with patch.object(ci.subprocess, "run"):
            with self.assertRaisesRegex(RuntimeError, "did not export"):
                IMAGE_SIGNATURES(self.repo, self.root, targets)

        def export(command, **kwargs):
            configuration = Path(command[8]).read_text()
            output = json.loads(
                next(
                    line.split(" = ", 1)[1]
                    for line in configuration.splitlines()
                    if line.startswith("HA_CI_SIGNATURE_OUTPUT = ")
                )
            )
            ci.write_json(Path(output), {ci.TARGET: {"basehash": "incomplete"}})

        with patch.object(ci.subprocess, "run", side_effect=export):
            with self.assertRaisesRegex(RuntimeError, "Invalid BitBake CI signature"):
                IMAGE_SIGNATURES(self.repo, self.root, targets)

    def test_environment_tracks_nested_and_automatic_build_configuration(self):
        setup = self.environment_setup()
        files = {
            "toolcfg.conf": 'require conf/nested/runtime.inc\nTEST_SUITES = "ptest ssh"\n',
            "nested/runtime.inc": 'PACKAGECONFIG = "original"\n',
            "auto.conf": 'DISTRO_FEATURES:append = " ptest"\n',
        }
        for name, content in files.items():
            path = setup / "build/conf" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        git_index = setup / "build/conf/.git/index"
        git_index.parent.mkdir()
        git_index.write_bytes(b"\xff\x00")
        original = PTEST_ENVIRONMENT(self.repo, setup, self.state, self.initial)
        for name, content in files.items():
            with self.subTest(name=name):
                path = setup / "build/conf" / name
                path.write_text(content + 'EXTRA_IMAGE_FEATURES = "changed"\n')
                self.assertNotEqual(
                    PTEST_ENVIRONMENT(self.repo, setup, self.state, self.initial),
                    original,
                )
                path.write_text(content)
                self.assertEqual(
                    PTEST_ENVIRONMENT(self.repo, setup, self.state, self.initial),
                    original,
                )

    def test_environment_rejects_missing_required_build_configuration(self):
        setup = self.environment_setup()
        for name in ("local.conf", "bblayers.conf"):
            with self.subTest(name=name):
                path = setup / "build/conf" / name
                content = path.read_text()
                path.unlink()
                with self.assertRaisesRegex(RuntimeError, "Missing required build configuration"):
                    PTEST_ENVIRONMENT(self.repo, setup, self.state, self.initial)
                path.write_text(content)

    def test_environment_records_actual_layers_and_shared_metadata_not_documentation(self):
        setup = self.state / "bitbake-builds" / ci.CONFIGURATION
        (setup / "build/conf").mkdir(parents=True)
        (setup / "config").mkdir()
        layers = setup / "layers"
        layers.mkdir()
        (layers / "meta-homeassistant").symlink_to(self.repo, target_is_directory=True)
        dependency = layers / "dependency"
        REAL_RUN(["git", "clone", "--quiet", str(self.repo), str(dependency)], check=True)
        config = {
            "sources": {
                "meta-homeassistant": {"local": {"path": str(self.repo)}},
                "dependency": {
                    "git-remote": {
                        "uri": str(self.repo),
                        "branch": "main",
                        "rev": self.initial,
                    }
                },
            },
            "bitbake-setup": {
                "configurations": [
                    {
                        "name": ci.CONFIGURATION,
                        "oe-fragments": ["machine/qemux86-64"],
                    }
                ]
            },
        }
        ci.write_json(self.state / "configuration.conf.json", config)
        resolved = {"sources": config["sources"]}
        ci.write_json(setup / "config/sources-fixed-revisions.json", resolved)
        (setup / "build/conf/local.conf").write_text('MACHINE = "qemux86-64"\n')
        (setup / "build/conf/bblayers.conf").write_text(f'BBLAYERS = "{layers}/dependency"\n')
        (setup.parent / "site.conf").write_text('DL_DIR = "/cache/downloads"\n')
        first = PTEST_ENVIRONMENT(self.repo, setup, self.state, self.initial)
        self.assertEqual(first["layers"]["dependency"]["revision"], self.initial)
        self.assertEqual(first["layers"]["dependency"]["origin"], str(self.repo))
        self.assertNotIn("meta-homeassistant", first["layers"])
        self.assertNotIn(str(setup), first["build_config"]["build/conf/bblayers.conf"])
        docs_revision = self.commit("README.md", "new documentation")
        self.assertEqual(PTEST_ENVIRONMENT(self.repo, setup, self.state, docs_revision), first)
        list_revision = self.commit(
            "conf/include/ptest-packagelists-meta-homeassistant.inc",
            'PTESTS_FAST_META_HOMEASSISTANT = "python3-new"',
        )
        self.assertEqual(PTEST_ENVIRONMENT(self.repo, setup, self.state, list_revision), first)
        shared_revision = self.commit(
            "conf/distro/homeassistant.conf", 'DISTRO_FEATURES = "changed"'
        )
        shared = PTEST_ENVIRONMENT(self.repo, setup, self.state, shared_revision)
        self.assertNotEqual(shared, first)
        (setup / "build/conf/local.conf").write_text('MACHINE = "qemuarm64"\n')
        self.assertNotEqual(
            PTEST_ENVIRONMENT(self.repo, setup, self.state, shared_revision), shared
        )

        REAL_RUN(["git", "-C", str(dependency), "fetch", "--quiet", "origin"], check=True)
        REAL_RUN(
            ["git", "-C", str(dependency), "checkout", "--quiet", "--detach", shared_revision],
            check=True,
        )
        with self.assertRaisesRegex(RuntimeError, "expected resolved revision"):
            PTEST_ENVIRONMENT(self.repo, setup, self.state, shared_revision)
        resolved["sources"]["dependency"]["git-remote"]["rev"] = shared_revision
        ci.write_json(setup / "config/sources-fixed-revisions.json", resolved)
        with self.assertRaisesRegex(RuntimeError, "expected configured pin"):
            PTEST_ENVIRONMENT(self.repo, setup, self.state, shared_revision)
        config["sources"]["dependency"]["git-remote"]["rev"] = "main"
        ci.write_json(self.state / "configuration.conf.json", config)
        rolling = PTEST_ENVIRONMENT(self.repo, setup, self.state, shared_revision)
        self.assertEqual(rolling["layers"]["dependency"]["revision"], shared_revision)
        (dependency / "README.md").write_text("uncommitted changes")
        with self.assertRaisesRegex(RuntimeError, "tracked modifications"):
            PTEST_ENVIRONMENT(self.repo, setup, self.state, shared_revision)

    def test_image_validation_uses_dependency_signature_not_entire_checkout(self):
        setup = self.root / "setup"
        (setup / "build/conf").mkdir(parents=True)
        (setup / "config").mkdir()
        (setup / "build/conf/local.conf").write_text('MACHINE = "qemux86-64"\n')
        (setup / "config/sources-fixed-revisions.json").write_text('{"sources": {}}\n')
        git_index = setup / "config/.git/index"
        git_index.parent.mkdir()
        git_index.write_bytes(b"\xfa\x00\xff")
        environment = {"layers": {"dependency": {"revision": "a" * 40}}}
        with patch.object(ci, "ptest_environment", return_value=environment):
            initial = ci.image_validation_fingerprint(
                self.repo,
                setup,
                self.state,
                self.initial,
            )
            git_index.write_bytes(b"\x00\xff\xfa")
            self.assertEqual(
                ci.image_validation_fingerprint(self.repo, setup, self.state, self.initial),
                initial,
            )
            documentation = self.commit("docs/testing.md", "updated guide")
            self.assertEqual(
                ci.image_validation_fingerprint(self.repo, setup, self.state, documentation),
                initial,
            )
            unrelated = self.commit("recipes-devtools/python/python3-unused_1.bb", "unused")
            self.assertEqual(
                ci.image_validation_fingerprint(self.repo, setup, self.state, unrelated),
                initial,
            )
            changed = self.commit(
                "recipes-homeassistant/images/core-image-homeassistant-full.bb",
                "changed image input",
            )
            self.signature_inputs[ci.TARGET] = "changed image input"
            self.assertNotEqual(
                ci.image_validation_fingerprint(self.repo, setup, self.state, changed),
                initial,
            )
        with patch.object(ci, "ptest_environment", return_value=environment):
            unchanged_environment = ci.image_validation_fingerprint(
                self.repo,
                setup,
                self.state,
                changed,
            )
        with patch.object(
            ci,
            "ptest_environment",
            return_value={
                "layers": {"dependency": {"revision": "b" * 40}},
            },
        ):
            self.assertNotEqual(
                ci.image_validation_fingerprint(self.repo, setup, self.state, changed),
                unchanged_environment,
            )

    def test_image_reuses_the_combined_scan_only_for_the_same_environment_and_run(self):
        report = self.report(ptest_results={})
        with patch.object(ci, "get_variable", return_value="python3-one python3-two"):
            ci.ptests(self.repo, self.root, self.state, report)
        ci.write_json(self.state / "run.json", report)
        self.signatures.reset_mock()
        ci.image_validation_fingerprint(self.repo, self.root, self.state, report["revision"])
        self.signatures.assert_not_called()
        for field, value in (
            ("ptest_environment", "stale"),
            ("revision", "0" * 40),
            ("scope", {**report["scope"], "ref": "refs/heads/other"}),
        ):
            with self.subTest(field=field):
                ci.write_json(self.state / "run.json", {**report, field: value})
                self.signatures.reset_mock()
                ci.image_validation_fingerprint(
                    self.repo, self.root, self.state, report["revision"]
                )
                self.signatures.assert_called_once_with(self.repo, self.root, [ci.TARGET])

    def test_first_run_tests_every_enabled_dependency_in_one_batch(self):
        report = self.report(baseline_ptests=[], ptest_results={})
        with (
            patch.object(ci, "get_variable", return_value="python3-one python3-two"),
            patch.object(ci, "validate") as build,
        ):
            ci.ptests(self.repo, self.root, self.state, report)
        self.batch.assert_called_once()
        self.assertEqual(
            self.batch.call_args.args[2],
            [
                "meta-homeassistant-image-ptest-python3-one",
                "meta-homeassistant-image-ptest-python3-two",
            ],
        )
        build.assert_not_called()

    def test_build_configuration_change_retests_all_saved_ptest_results(self):
        report = self.report(
            baseline_ptests=["python3-one", "python3-two"],
            ptest_results={
                "python3-one": {"fingerprint": "previous", "status": "failed"},
                "python3-two": {"fingerprint": "previous", "status": "passed"},
            },
        )
        with patch.object(ci, "get_variable", return_value="python3-one python3-two"):
            ci.ptests(self.repo, self.root, self.state, report)
        self.assertEqual(report["selected_ptests"], ["python3-one", "python3-two"])
        self.batch.assert_called_once()

    def test_ptest_failure_is_named_and_remaining_dependencies_still_run(self):
        report = self.report(baseline_ptests=[], ptest_results={})
        self.ptest_statuses = {"python3-one": "failed"}
        self.batch_status = 1
        with (
            patch.object(ci, "get_variable", return_value="python3-one python3-two"),
        ):
            with self.assertRaisesRegex(RuntimeError, "python3-one"):
                ci.ptests(self.repo, self.root, self.state, report)
        self.batch.assert_called_once()
        self.assertEqual(report["ptest_results"]["python3-one"]["status"], "failed")
        self.assertEqual(report["ptest_results"]["python3-two"]["status"], "passed")
        self.assertEqual(report["ptest_results"]["python3-one"]["revision"], report["revision"])
        self.assertEqual(
            report["ptest_results"]["python3-one"]["environment"], report["ptest_environment"]
        )
        saved = json.loads((self.state / "run.json").read_text())["ptest_results"]
        self.assertEqual(saved, report["ptest_results"])

    def test_followup_run_retries_failures_but_reuses_successful_dependencies(self):
        first = self.report(baseline_ptests=[], ptest_results={})
        self.ptest_statuses = {"python3-one": "failed"}
        self.batch_status = 1
        with (
            patch.object(ci, "get_variable", return_value="python3-one python3-two"),
        ):
            with self.assertRaisesRegex(RuntimeError, "python3-one"):
                ci.ptests(self.repo, self.root, self.state, first)

        followup = self.report(
            baseline_ptests=["python3-one", "python3-two"],
            ptest_results=first["ptest_results"],
        )
        self.ptest_statuses = {}
        self.batch_status = 0
        self.batch.reset_mock()
        with (
            patch.object(ci, "get_variable", return_value="python3-one python3-two"),
            patch.dict(os.environ, {"CI_RUN_ID": "2"}),
        ):
            ci.ptests(self.repo, self.root, self.state, followup)

        self.assertEqual(followup["selected_ptests"], ["python3-one"])
        self.batch.assert_called_once()
        self.assertEqual(followup["ptest_results"]["python3-two"]["status"], "passed")
        self.assertEqual(followup["ptest_results"]["python3-one"]["status"], "passed")
        self.assertEqual(followup["ptest_results"]["python3-one"]["run"], ["test/ha", "2", "1"])

    def test_failed_ptests_are_retried_after_image_baseline_advances(self):
        first = self.report(baseline_ptests=[], ptest_results={})
        self.ptest_statuses = {"python3-one": "failed"}
        self.batch_status = 1
        with (
            patch.object(ci, "get_variable", return_value="python3-one python3-two"),
        ):
            with self.assertRaisesRegex(RuntimeError, "python3-one"):
                ci.ptests(self.repo, self.root, self.state, first)

        first["results"] = {"prepare": "passed", "ptests": "failed", "image": "passed"}
        first["ptest_results"]["python3-homeassistant"] = {"status": "passed"}
        ci.finish(self.repo, self.state, first)
        self.assertEqual(
            json.loads(ci.baseline_path(self.state).read_text())["revision"], self.initial
        )

        self.commit("README.md", "later change")
        ci.make_plan(self.repo, self.state)
        followup = json.loads((self.state / "run.json").read_text())
        self.assertEqual(followup["baseline_revision"], self.initial)
        self.assertEqual(followup["ptest_results"], {})
        self.batch.reset_mock()
        with (
            patch.object(ci, "get_variable", return_value="python3-one python3-two"),
        ):
            with self.assertRaisesRegex(RuntimeError, "python3-one"):
                ci.ptests(self.repo, self.root, self.state, followup)
        self.assertEqual(followup["selected_ptests"], ["python3-one"])
        self.batch.assert_called_once()

    def test_changed_recipe_inputs_reselect_a_failed_dependency(self):
        recipe_path = "recipes-devtools/python/python3-one_1.bb"
        results = self.baseline()["ptest_results"]
        results["python3-one"]["status"] = "failed"
        self.commit(recipe_path, "recipe v1")
        report = self.report(
            recipes=["python3-one"],
            changed_files=[recipe_path],
            baseline_ptests=["python3-one", "python3-two"],
            ptest_results=results,
        )
        with patch.object(ci, "get_variable", return_value="python3-one python3-two"):
            ci.ptests(self.repo, self.root, self.state, report)
        self.assertEqual(report["selected_ptests"], ["python3-one"])
        self.assertEqual(
            self.batch.call_args.args[2],
            [
                "meta-homeassistant-image-ptest-python3-one",
            ],
        )
        self.batch.assert_called_once()

    def test_empty_enabled_list_is_an_error(self):
        with patch.object(ci, "get_variable", return_value=""):
            with self.assertRaisesRegex(RuntimeError, "No enabled"):
                ci.ptests(self.repo, self.root, self.state, self.report())

    def test_missing_task_result_remains_pending_even_if_bitbake_returns_zero(self):
        report = self.report(baseline_ptests=[], ptest_results={})
        self.ptest_statuses = {"python3-one": None}
        with patch.object(ci, "get_variable", return_value="python3-one python3-two"):
            with self.assertRaisesRegex(RuntimeError, "python3-one"):
                ci.ptests(self.repo, self.root, self.state, report)
        self.assertEqual(report["ptest_results"]["python3-one"]["status"], "pending")
        self.assertEqual(report["ptest_results"]["python3-two"]["status"], "passed")
        self.assertEqual(
            json.loads((self.state / "run.json").read_text())["ptest_results"],
            report["ptest_results"],
        )

    def test_non_test_task_failure_is_not_hidden_by_passing_tests(self):
        report = self.report(baseline_ptests=[], ptest_results={})
        self.batch_status = 1
        with patch.object(ci, "get_variable", return_value="python3-one"):
            with self.assertRaisesRegex(RuntimeError, "batch failed with status 1"):
                ci.ptests(self.repo, self.root, self.state, report)
        self.assertEqual(report["ptest_results"]["python3-one"]["status"], "passed")

    def test_invalid_task_result_is_an_error(self):
        self.ptest_statuses = {"python3-one": "invalid"}
        with patch.object(ci, "get_variable", return_value="python3-one"):
            with self.assertRaisesRegex(RuntimeError, "Invalid ptest task result"):
                ci.ptests(
                    self.repo,
                    self.root,
                    self.state,
                    self.report(baseline_ptests=[], ptest_results={}),
                )

    def test_batch_uses_one_keep_going_command_and_isolates_results(self):
        targets = [
            "meta-homeassistant-image-ptest-python3-one",
            "meta-homeassistant-image-ptest-python3-two",
        ]
        directories = []

        def run_batch(repo, setup, selected, directory):
            directories.append(directory)
            self.assertFalse((directory / targets[0]).exists())
            with patch.object(
                ci.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)
            ) as run:
                status = RUN_PTEST_BATCH(repo, setup, selected, directory)
            self.assertEqual(
                run.call_args.args[0][-7:],
                [
                    "bitbake",
                    "-q",
                    "-k",
                    "-R",
                    str(directory / "results.conf"),
                    *targets,
                ],
            )
            self.assertFalse(run.call_args.kwargs["check"])
            self.assertNotIn("stdout", run.call_args.kwargs)
            configuration = (directory / "results.conf").read_text()
            self.assertIn('INHERIT += "ha-ci-ptest-results"', configuration)
            self.assertIn(json.dumps(str(directory)), configuration)
            event_class = directory / "classes/ha-ci-ptest-results.bbclass"
            self.assertTrue(event_class.is_file())
            self.assertIn('e.pn + "." + status + ".json"', event_class.read_text())
            self.assertIn('"logfile": e.logfile', event_class.read_text())
            self.run_ptest_batch(repo, setup, selected, directory)
            return status

        self.batch.side_effect = run_batch
        with patch.object(ci, "get_variable", return_value="python3-one python3-two"):
            for _ in range(2):
                self.environment_inputs = {**self.environment_inputs, "batch": len(directories)}
                ci.ptests(
                    self.repo,
                    self.root,
                    self.state,
                    self.report(baseline_ptests=[], ptest_results={}),
                )
        self.assertEqual(len(set(directories)), 2)
        self.assertTrue(all(not directory.exists() for directory in directories))

    def test_testimage_result_requires_a_completed_summary(self):
        target = "meta-homeassistant-image-ptest-python3-one"
        logfile = self.root / "log.do_testimage"
        for output in ("", "Starting QEMU\n", f"{target} - OK - All required tests"):
            with self.subTest(output=output):
                logfile.write_text(output)
                with self.assertRaisesRegex(RuntimeError, "No successful testimage summary"):
                    ci.testimage_status_from_log(target, str(logfile))
        logfile.write_text(
            f"{target} - OK - All required tests passed "
            "(successes=8, skipped=0, failures=0, errors=0)\n"
        )
        self.assertEqual(ci.testimage_status_from_log(target, str(logfile)), "passed")
        for status in ("FAIL", "FAILED"):
            with self.subTest(status=status):
                logfile.write_text(f"{target} - {status} - Required tests failed\n")
                self.assertEqual(ci.testimage_status_from_log(target, str(logfile)), "failed")

    def test_batch_does_not_pass_testimage_failure_reported_as_task_success(self):
        target = "meta-homeassistant-image-ptest-python3-one"

        def finish_bitbake(*args, **kwargs):
            logfile = self.root / "log.do_testimage"
            logfile.write_text(
                f"ERROR: {target}-1.0 do_testimage: {target} - FAILED - also check logs\n"
                f"NOTE: recipe {target}-1.0: task do_testimage: Succeeded\n"
            )
            (directory / f"{target}.passed.json").write_text(
                json.dumps(
                    {
                        "status": "passed",
                        "logfile": str(logfile),
                    }
                )
            )
            return subprocess.CompletedProcess(args[0], 0)

        directory = self.root / "ptest-batch"
        directory.mkdir()
        with patch.object(ci.subprocess, "run", side_effect=finish_bitbake):
            status = RUN_PTEST_BATCH(self.repo, self.root, [target], directory)

        self.assertEqual(status, 0)
        self.assertEqual((directory / target).read_text(), "failed")

    def test_batch_discards_stale_suite_results_and_collects_this_boot(self):
        target = ci.HOMEASSISTANT_PTEST_TARGET
        directory = self.root / "batch"
        directory.mkdir()
        logs = self.root / "logs"
        logs.mkdir()
        suites = logs / "homeassistant-suites.json"
        ci.write_json(suites, {"core": 0, "integrations": 0})

        class TaskStarted(SimpleNamespace):
            pass

        class TaskSucceeded(SimpleNamespace):
            pass

        def finish_bitbake(command, **kwargs):
            source = (directory / "classes/ha-ci-ptest-results.bbclass").read_text()
            body = source.split("python ha_ci_ptest_result() {", 1)[1].rsplit("}", 1)[0]
            data = {"TEST_LOG_DIR": str(logs), "HA_CI_PTEST_RESULTS": str(directory)}
            namespace = {
                "d": SimpleNamespace(getVar=data.get),
                "bb": SimpleNamespace(
                    build=SimpleNamespace(TaskStarted=TaskStarted, TaskSucceeded=TaskSucceeded)
                ),
                "e": TaskStarted(task="do_testimage", pn=target),
            }
            exec("def handler():\n" + textwrap.indent(textwrap.dedent(body), "    "), namespace)
            namespace["handler"]()
            self.assertFalse(suites.exists())
            ci.write_json(
                suites,
                {"core": 0, "integrations": 1, "failed_integrations": ["example"]},
            )
            logfile = logs / "log.do_testimage"
            logfile.write_text(f"{target} - OK - All required tests passed\n")
            namespace["e"] = TaskSucceeded(task="do_testimage", pn=target, logfile=str(logfile))
            namespace["handler"]()
            return subprocess.CompletedProcess(command, 0)

        with patch.object(ci.subprocess, "run", side_effect=finish_bitbake):
            RUN_PTEST_BATCH(self.repo, self.root, [target], directory)
        self.assertEqual((directory / target).read_text(), "passed")
        self.assertEqual(
            json.loads((directory / f"{target}.suites.json").read_text()),
            {"core": 0, "integrations": 1, "failed_integrations": ["example"]},
        )

    def test_summary_lists_failed_homeassistant_integrations(self):
        report = self.report(results={"prepare": "passed", "ptests": "passed", "image": "passed"})
        report["ptest_results"]["python3-homeassistant"] = {
            "status": "passed",
            "integrations": {
                "status": "failed",
                "exitcode": 1,
                "failed_integrations": ["zha", "mqtt", "zha"],
            },
        }

        summary = ci.validation_summary(report)

        self.assertIn("| Home Assistant component integration ptests | **FAILED** |", summary)
        self.assertIn("> **Failed Home Assistant integrations (2):** `mqtt`, `zha`", summary)

    def test_image_baseline_advances_independently_of_pending_ptests(self):
        report = self.report(
            enabled_ptests=["python3-one"],
            ptest_results={
                "python3-one": {"fingerprint": "current", "status": "failed"},
            },
        )
        summary_path = self.root / "step-summary.md"
        report_path = self.root / "ci-validation-report.md"
        for results in ({}, {"prepare": "passed", "image": "failed"}):
            report["results"] = results
            summary_path.write_text("")
            with patch.dict(
                os.environ,
                {
                    "GITHUB_STEP_SUMMARY": str(summary_path),
                    "CI_REPORT_PATH": str(report_path),
                },
            ):
                with self.assertRaisesRegex(RuntimeError, "image baseline unchanged"):
                    ci.finish(self.repo, self.state, report)
            self.assertEqual(report_path.read_text(), summary_path.read_text())
            self.assertIn("| `python3-one` | **FAILED** |", report_path.read_text())
            self.assertFalse(ci.baseline_path(self.state).exists())
        report["results"] = {"prepare": "passed", "ptests": "failed", "image": "passed"}
        report["results"]["integrations"] = "failed"
        report["ptest_results"]["python3-homeassistant"] = {"status": "passed"}
        with patch.dict(
            os.environ,
            {
                "GITHUB_STEP_SUMMARY": str(summary_path),
                "CI_REPORT_PATH": str(report_path),
            },
        ):
            ci.finish(self.repo, self.state, report)
        saved = json.loads(ci.baseline_path(self.state).read_text())
        self.assertEqual(saved["revision"], self.initial)
        self.assertEqual(saved["ptest_results"]["python3-one"]["status"], "failed")

    def test_summary_highlights_failed_dependency_and_full_image_ptests(self):
        report = self.report(
            results={
                "prepare": "passed",
                "ptests": "failed",
                "image": "failed",
            }
        )
        report["image_validation"] = {"status": "running"}
        report["ptest_results"] = {
            "python3-one": {"status": "passed"},
            "python3-two": {"status": "failed"},
            "python3-three": {"status": "pending"},
        }

        summary = ci.validation_summary(report)

        self.assertIn(
            "| `core-image-homeassistant-full` image and runtime tests | **FAILED** |",
            summary,
        )
        self.assertIn(
            "| Dependency ptests (`meta-homeassistant-image-ptest-*`) | **FAILED** (1 failed, 1 pending) |",
            summary,
        )
        self.assertIn("> **Failed dependency ptests (1):** `python3-two`", summary)
        self.assertIn("> **Dependency ptests without a result (1):** `python3-three`", summary)
        self.assertIn("| `python3-two` | **FAILED** |", summary)
        self.assertIn("| `python3-three` | **PENDING** |", summary)
        self.assertIn("| `python3-one` | PASSED |", summary)

    def test_changed_checkout_cannot_promote_image_baseline(self):
        report = self.report(
            results=dict.fromkeys(("prepare", "ptests", "image"), "passed"),
            enabled_ptests=["python3-one"],
            ptest_results={"python3-homeassistant": {"status": "passed"}},
        )
        self.commit("README.md", "changed after build")
        with self.assertRaisesRegex(RuntimeError, "Checkout changed"):
            ci.finish(self.repo, self.state, report)
        self.assertFalse(ci.baseline_path(self.state).exists())

    def test_image_runs_even_when_ptests_failed(self):
        ci.acquire(self.state, timeout=0)
        report = self.report(results={"prepare": "passed", "ptests": "failed"})
        ci.write_json(self.state / "run.json", report)
        with (
            patch.object(ci, "image_validation_fingerprint", return_value="a" * 64),
            patch.object(ci, "validate") as build,
        ):
            ci.execute("image", self.repo, self.state)
        self.assertEqual(build.call_args.args[2], ci.TARGET)
        saved = json.loads((self.state / "run.json").read_text())
        self.assertEqual(
            saved["results"], {"prepare": "passed", "ptests": "failed", "image": "passed"}
        )
        ci.release(self.state)

    def test_failed_build_is_recorded_before_execution(self):
        ci.acquire(self.state, timeout=0)
        ci.write_json(self.state / "run.json", self.report())
        with (
            patch.object(ci, "image_validation_fingerprint", return_value="a" * 64),
            patch.object(ci, "validate", side_effect=subprocess.CalledProcessError(7, "bitbake")),
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                ci.execute("image", self.repo, self.state)
        self.assertEqual(
            json.loads((self.state / "run.json").read_text())["results"]["image"], "failed"
        )
        self.assertFalse((self.state / "image-validation-cache").exists())
        ci.release(self.state)

    def test_full_image_requires_completed_runtime_tests_before_caching(self):
        ci.acquire(self.state, timeout=0)

        def finish_bitbake(command, **kwargs):
            if command[0] == "git":
                return REAL_RUN(command, **kwargs)
            if "-R" in command and outcome != "missing":
                directory = Path(command[command.index("-R") + 1]).parent
                logfile = directory / "log.do_testimage"
                summary = (
                    "OK - All required tests passed"
                    if outcome == "passed"
                    else "FAIL - Required tests failed"
                )
                logfile.write_text(f"{ci.TARGET} - {summary}\n")
                ci.write_json(
                    directory / f"{ci.TARGET}.passed.json",
                    {
                        "status": "passed",
                        "logfile": str(logfile),
                    },
                )
            return subprocess.CompletedProcess(command, 0)

        for index, outcome in enumerate(("missing", "failed", "passed")):
            with self.subTest(outcome=outcome):
                fingerprint = f"{index:064x}"
                report = self.report(results={"prepare": "passed"})
                ci.write_json(self.state / "run.json", report)
                with (
                    patch.object(ci, "image_validation_fingerprint", return_value=fingerprint),
                    patch.object(ci.subprocess, "run", side_effect=finish_bitbake),
                ):
                    if outcome == "passed":
                        ci.execute("image", self.repo, self.state)
                    else:
                        with self.assertRaisesRegex(
                            RuntimeError, "Full-image testimage did not pass"
                        ):
                            ci.execute("image", self.repo, self.state)
                cached = ci.image_validation_cache_path(self.state, report["scope"], fingerprint)
                self.assertEqual(cached.exists(), outcome == "passed")
                saved = json.loads((self.state / "run.json").read_text())
                self.assertEqual(
                    saved["results"]["image"], "passed" if outcome == "passed" else "failed"
                )
        ci.release(self.state)

    def test_successful_full_image_validation_is_reused_for_matching_inputs(self):
        ci.acquire(self.state, timeout=0)
        fingerprint = "a" * 64
        report = self.report(results={"prepare": "passed"})
        ci.write_json(self.state / "run.json", report)
        with (
            patch.object(ci, "image_validation_fingerprint", return_value=fingerprint),
            patch.object(ci, "validate") as build,
        ):
            ci.execute("image", self.repo, self.state)
            build.assert_called_once_with(
                self.repo,
                self.state / "bitbake-builds" / ci.CONFIGURATION,
                ci.TARGET,
            )
            cache = ci.image_validation_cache_path(self.state, report["scope"], fingerprint)
            self.assertEqual(json.loads(cache.read_text())["status"], "passed")

            next_report = self.report(results={"prepare": "passed"})
            ci.write_json(self.state / "run.json", next_report)
            build.reset_mock()
            ci.execute("image", self.repo, self.state)
            build.assert_not_called()
            reused = json.loads((self.state / "run.json").read_text())
            self.assertEqual(reused["image_validation"]["status"], "reused")
            self.assertEqual(reused["image_validation"]["validated_revision"], self.initial)

            changed_report = self.report(results={"prepare": "passed"})
            ci.write_json(self.state / "run.json", changed_report)
            build.reset_mock()
            with patch.object(ci, "image_validation_fingerprint", return_value="b" * 64):
                ci.execute("image", self.repo, self.state)
            build.assert_called_once()
        saved = json.loads((self.state / "run.json").read_text())
        self.assertEqual(saved["results"]["image"], "passed")
        self.assertEqual(saved["image_validation"]["status"], "built")
        ci.release(self.state)

    def test_homeassistant_suites_share_one_batch_and_cache(self):
        with patch.object(ci, "get_variable", return_value="python3-homeassistant"):
            report = self.report(ptest_results={})
            ci.ptests(self.repo, self.root, self.state, report)
            self.batch.assert_called_once()
            self.assertEqual(self.batch.call_args.args[2], [ci.HOMEASSISTANT_PTEST_TARGET])
            self.assertEqual(
                report["ptest_results"]["python3-homeassistant"]["integrations"],
                {"status": "passed", "exitcode": 0},
            )
            self.assertIn("same QEMU session as Core", ci.validation_summary(report))

            reused = self.report(ptest_results={})
            ci.ptests(self.repo, self.root, self.state, reused)
            self.batch.assert_called_once()
            self.assertEqual(reused["reused_ptests"], ["python3-homeassistant"])
            self.assertIn("reused with Core", ci.validation_summary(reused))

            self.signature_inputs[ci.HOMEASSISTANT_PTEST_TARGET] = "changed"
            self.homeassistant_suites["integrations"] = 1
            for attempt in range(2):
                report = self.report(ptest_results={})
                ci.ptests(self.repo, self.root, self.state, report)
                self.assertEqual(self.batch.call_count, 2 + attempt)
                result = report["ptest_results"]["python3-homeassistant"]
                self.assertEqual(result["status"], "passed")
                self.assertEqual(result["integrations"], {"status": "failed", "exitcode": 1})
                self.assertIn(
                    "| Home Assistant component integration ptests | **FAILED** |",
                    ci.validation_summary(report),
                )

    def test_homeassistant_requires_a_structured_core_success(self):
        for suites in (None, {}, {"integrations": 0}, {"core": 1, "integrations": 0}):
            with self.subTest(suites=suites):
                self.homeassistant_suites = suites
                report = self.report(ptest_results={})
                with patch.object(ci, "get_variable", return_value="python3-homeassistant"):
                    with self.assertRaisesRegex(RuntimeError, "python3-homeassistant"):
                        ci.ptests(self.repo, self.root, self.state, report)
                self.assertNotEqual(
                    report["ptest_results"]["python3-homeassistant"]["status"], "passed"
                )
        self.homeassistant_suites = {"core": "0", "integrations": 0}
        with patch.object(ci, "get_variable", return_value="python3-homeassistant"):
            with self.assertRaisesRegex(RuntimeError, "Invalid Home Assistant suite exit statuses"):
                ci.ptests(self.repo, self.root, self.state, self.report(ptest_results={}))

    def test_core_failure_blocks_baseline_but_component_failure_does_not(self):
        report = self.report(
            results={
                "prepare": "passed",
                "ptests": "failed",
                "image": "passed",
            },
            enabled_ptests=["python3-homeassistant"],
            ptest_results={
                "python3-homeassistant": {
                    "status": "failed",
                    "integrations": {"status": "failed", "exitcode": 1},
                }
            },
        )
        for status in ("failed", "pending"):
            with self.subTest(core=status):
                report["ptest_results"]["python3-homeassistant"]["status"] = status
                with self.assertRaisesRegex(RuntimeError, "Required Core ptests did not pass"):
                    ci.finish(self.repo, self.state, report)
        report["ptest_results"] = {}
        with self.assertRaisesRegex(RuntimeError, "Required Core ptests did not pass"):
            ci.finish(self.repo, self.state, report)
        self.assertFalse(ci.baseline_path(self.state).exists())
        report["ptest_results"] = {
            "python3-homeassistant": {
                "status": "passed",
                "integrations": {"status": "failed", "exitcode": 1},
            }
        }
        ci.finish(self.repo, self.state, report)
        self.assertTrue(ci.baseline_path(self.state).exists())

    def test_ptest_warning_summary_preserves_other_options(self):
        layer = Path(__file__).resolve().parents[3]
        common = layer / "recipes-homeassistant/homeassistant/python3-homeassistant/ptest-common.sh"
        result = REAL_RUN(
            ["sh", "-c", '. "$1"; printf "%s" "$PYTEST_ADDOPTS"', "sh", common.as_posix()],
            capture_output=True,
            text=True,
            env={**os.environ, "PYTEST_ADDOPTS": "-x"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        options = shlex.split(result.stdout)
        self.assertEqual(
            options, ["-p", "pytest_homeassistant.bootstrap", "--disable-warnings", "-x"]
        )

        warning_test = self.root / "test_warning.py"
        warning_test.write_text(
            'import warnings\n\ndef test_warning():\n    warnings.warn("example", UserWarning)\n',
            newline="\n",
        )
        command = [sys.executable, "-m", "pytest", "-c", "/dev/null", options[2], str(warning_test)]
        environment = {**os.environ, "PYTEST_ADDOPTS": ""}
        result = REAL_RUN(command, capture_output=True, text=True, env=environment)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("warnings summary", result.stdout)
        result = REAL_RUN(
            [*command, "-W", "error::UserWarning"],
            capture_output=True,
            text=True,
            env=environment,
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("UserWarning: example", result.stdout)

    def test_installed_suite_entrypoints_preserve_combined_behavior(self):
        layer = Path(__file__).resolve().parents[3]
        metadata = layer / "recipes-homeassistant/homeassistant/python3-homeassistant"
        (recipe_path,) = metadata.parent.glob("python3-homeassistant_*.bb")
        recipe = recipe_path.read_text()
        unpack = self.root / "unpack"
        unpack.mkdir()
        sources = recipe.split('SRC_URI = "', 1)[1].split('"\n', 1)[0]
        for name in re.findall(r'file://([^\\\s"]+)', sources):
            (unpack / name).write_text((metadata / name).read_text(), newline="\n")
        data = {
            "DISTRO_FEATURES": "ptest",
            "PACKAGECONFIG": "integration-tests",
            "UNPACKDIR": unpack.as_posix(),
            "COMPONENT_TEST_PACKAGES": "python3-homeassistant-bluetooth python3-homeassistant-mqtt",
            "PN": "python3-homeassistant",
        }
        source = (metadata / "integrations-tests.inc").read_text()
        body = source.split("python do_addptest () {", 1)[1].rsplit("}", 1)[0]
        namespace = {
            "d": SimpleNamespace(getVar=data.get),
            "os": os,
            "bb": SimpleNamespace(
                utils=SimpleNamespace(
                    contains=lambda variable, item, yes, no, d: (
                        yes if item in d.getVar(variable).split() else no
                    )
                )
            ),
        }
        exec(
            compile(
                "def do_addptest():\n" + textwrap.indent(textwrap.dedent(body), "    "),
                str(metadata / "integrations-tests.inc"),
                "exec",
            ),
            namespace,
        )
        source = self.root / "source"
        for directory in (
            "tests",
            "script",
            "mypy_plugins",
            "packages/pylint-home-assistant",
            "packages/pytest-homeassistant/pytest_homeassistant",
            "packages/hassfest/hassfest",
        ):
            (source / directory).mkdir(parents=True)
        (source / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", newline="\n")
        interpreter = self.root / "venv/bin/python3"
        interpreter.parent.mkdir(parents=True)
        interpreter.write_text(
            """#!/bin/sh
set -e
case "$PYTEST_ADDOPTS" in
    "-p pytest_homeassistant.bootstrap"*) ;;
    *) exit 2 ;;
esac
case "$PYTHONPATH" in
    "$PWD"|"$PWD":*) ;;
    *) exit 2 ;;
esac
printf '%s\\n' "$*" >> "$TEST_COMMAND_LOG"
case "$*" in
    *--ignore=tests/components/*) exit "$CORE_STATUS" ;;
    *) exit "$COMPONENT_STATUS" ;;
esac
""",
            newline="\n",
        )
        interpreter.chmod(0o755)
        install_body = recipe.split("do_install_ptest() {", 1)[1].rsplit("}", 1)[0]
        for enabled, runner, core, components, expected, calls in (
            (True, "run-ptest-core", "0", "1", 0, 1),
            (True, "run-ptest-core", "1", "0", 1, 1),
            (True, "run-ptest-integrations", "1", "0", 0, 2),
            (True, "run-ptest-integrations", "0", "1", 1, 2),
            (True, "run-ptest", "0", "0", 0, 3),
            (True, "run-ptest", "0", "1", 1, 3),
            (True, "run-ptest", "1", "0", 1, 1),
            (False, "run-ptest", "0", "1", 0, 1),
        ):
            with self.subTest(enabled=enabled, runner=runner, core=core, components=components):
                data["PACKAGECONFIG"] = "integration-tests" if enabled else ""
                namespace["do_addptest"]()
                for path in unpack.glob("run-ptest*"):
                    path.write_text(path.read_text(), newline="\n")
                staging = self.root / f"installed-{enabled}"
                destination = staging / "usr/lib/python3-homeassistant/ptest"
                destination.mkdir(parents=True, exist_ok=True)
                combined = destination / "run-ptest"
                combined.write_text((unpack / "run-ptest").read_text(), newline="\n")
                combined.chmod(0o755)
                commands = self.root / "commands.log"
                commands.unlink(missing_ok=True)
                environment = {
                    **os.environ,
                    "CORE_STATUS": core,
                    "COMPONENT_STATUS": components,
                    "TEST_COMMAND_LOG": commands.as_posix(),
                    "S": source.as_posix(),
                    "D": staging.as_posix(),
                    "UNPACKDIR": unpack.as_posix(),
                    "PTEST_PATH": "/usr/lib/python3-homeassistant/ptest",
                    "HOMEASSISTANT_VENV": interpreter.parent.parent.as_posix(),
                }
                installation = re.sub(
                    r"\$\{@(.+?)\}",
                    lambda match: str(eval(match.group(1), namespace)),
                    install_body,
                )
                installed = REAL_RUN(
                    ["sh"], input=installation.encode(), capture_output=True, env=environment
                )
                self.assertEqual(installed.returncode, 0, installed.stderr)
                self.assertEqual((destination / "run-ptest-integrations").is_file(), enabled)
                result = REAL_RUN(
                    ["sh", (destination / runner).as_posix()],
                    capture_output=True,
                    cwd=self.root,
                    env=environment,
                )
                self.assertEqual(result.returncode, expected, result.stderr)
                executed = commands.read_text().splitlines() if commands.is_file() else []
                self.assertEqual(len(executed), calls)
                if runner == "run-ptest-integrations":
                    self.assertTrue(all("--ignore" not in command for command in executed))

    def test_runtime_runs_both_suites_once_and_only_requires_core(self):
        path = Path(__file__).resolve().parents[3] / "lib/oeqa/runtime/cases/homeassistant.py"
        tree = ast.parse(path.read_text())
        definition = next(node for node in tree.body if isinstance(node, ast.ClassDef))
        namespace = {
            "OERuntimeTestCase": unittest.TestCase,
            "OETestDepends": lambda dependencies: lambda function: function,
            "shlex": shlex,
            "re": re,
            "json": json,
            "Path": Path,
        }
        exec(compile(ast.Module(body=[definition], type_ignores=[]), str(path), "exec"), namespace)
        for core, components in ((0, 0), (0, 1), (1, 0), (1, 1), (0, 255)):
            with self.subTest(core=core, components=components):
                case = namespace["HomeAssistantPtest"]()
                case.td = {
                    "libdir": "/usr/lib64",
                    "PTEST_RUNNER_TIMEOUT": "900",
                    "TEST_LOG_DIR": str(self.root),
                }
                warnings = []
                case.logger = SimpleNamespace(info=lambda *args: None, warning=warnings.append)
                commands = []

                def run(command, timeout, ignore_ssh_fails):
                    commands.append((command, timeout, ignore_ssh_fails))
                    if command.endswith("./run-ptest-integrations") and components:
                        output = "FAIL: tests/components/example/test_example.py::test_failure"
                    else:
                        output = "output"
                    return (core if command.endswith("./run-ptest-core") else components, output)

                case.target = SimpleNamespace(run=run)
                if core:
                    with self.assertRaisesRegex(AssertionError, "Core ptests failed"):
                        case.test_suites()
                else:
                    case.test_suites()
                self.assertEqual(
                    commands,
                    [
                        (
                            "cd /usr/lib64/python3-homeassistant/ptest && ./run-ptest-core",
                            930,
                            True,
                        ),
                        (
                            "cd /usr/lib64/python3-homeassistant/ptest && ./run-ptest-integrations",
                            930,
                            True,
                        ),
                    ],
                )
                self.assertEqual(
                    json.loads((self.root / "homeassistant-suites.json").read_text()),
                    {
                        "core": core,
                        "integrations": components,
                        "failed_integrations": ["example"] if components else [],
                    },
                )
                self.assertEqual(bool(warnings), bool(components))

    def test_prepare_initializes_then_updates_shared_wrapper(self):
        ci.acquire(self.state, timeout=0)
        directory = self.repo / "configurations"
        directory.mkdir()
        (directory / "homeassistant.conf.json").write_text(
            json.dumps(
                {
                    "sources": {},
                    "bitbake-setup": {
                        "configurations": [
                            {"name": ci.CONFIGURATION, "oe-fragments": ["machine/qemux86-64"]},
                        ]
                    },
                }
            )
        )
        setup = self.state / "bitbake-builds" / ci.CONFIGURATION
        baseline = self.baseline()
        ci.baseline_path(self.state).parent.mkdir()
        ci.write_json(ci.baseline_path(self.state), baseline)
        ptest_results = baseline["ptest_results"]
        (self.state / "ptest-cache").mkdir(exist_ok=True)
        ci.write_json(self.state / "ptest-cache/preserved.json", ptest_results)
        report = self.report()
        ci.write_json(self.state / "run.json", report)

        def initialize_or_update(command, **kwargs):
            if "init" in command:
                self.assertFalse(setup.exists())
                (setup / "build").mkdir(parents=True, exist_ok=True)
                (setup / "build/init-build-env").touch()
                (setup / "config").mkdir()
                (setup / "config/config-upstream.json").write_text("{}")
                ci.write_json(setup / "config/sources-fixed-revisions.json", {"sources": {}})
                (setup / "layers").mkdir(exist_ok=True)
            else:
                self.assertIn("update", command)
                self.assertIn("--update-bb-conf", command)
            return subprocess.CompletedProcess(command, 0)

        with patch.object(ci.subprocess, "run", side_effect=initialize_or_update) as command:
            self.assertEqual(ci.prepare(self.repo, self.state, self.root / "bootstrap"), setup)
            self.assertIn("init", command.call_args.args[0])
            self.assertNotIn("--rebase-conflicts-strategy", command.call_args.args[0])
            with patch.dict(os.environ, {"CI_REF": "refs/heads/another"}):
                self.assertEqual(ci.prepare(self.repo, self.state, self.root / "bootstrap"), setup)
            self.assertIn("update", command.call_args.args[0])
            self.assertEqual(
                command.call_args.args[0][-5:],
                [
                    "--setup-dir",
                    str(setup),
                    "--update-bb-conf",
                    "yes",
                    "--rebase-conflicts-strategy=backup",
                ],
            )
            (setup / "build/init-build-env").unlink()
            with self.assertRaisesRegex(RuntimeError, "wrapper is incomplete"):
                ci.prepare(self.repo, self.state, self.root / "bootstrap")
        config = json.loads((self.state / "configuration.conf.json").read_text())
        self.assertEqual(config["sources"]["meta-homeassistant"]["local"]["path"], str(self.repo))
        self.assertEqual(
            config["bitbake-setup"]["configurations"][0]["oe-fragments"],
            ["machine/qemux86-64", *ci.TEST_FRAGMENTS],
        )
        self.assertEqual(ci.TEST_FRAGMENTS, ("meta-homeassistant/enable-testing-base",))
        self.assertIn('INHERIT += "rm_work"', (setup.parent / "site.conf").read_text())
        self.assertIn('INHERIT:remove = "create-spdx"', (setup.parent / "site.conf").read_text())
        self.assertIn(
            'TEST_LOG_DIR = "${TOPDIR}/ci-test-logs/${PN}"',
            (setup.parent / "site.conf").read_text(),
        )
        self.assertEqual(json.loads(ci.baseline_path(self.state).read_text()), baseline)
        self.assertEqual(
            json.loads((self.state / "ptest-cache/preserved.json").read_text()), ptest_results
        )
        self.assertEqual(json.loads((self.state / "run.json").read_text()), report)

    def test_prepare_updates_existing_checkout_and_verifies_exact_pin(self):
        ci.acquire(self.state, timeout=0)
        directory = self.repo / "configurations"
        directory.mkdir()
        (directory / "homeassistant.conf.json").write_text(
            json.dumps(
                {
                    "sources": {
                        "dependency": {
                            "git-remote": {
                                "uri": str(self.repo),
                                "branch": "main",
                                "rev": self.initial,
                            }
                        }
                    },
                    "bitbake-setup": {
                        "configurations": [
                            {"name": ci.CONFIGURATION, "oe-fragments": []},
                        ]
                    },
                }
            )
        )
        newer = self.commit("fork-file", "fork changes")
        setup = self.state / "bitbake-builds" / ci.CONFIGURATION
        (setup / "build").mkdir(parents=True, exist_ok=True)
        (setup / "build/init-build-env").touch()
        (setup / "config").mkdir()
        (setup / "config/config-upstream.json").write_text("{}")
        layer = setup / "layers/dependency"
        layer.parent.mkdir()
        REAL_RUN(["git", "clone", "--quiet", str(self.repo), str(layer)], check=True)
        (layer / "untracked-work").write_text("obsolete work")
        (setup / "layers/meta-homeassistant").symlink_to(self.repo)
        (setup / "build/conf").mkdir()
        (setup / "build/conf/local.conf").write_text('MACHINE = "qemux86-64"\n')
        (setup / "build/conf/bblayers.conf").write_text(f'BBLAYERS = "{layer}"\n')
        resolved_path = setup / "config/sources-fixed-revisions.json"
        resolved = {
            "sources": {
                "dependency": {
                    "git-remote": {
                        "uri": str(self.repo),
                        "branch": "main",
                        "rev": newer,
                    }
                },
                "rolling-dependency": {"git-remote": {"rev": newer}},
            }
        }
        ci.write_json(resolved_path, resolved)

        def update(command, **kwargs):
            if command[0] == "git":
                return REAL_RUN(command, **kwargs)
            self.assertIn("update", command)
            self.assertIn(str(setup), command)
            REAL_RUN(
                ["git", "-C", str(layer), "checkout", "--quiet", "--detach", self.initial],
                check=True,
            )
            return subprocess.CompletedProcess(command, 0)

        with patch.object(ci.subprocess, "run", side_effect=update):
            ci.prepare(self.repo, self.state, self.root / "bootstrap")
        self.assertEqual(planner.git(layer, "rev-parse", "HEAD"), self.initial)
        self.assertTrue((layer / "untracked-work").is_file())
        self.assertEqual(
            json.loads(resolved_path.read_text())["sources"]["dependency"]["git-remote"]["rev"],
            self.initial,
        )
        self.assertEqual(
            PTEST_ENVIRONMENT(self.repo, setup, self.state, newer)["layers"]["dependency"][
                "revision"
            ],
            self.initial,
        )
        with patch.object(ci, "ptest_environment", side_effect=PTEST_ENVIRONMENT):
            ci.image_validation_fingerprint(self.repo, setup, self.state, newer)
        ci.write_json(resolved_path, resolved)
        with patch.object(ci.subprocess, "run", side_effect=update):
            ci.prepare(self.repo, self.state, self.root / "bootstrap")
        self.assertEqual(
            json.loads(resolved_path.read_text())["sources"]["dependency"]["git-remote"]["rev"],
            self.initial,
        )
        self.assertEqual(
            json.loads(resolved_path.read_text())["sources"]["rolling-dependency"],
            resolved["sources"]["rolling-dependency"],
        )

        REAL_RUN(["git", "-C", str(layer), "checkout", "--quiet", "--detach", newer], check=True)

        def wrong_checkout(command, **kwargs):
            if command[0] == "git":
                return REAL_RUN(command, **kwargs)
            self.assertIn("update", command)
            return subprocess.CompletedProcess(command, 0)

        with patch.object(ci.subprocess, "run", side_effect=wrong_checkout):
            ci.prepare(self.repo, self.state, self.root / "bootstrap")
        self.assertEqual(planner.git(layer, "rev-parse", "HEAD"), self.initial)
        self.assertEqual(planner.git(layer, "rev-parse", "main"), newer)
        self.assertTrue((layer / "untracked-work").is_file())

        config_path = directory / "homeassistant.conf.json"
        config = json.loads(config_path.read_text())
        config["sources"]["dependency"]["git-remote"]["rev"] = "f" * 40
        ci.write_json(config_path, config)
        verified_manifest = resolved_path.read_text()
        with patch.object(ci.subprocess, "run", side_effect=wrong_checkout):
            with self.assertRaises(subprocess.CalledProcessError):
                ci.prepare(self.repo, self.state, self.root / "bootstrap")
        self.assertEqual(planner.git(layer, "rev-parse", "HEAD"), self.initial)
        self.assertEqual(resolved_path.read_text(), verified_manifest)

        config["sources"]["dependency"]["git-remote"]["rev"] = self.initial
        ci.write_json(config_path, config)
        planner.git(layer, "checkout", "--detach", newer)
        (layer / "fork-file").write_text("local edits")
        with patch.object(ci.subprocess, "run", side_effect=wrong_checkout):
            with self.assertRaises(subprocess.CalledProcessError):
                ci.prepare(self.repo, self.state, self.root / "bootstrap")
        self.assertEqual(planner.git(layer, "rev-parse", "HEAD"), newer)
        self.assertEqual((layer / "fork-file").read_text(), "local edits")

    def test_branch_round_trip_restores_origins_and_reuses_ptests(self):
        ci.acquire(self.state, timeout=0)
        directory = self.repo / "configurations"
        directory.mkdir()
        config = {
            "sources": {
                name: {
                    "git-remote": {
                        "uri": str(self.repo),
                        "branch": "main",
                        "rev": revision,
                    }
                }
                for name, revision in (("dependency", self.initial), ("rolling", "main"))
            },
            "bitbake-setup": {
                "configurations": [
                    {"name": ci.CONFIGURATION, "oe-fragments": []},
                ]
            },
        }
        setup = self.state / "bitbake-builds" / ci.CONFIGURATION
        (setup / "build/conf").mkdir(parents=True)
        (setup / "build/init-build-env").touch()
        (setup / "build/conf/local.conf").write_text('MACHINE = "qemux86-64"\n')
        (setup / "build/conf/bblayers.conf").write_text(f'BBLAYERS = "{setup}/layers"\n')
        (setup / "config").mkdir()
        (setup / "config/config-upstream.json").write_text("{}")
        ci.write_json(
            setup / "config/sources-fixed-revisions.json",
            {
                "sources": {
                    name: {"git-remote": {"rev": self.initial}} for name in config["sources"]
                },
            },
        )
        (setup / "layers").mkdir()
        for name in config["sources"]:
            REAL_RUN(
                ["git", "clone", "--quiet", str(self.repo), str(setup / "layers" / name)],
                check=True,
            )
        (setup / "layers/meta-homeassistant").symlink_to(self.repo)
        fork = self.root / "fork"
        REAL_RUN(["git", "clone", "--quiet", str(self.repo), str(fork)], check=True)

        def update(command, **kwargs):
            if command[0] == "git":
                return REAL_RUN(command, **kwargs)
            self.assertIn("update", command)
            return subprocess.CompletedProcess(command, 0)

        environments = []
        with (
            patch.object(ci.subprocess, "run", side_effect=update),
            patch.object(ci, "ptest_environment", side_effect=PTEST_ENVIRONMENT),
            patch.object(ci, "get_variable", return_value="python3-one"),
        ):
            for index, remote in enumerate((self.repo, fork, self.repo)):
                for name, source in config["sources"].items():
                    source["git-remote"]["uri"] = str(remote)
                    if index == 1:
                        planner.git(
                            setup / "layers" / name, "remote", "set-url", "origin", str(fork)
                        )
                ci.write_json(directory / "homeassistant.conf.json", config)
                ci.prepare(self.repo, self.state, self.root / "bootstrap")
                report = self.report(ptest_results={})
                ci.ptests(self.repo, setup, self.state, report)
                environments.append(report["ptest_environment"])
                if index == 2:
                    self.assertEqual(report["selected_ptests"], [])
        self.assertNotEqual(environments[0], environments[1])
        self.assertEqual(environments[0], environments[2])
        self.assertEqual(self.batch.call_count, 2)
        for name in config["sources"]:
            self.assertEqual(
                planner.git(setup / "layers" / name, "remote", "get-url", "origin"),
                str(self.repo),
            )

    def test_prepare_does_not_hide_failed_wrapper_recovery(self):
        ci.acquire(self.state, timeout=0)
        directory = self.repo / "configurations"
        directory.mkdir()
        ci.write_json(
            directory / "homeassistant.conf.json",
            {
                "sources": {},
                "bitbake-setup": {
                    "configurations": [
                        {"name": ci.CONFIGURATION, "oe-fragments": []},
                    ]
                },
            },
        )
        setup = self.state / "bitbake-builds" / ci.CONFIGURATION
        (setup / "build").mkdir(parents=True)
        (setup / "build/init-build-env").touch()
        (setup / "config").mkdir()
        (setup / "config/config-upstream.json").write_text("{}")
        failure = subprocess.CalledProcessError(1, "bitbake-setup")
        with patch.object(ci.subprocess, "run", side_effect=failure) as command:
            with self.assertRaises(subprocess.CalledProcessError) as raised:
                ci.prepare(self.repo, self.state, self.root / "bootstrap")
        self.assertIs(raised.exception, failure)
        command.assert_called_once()
        self.assertIn("--rebase-conflicts-strategy=backup", command.call_args.args[0])
        self.assertTrue(command.call_args.kwargs["check"])

    def test_build_preserves_arguments_and_streams_output(self):
        setup = self.root / "wrapper with spaces"
        (setup / "build").mkdir(parents=True)
        (setup / "build/init-build-env").write_text(
            "set -- replaced ignored\n" + self.bitbake_testimage_stub(self.root / "build-commands")
        )
        ci.validate(self.repo, setup, ci.TARGET)
        with patch.object(ci.subprocess, "run", wraps=REAL_RUN) as run:
            ci.validate(self.repo, setup, ci.TARGET)
        self.assertTrue(run.call_args.kwargs["check"])
        self.assertNotIn("stdout", run.call_args.kwargs)
        self.assertNotIn("-k", run.call_args.args[0])

    def test_variable_query_excludes_environment_banner(self):
        setup = self.root / "wrapper"
        (setup / "build").mkdir(parents=True)
        (setup / "build/init-build-env").write_text(
            'echo "Build environment ready"\n'
            "set -- replaced\n"
            'bitbake-getvar() { printf "python3-one python3-two\\n"; }\n'
        )
        self.assertEqual(
            ci.get_variable(
                self.repo, setup, "meta-homeassistant-image-ptest", "PTESTS_META_HOMEASSISTANT"
            ),
            "python3-one python3-two",
        )

    def test_failed_variable_query_reports_captured_bitbake_error(self):
        setup = self.root / "wrapper"
        (setup / "build").mkdir(parents=True)
        (setup / "build/init-build-env").write_text(
            'bitbake-getvar() { echo "ERROR: Unable to parse recipe"; return 7; }\n'
        )
        stderr = io.StringIO()

        def query(*args):
            ci.get_variable(
                self.repo, setup, "meta-homeassistant-image-ptest", "PTESTS_META_HOMEASSISTANT"
            )

        with (
            patch.object(ci, "execute", side_effect=query),
            patch.object(
                sys, "argv", ["ci-validate.py", "ptests", "--state-root", str(self.state)]
            ),
            contextlib.redirect_stderr(stderr),
        ):
            with self.assertRaises(SystemExit) as error:
                ci.main()
        self.assertEqual(error.exception.code, 1)
        self.assertIn("ERROR: Unable to parse recipe", stderr.getvalue())
        self.assertIn("CI ptests failed:", stderr.getvalue())

    def test_pipeline_and_new_branch_reuse_the_same_build_without_retesting(self):
        setup = self.state / "bitbake-builds" / ci.CONFIGURATION
        (setup / "build").mkdir(parents=True)
        commands = self.root / "build-commands"

        def initialize_wrapper(repo, state, bootstrap):
            (setup / "build").mkdir(parents=True, exist_ok=True)
            (setup / "build/init-build-env").write_text(
                "set -- changed-by-wrapper\n"
                'bitbake-getvar() { printf "python3-homeassistant python3-one python3-two\\n"; }\n'
                + self.bitbake_testimage_stub(commands)
            )
            return setup

        def clone_only(command, **kwargs):
            if command[:2] == ["git", "clone"]:
                return subprocess.CompletedProcess(command, 0)
            return REAL_RUN(command, **kwargs)

        for ref in ("refs/heads/main", "refs/heads/new-branch"):
            with patch.dict(os.environ, {"CI_REF": ref}):
                ci.execute("acquire", self.repo, self.state)
                try:
                    ci.execute("plan", self.repo, self.state)
                    with (
                        patch.object(ci, "prepare", side_effect=initialize_wrapper),
                        patch.object(ci.subprocess, "run", side_effect=clone_only),
                    ):
                        ci.execute("prepare", self.repo, self.state)
                    ci.execute("ptests", self.repo, self.state)
                    ci.execute("image", self.repo, self.state)
                    ci.execute("finish", self.repo, self.state)
                finally:
                    ci.execute("release", self.repo, self.state)
                self.assertTrue(ci.baseline_path(self.state).is_file())
        self.assertEqual(
            commands.read_text().splitlines(),
            [
                ci.TARGET,
            ],
        )
        self.batch.assert_called_once()
        self.assertEqual(len(list((self.state / "baselines").glob("*.json"))), 2)
        self.assertFalse((self.state / "build.lock").exists())

    def test_workflow_independent_required_steps_and_unconditional_release(self):
        workflow = (
            Path(__file__).resolve().parents[3] / ".gitea/workflows/build-HA.yaml"
        ).read_text()
        for stage in (
            "acquire",
            "plan",
            "prepare",
            "ptests",
            "image",
            "finish",
            "release",
        ):
            self.assertIn(f"ha-ci-validate {stage} ", workflow)
        self.assertNotIn("ha-ci-validate cleanup ", workflow)
        self.assertNotIn("ha-ci-validate integration-ptests ", workflow)
        self.assertIn("!cancelled() && steps.prepare.outcome == 'success'", workflow)
        self.assertIn("- name: Release shared build\n        if: always()", workflow)
        self.assertIn("uses: actions/upload-artifact@v4", workflow)
        self.assertIn("path: ${{ env.CI_REPORT_PATH }}", workflow)
        self.assertIn("steps.plan.outcome == 'success'", workflow)


@unittest.skipUnless(os.environ.get("HA_CI_BITBAKE"), "Set HA_CI_BITBAKE to test real signatures")
class BitBakeSignatureTests(unittest.TestCase):
    def test_dependency_changes_propagate_without_executing_tasks(self):
        repo = Path(__file__).resolve().parents[3]
        bitbake = Path(os.environ["HA_CI_BITBAKE"]).resolve()
        with tempfile.TemporaryDirectory(prefix="ha-ci-bitbake-test-") as temporary:
            setup = Path(temporary)
            build = setup / "build"
            (build / "conf").mkdir(parents=True)
            (build / "classes").mkdir()
            recipes = build / "recipes"
            recipes.mkdir()
            (build / "init-build-env").write_text(
                f"export BBPATH={shlex.quote(str(build) + ':' + str(repo))}\n"
                f'export PATH={shlex.quote(str(bitbake.parent))}:"$PATH"\n'
                f"cd {shlex.quote(str(build))}\n"
            )
            (build / "conf/bitbake.conf").write_text(
                textwrap.dedent("""\
                BBFILES = "${TOPDIR}/recipes/*.bb"
                CACHE = "${TOPDIR}/cache"
                TMPDIR = "${TOPDIR}/tmp"
                STAMP = "${TMPDIR}/stamps/${PN}"
                T = "${TMPDIR}/work/${PN}/temp"
                PN = "${@bb.parse.vars_from_file(d.getVar('FILE', False), d)[0]}"
                OVERRIDES = "pn-${PN}"
                PF = "${PN}"
                PROVIDES = "${PN}"
                PACKAGES = "${PN}"
                THISDIR = "${@os.path.dirname(d.getVar('FILE'))}"
                BB_SIGNATURE_HANDLER = "basichash"
                BB_NUMBER_THREADS = "1"
                BB_NUMBER_PARSE_THREADS = "1"
                BB_BASEHASH_IGNORE_VARS = "TOPDIR TMPDIR FILE BB_CURRENTTASK"
                export PATH
                """)
            )
            (build / "classes/base.bbclass").write_text(
                textwrap.dedent("""\
                python do_package() {
                    bb.fatal("Signature scans must not execute tasks: " + d.getVar("VALUE"))
                }
                do_package[deptask] = "do_package"
                do_package[rdeptask] = "do_package"
                addtask package
                python do_image_complete() {
                    bb.fatal("Signature scans must not build images")
                }
                do_image_complete[rdeptask] = "do_package"
                addtask image_complete
                python do_testimage() {
                    bb.fatal("Signature scans must not run tests: " +
                             str(d.getVar("TEST_POLICY")) + str(d.getVar("TEST_SUITES")))
                }
                do_testimage[nostamp] = "1"
                addtask testimage after do_image_complete
                """)
            )
            (recipes / "a.inc").write_text('VALUE = "original"\n')
            (recipes / "source.patch").write_text("original patch\n")
            (recipes / "a.bb").write_text(
                'require a.inc\ndo_package[file-checksums] = "${THISDIR}/source.patch:True"\n'
            )
            (recipes / "b.bb").write_text('RDEPENDS:${PN} = "a"\n')
            (recipes / "c.bb").write_text('VALUE = "unrelated"\n')
            (recipes / "image-b.bb").write_text('RDEPENDS:${PN} = "b"\n')
            (recipes / "image-c.bb").write_text('RDEPENDS:${PN} = "c"\n')
            (recipes / f"{ci.TARGET}.bb").write_text('RDEPENDS:${PN} = "b c"\n')
            targets = ["image-b", "image-c", ci.TARGET]

            first = IMAGE_SIGNATURES(repo, setup, targets)
            self.assertEqual(IMAGE_SIGNATURES(repo, setup, targets), first)
            for path, content in (
                ("a.inc", 'VALUE = "changed"\n'),
                ("source.patch", "changed patch\n"),
                ("b.bb", 'RDEPENDS:${PN} = "c"\n'),
                ("b.bb", 'DEPENDS = "a"\nRDEPENDS:${PN} = "c"\n'),
            ):
                with self.subTest(path=path):
                    (recipes / path).write_text(content)
                    changed = IMAGE_SIGNATURES(repo, setup, targets)
                    self.assertNotEqual(changed["image-b"], first["image-b"])
                    self.assertNotEqual(changed[ci.TARGET], first[ci.TARGET])
                    self.assertEqual(changed["image-c"], first["image-c"])
                    first = changed
            (recipes / "image-c.bb").write_text(
                'RDEPENDS:${PN} = "c"\nTEST_POLICY = "new runtime checks"\n'
            )
            changed = IMAGE_SIGNATURES(repo, setup, targets)
            self.assertNotEqual(changed["image-c"], first["image-c"])
            self.assertEqual(changed["image-b"], first["image-b"])

            with (build / "conf/bitbake.conf").open("a") as stream:
                stream.write('TEST_SUITES = "ssh ptest"\n' + ci.HOMEASSISTANT_PTEST_CONFIGURATION)
            (recipes / f"{ci.HOMEASSISTANT_PTEST_TARGET}.bb").write_text('RDEPENDS:${PN} = "b"\n')
            runtime = build / "lib/oeqa/runtime/cases/homeassistant.py"
            runtime.parent.mkdir(parents=True)
            runtime.write_text("original runtime case\n")
            exported = []
            suite_values = []

            def capture_signatures(command, **kwargs):
                result = REAL_RUN(command, **kwargs)
                configuration = command[command.index("-R") + 1]
                config = Path(configuration).read_text()
                output = json.loads(
                    next(
                        line.split(" = ", 1)[1]
                        for line in config.splitlines()
                        if line.startswith("HA_CI_SIGNATURE_OUTPUT = ")
                    )
                )
                exported.append(json.loads(Path(output).read_text()))
                resolved = REAL_RUN(
                    ci.build_command(
                        setup,
                        ["bitbake", "-e", "-R", configuration, ci.HOMEASSISTANT_PTEST_TARGET],
                    ),
                    cwd=repo,
                    check=True,
                    text=True,
                    capture_output=True,
                )
                suite_values.append(
                    json.loads(
                        next(
                            line.split("=", 1)[1]
                            for line in resolved.stdout.splitlines()
                            if line.startswith("TEST_SUITES=")
                        )
                    ).split()
                )
                return result

            with patch.object(ci.subprocess, "run", side_effect=capture_signatures):
                combined = IMAGE_SIGNATURES(repo, setup, [ci.HOMEASSISTANT_PTEST_TARGET, ci.TARGET])
                runtime.write_text("changed runtime case\n")
                changed = IMAGE_SIGNATURES(repo, setup, [ci.HOMEASSISTANT_PTEST_TARGET, ci.TARGET])
            self.assertNotEqual(
                combined[ci.HOMEASSISTANT_PTEST_TARGET], changed[ci.HOMEASSISTANT_PTEST_TARGET]
            )
            self.assertEqual(combined[ci.TARGET], changed[ci.TARGET])
            self.assertEqual(
                exported[0][ci.HOMEASSISTANT_PTEST_TARGET]["dependencies"],
                exported[1][ci.HOMEASSISTANT_PTEST_TARGET]["dependencies"],
            )
            self.assertEqual(
                suite_values,
                [
                    ["ssh", "homeassistant.HomeAssistantPtest.test_suites"],
                    ["ssh", "homeassistant.HomeAssistantPtest.test_suites"],
                ],
            )


if __name__ == "__main__":
    unittest.main()
