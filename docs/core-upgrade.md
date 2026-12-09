# Home Assistant Core upgrade

## Run

- Prepare a [build setup](build-setup.md), network access, and `uv sync --locked`.
- Run the VS Code `Upgrade Home Assistant Release` task or execute this command from the layer checkout:

```shell
uv run --locked ha-upgrade --release 2026.11.2 \
  --layer-dir "$PWD" --setup-dir "$PWD/bitbake-builds/homeassistant-x86" \
  --wrapper homeassistant-x86 --target core-image-homeassistant-full \
  --integration-ptest-helper "$PWD/../../tests/homeassistant-integration-ptest.sh"
```

## Options

- `--release` selects the exact Core release tag.
- `--layer-dir` selects the meta-homeassistant checkout and defaults to this layer.
- `--setup-dir` selects the existing BitBake setup containing the devtool workspace.
- `--wrapper` names the selected BitBake wrapper.
- `--target` selects the application image to validate.
- `--dependency-ptest-helper` selects a project testimage helper for dependency and Core ptest images.
- `--integration-ptest-helper` is required and selects a project helper for the curated component integration ptests.
- `--image-test-helper` selects a project testimage helper for application image runtime tests.

## Behavior

- A new release resolves the upstream commit, verifies the wrapper, and stages or resumes compatible devtool workspaces.
- Supported integrations and Core requirements are reconciled against the release, and resolvable new integrations are packaged without adding them to the image.
- Python requirement pins become minimum versions; upper bounds, exclusions, and strict greater-than constraints are not enforced.
- Required manifest `dependencies` are merged into each integration's `RDEPENDS`
  stanza, while `after_dependencies` only affects load ordering.
- Layer-specific edges absent from Core manifests are maintained in
  `INTEGRATION_LOCAL_DEPENDENCIES`; manifest-derived edges come from the selected release.
- Changed providers are built and their available ptests run before Core and the application image.
- Core uses its dedicated ptest image, then the required component integration ptests run before the application image runtime checks. Core ptests are not repeated on the application image.
- Dependencies without fast or slow ptest coverage are reported as gaps, and Core ptest coverage is not complete regression coverage.
- External helpers receive `--wrapper`, `--setup-dir`, `--target`, and `--mode`, with `ptest` for dependency, Core, and component tests and `base` for application runtime tests.
- Standalone validation enables required test fragments temporarily and preserves fragments that were already enabled.
- Failures stop later gates and preserve staged workspaces for review or retry.
- Successful validation suggests `devtool finish` commands but does not execute them.
- Upgrade results are written to `upgrade-logs/<release>.md`, and successful upgrades replace `integration-summary-<release>.md`.
- Use [plain pytest](testing.md#run-home-assistant-cores-ptest) to investigate an already-built ptest image.

## Refresh an existing release

- Selecting the active release without a Core devtool workspace refreshes existing integration metadata instead of upgrading or running builds.
- Refresh uses a clean temporary checkout of the active recipe revision and replaces the release log with the current inventory.
- Missing required integration packages or unresolved providers block refresh without changing integration metadata.
- A Core devtool workspace resumes the upgrade workflow rather than starting a refresh.
- For a report without changing metadata, run `uv run --locked ha-inventory --release 2026.11.2 --source-dir /path/to/core --source-revision <commit>`, adding `--overwrite` to replace an existing report.
