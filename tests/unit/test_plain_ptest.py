"""Tests for the plain ptest helper."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

LAYER_ROOT = Path(__file__).resolve().parents[2]
PTEST_HELPER = LAYER_ROOT / "tests/image/test-pytest-plain.sh"


class PlainPtestSshPortTests(unittest.TestCase):
    def test_uses_runqemu_forwarded_ssh_port(self):
        self.run_plain_ptest(
            ["--target", "test-image", "--package", "python3-homeassistant"],
            "test-image",
        )

    def test_defaults_to_package_ptest_image(self):
        for package in ("python3-homeassistant", "python3-androidtvremote2"):
            with self.subTest(package=package):
                self.run_plain_ptest(
                    ["--package", package],
                    f"meta-homeassistant-image-ptest-{package}",
                )

    def test_accepts_explicit_ptest_directory(self):
        self.run_plain_ptest(
            ["--target", "custom-image", "--ptest-dir", "/usr/lib/custom/ptest"],
            "custom-image",
        )

    def test_runs_selected_integrations_after_core(self):
        self.run_plain_ptest(
            ["--package", "python3-homeassistant", "--include-integrations"],
            "meta-homeassistant-image-ptest-python3-homeassistant",
            expected_runners=["core", "integrations"],
        )

    def test_missing_integration_runner_fails(self):
        self.run_plain_ptest(
            ["--package", "python3-homeassistant", "--include-integrations"],
            "meta-homeassistant-image-ptest-python3-homeassistant",
            integration_runner=None,
            expected_error="run-ptest-integrations not found",
            expected_status=1,
        )

    def test_integration_failure_fails_the_helper(self):
        self.run_plain_ptest(
            ["--package", "python3-homeassistant", "--include-integrations"],
            "meta-homeassistant-image-ptest-python3-homeassistant",
            integration_runner="exit 1",
            expected_runners=["core", "integrations"],
            expected_status=1,
        )

    def test_ptest_directory_requires_target(self):
        result = subprocess.run(
            [
                "bash",
                str(PTEST_HELPER),
                "--wrapper",
                "test-wrapper",
                "--ptest-dir",
                "/usr/lib/custom/ptest",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--target is required with --ptest-dir", result.stderr)

    def run_plain_ptest(
        self,
        selection: list[str],
        expected_target: str,
        *,
        integration_runner: str | None = "",
        expected_runners: list[str] | None = None,
        expected_error: str = "",
        expected_status: int = 0,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            setup = root / "setup"
            build_dir = setup / "build"
            (build_dir / "tmp/deploy/images/qemux86-64").mkdir(parents=True)
            init_script = build_dir / "init-build-env"
            init_script.write_text(f'BUILDDIR="{build_dir}"\nMACHINE="qemux86-64"\n')

            mock_bin = root / "bin"
            mock_bin.mkdir()
            guest_ptest_dir = root / "guest-ptest"
            guest_ptest_dir.mkdir()
            (guest_ptest_dir / "run-ptest-core").write_text(
                'printf "core %s\\n" --automake\n', encoding="utf-8"
            )
            if integration_runner is not None:
                (guest_ptest_dir / "run-ptest-integrations").write_text(
                    f'printf "integrations %s\\n" --automake\n{integration_runner}\n',
                    encoding="utf-8",
                )
            runqemu = mock_bin / "runqemu"
            runqemu.write_text(
                "#!/bin/sh\n"
                'printf "%s\\n" "$@" >"$RUNQEMU_CALL_LOG"\n'
                'echo "runqemu - INFO - Port forward: '
                'hostfwd=tcp:127.0.0.1:2223-:22"\n'
                "exec sleep 30\n"
            )
            ssh = mock_bin / "ssh"
            ssh.write_text(
                "#!/bin/sh\n"
                'printf "%s\\n" "$*" >>"$SSH_CALL_LOG"\n'
                'arguments="$*"\n'
                'port=""\n'
                'while [ "$#" -gt 0 ]; do\n'
                '  last="$1"\n'
                '  if [ "$1" = "-p" ]; then port="$2"; shift 2; else shift; fi\n'
                "done\n"
                'if [ "$port" = "2223" ]; then\n'
                '  case "$arguments" in\n'
                '    *"echo ok"*) echo ok; exit 0 ;;\n'
                '    *) exec bash -s -- "$GUEST_PTEST_DIR" "$last" ;;\n'
                "  esac\n"
                "fi\n"
                "exit 1\n"
            )
            runqemu.chmod(0o755)
            ssh.chmod(0o755)
            ssh_call_log = root / "ssh-calls.log"
            env = {
                **os.environ,
                "PATH": f"{mock_bin}{os.pathsep}{os.environ['PATH']}",
                "SSH_CALL_LOG": str(ssh_call_log),
                "RUNQEMU_CALL_LOG": str(root / "runqemu-calls.log"),
                "GUEST_PTEST_DIR": str(guest_ptest_dir),
            }

            result = subprocess.run(
                [
                    "bash",
                    str(PTEST_HELPER),
                    "--wrapper",
                    "test-wrapper",
                    *selection,
                    "--setup-dir",
                    str(setup),
                    "--log-dir",
                    str(root / "logs"),
                ],
                check=False,
                capture_output=True,
                text=True,
                env=env,
                timeout=15,
            )
            ssh_calls = ssh_call_log.read_text(encoding="utf-8")
            runqemu_calls = (root / "runqemu-calls.log").read_text(encoding="utf-8")

        self.assertEqual(result.returncode, expected_status, result.stdout + result.stderr)
        self.assertEqual(runqemu_calls.splitlines()[0], expected_target)
        self.assertIn("using it instead of 2222", result.stdout)
        self.assertIn("-p 2223", ssh_calls)
        self.assertIn(expected_error, result.stderr)
        for runner in expected_runners or ([] if expected_error else ["core"]):
            self.assertIn(f"{runner} \n", result.stdout)
        if expected_runners == ["core", "integrations"]:
            self.assertLess(result.stdout.index("core \n"), result.stdout.index("integrations \n"))
        if expected_runners is None:
            self.assertNotIn("integrations \n", result.stdout)
        self.assertNotIn("--automake", result.stdout)


if __name__ == "__main__":
    unittest.main()
