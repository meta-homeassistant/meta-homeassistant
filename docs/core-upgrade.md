- **Upgrade Home Assistant Core** with the VS Code `Upgrade Home Assistant Release` task or `uv run --locked ha-upgrade`.
- Use an existing [build setup](build-setup.md), working network access, and `uv sync --locked` to install the tools.
- Pass an exact release tag, such as `2026.11.1`; use the same build directory throughout because devtool workspaces belong to that directory.
- Run from the layer checkout: `uv run --locked ha-upgrade --release 2026.11.1 --layer-dir "$PWD" --setup-dir "$PWD/bitbake-builds/homeassistant-x86" --wrapper homeassistant-x86 --target core-image-homeassistant-full`.
- Preflight resolves the release commit and checks the active wrapper, layer mapping, and application-image target.
- Matching staged Core and dependency workspaces are reused, and requirements and supported integration metadata are reconciled with the selected release.
- Staged non-Core dependencies are compiled first, then their available fast/slow ptest images are built and tested.
- Core is compiled next, then `meta-homeassistant-image-ptest-python3-homeassistant` is built and tested through the same ptest-image runner. Missing fast/slow membership blocks the upgrade.
- The application image is built last and runs runtime smoke checks only. Core ptests are not repeated there.
- Standalone runs temporarily enable `homeassistant/enable-testing-base`; application-image validation removes the ptest suite through a temporary BitBake configuration.
- Integrating projects should pass `--dependency-ptest-helper /path/to/project/tests/run-testimage.sh` and `--image-test-helper /path/to/project/tests/run-testimage.sh`.
- Helpers accept `--wrapper`, `--setup-dir`, `--target`, and `--mode`. The ptest helper handles dependency and Core images in `ptest` mode; the image helper handles the application image in `base` mode.
- Machine-specific firmware and boot options belong in the project helper or test fragments, not separate Core QEMU arguments.
- The application image does not need `python3-homeassistant-ptest` or `homeassistant/add-homeassistant-image-test-deps` for upgrade validation.
- Only fragments enabled by the workflow are disabled afterward, including on failure or interruption. Project helpers own their fragment cleanup.
- Each failed gate stops later work. Ptest-image build, boot, and test failures are reported as image validation failures, not automatically as failed pytest assertions.
- Use `Test Plain Pytest Tests` to debug an already-built dedicated ptest image interactively. The helper follows runqemu's SSH host-forward port when it changes; see [plain-pytest usage](testing.md#run-home-assistant-cores-ptest).
- Dependencies without fast/slow ptests are reported as coverage gaps, not passes. Core's packaged ptest suite is not complete integration or device coverage.
- Resolvable new integrations receive dependency metadata, but are not automatically installed in the application image. Review image selection separately.
- Required `dependencies` in integration manifests become dependencies on the corresponding integration packages. `after_dependencies` controls ordering and does not add packages. Missing required packages stop reconciliation; package them or resolve their providers before retrying.
- Unsupported integrations remain listed with requirements, integration dependencies, and reasons for manual review.
- Upgrades write `upgrade-logs/<release>.md`; successful validation also replaces `integration-summary-<release>.md`.
- Review the first actionable error and BitBake task logs before resuming the same release; staged workspace changes are preserved.
- Successful runs suggest `devtool finish` commands for human review and never execute them automatically.

## Refresh an existing release

Run the same upgrade command with the already selected release. It detects the active recipe and automatically refreshes its integration packages instead of upgrading. An existing devtool Core workspace is resumed through the normal upgrade workflow.

```shell
uv run --locked ha-upgrade --release 2026.11.2 --layer-dir "$PWD" \
  --setup-dir /path/to/bitbake-builds/wrapper --wrapper wrapper --target image-target
```

The refresh uses a temporary clean checkout of the wrapper's exact recipe source revision, unpacking it through BitBake if necessary. It checks the release tag, selected recipe, and providers, then updates `integrations.inc`. Current inventory findings are written once to `upgrade-logs/2026.11.2.md`, replacing the previous log without retaining run history. It preserves manual integration package dependencies, but refreshes its marked generated block. It reconciles only already-supported integrations; missing required integration packages and unresolved providers block the update without changing the include, and the log lists those blockers. It does not add or remove integrations, update Core or test requirements, stage providers, build, or run tests. Review the diff and run the appropriate build and image tests afterwards.

For a report only, `uv run --locked ha-inventory --release 2026.11.2 --source-dir /path/to/core --source-revision <commit>` compares the checkout without updating metadata; `--overwrite` permits replacing an existing inventory.
