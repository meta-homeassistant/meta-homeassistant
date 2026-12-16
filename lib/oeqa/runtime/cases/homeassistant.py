"""Run Core and component ptests together in one booted Home Assistant image."""

import json
import shlex
from pathlib import Path

from oeqa.core.decorator.depends import OETestDepends
from oeqa.runtime.case import OERuntimeTestCase


class HomeAssistantPtest(OERuntimeTestCase):
    def _run_suite(self, suite):
        directory = self.td["libdir"] + "/python3-homeassistant/ptest"
        runner = shlex.quote(f"./run-ptest-{suite}")
        command = f"cd {shlex.quote(directory)} && {runner}"
        status, output = self.target.run(
            command,
            timeout=int(self.td.get("PTEST_RUNNER_TIMEOUT", "450")) + 30,
            ignore_ssh_fails=True,
        )
        self.logger.info("Home Assistant %s ptests (exit %s):\n%s", suite, status, output)
        return status

    @OETestDepends(["ssh.SSHTest.test_ssh"])
    def test_suites(self):
        """Record both suites in one guest session; only Core is required."""
        results = {}
        path = Path(self.td["TEST_LOG_DIR"]) / "homeassistant-suites.json"
        for suite in ("core", "integrations"):
            results[suite] = self._run_suite(suite)
            path.write_text(json.dumps(results) + "\n")

        if results["integrations"]:
            self.logger.warning("Home Assistant integration ptests failed (advisory)")
        self.assertEqual(results["core"], 0, "Home Assistant Core ptests failed; see suite output")
