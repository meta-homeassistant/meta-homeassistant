# Meta-Homeassistant

This layer adds the software recipes and image definitions needed to build [Home Assistant](https://www.home-assistant.io/) for an OpenEmbedded/Yocto Linux system. It is not a prebuilt operating system: you use a Yocto build to combine this layer with the selected machine, distro, and other required layers.

For help or discussion, join the [`#meta-homeassistant:matrix.org`](https://matrix.to/#/#meta-homeassistant:matrix.org) room.

## Documentation

- [Build setup](docs/build-setup.md): set up a build with the recommended `bitbake-setup` workflow.
- [Testing](docs/testing.md): run image checks and packaged tests (ptests).
- [Core upgrade workflow](docs/core-upgrade.md): update and validate the recipe for a specific Home Assistant Core release.

## Quick start

Install the [Yocto host build requirements](https://docs.yoctoproject.org/ref-manual/system-requirements.html)
and make sure the BitBake checkout is available at `sources/bitbake`. From
the root of this layer checkout, initialize the supplied x86 build:

```sh
sources/bitbake/bin/bitbake-setup init \
    configurations/homeassistant.conf.json homeassistant-x86
```

Then build the full Home Assistant image for QEMU:

```sh
source bitbake-builds/homeassistant-x86/build/init-build-env
bitbake core-image-homeassistant-full
```

See [Build setup](docs/build-setup.md) for details, including how to start
the image in QEMU. The kas-based setup is deprecated; existing kas
configurations remain available for legacy builds.

## Automation and testing

Choose the task set for the checkout that owns the build:

- For a standalone layer build, use the task shortcuts in the layer's
  `.vscode/tasks.json` or run the scripts below from the layer root.
- When the layer is included in another Yocto project, use that project's
  test runner and build tasks. Its helper supplies machine-specific QEMU
  settings, such as WIC and OVMF for x86 UEFI. The [testing guide](docs/testing.md)
  lists the corresponding integrated-project tasks and commands.

### Standalone layer commands

| Goal | Command |
|---|---|
| Lint layer metadata | Install `oelint-adv` and run `bash scripts/lint-oelint.sh` or VS Code task `Lint: Meta HomeAssistant` |
| Initialize the supplied build | VS Code task `Bitbake Setup - Init HomeAssistant` |
| Build the full image | VS Code task `Build HomeAssistant Target` |
| Run the full image in QEMU | VS Code task `Run HomeAssistant QEMU Image` |
| Run base image checks | `bash tests/image/test-basic-homeassistant.sh --source` |
| Test one listed dependency's ptest | `bash tests/image/test-single-layer-packages.sh --source python3-accuweather` |
| Test all listed dependency ptests | `bash tests/image/test-all-layer-packages.sh --source` |
| Run the Core upgrade workflow | VS Code task `Upgrade Home Assistant Release`; see [Core upgrade workflow](docs/core-upgrade.md) for the command-line form. |

- `Test Plain Pytest Tests` runs a package's already-built dedicated ptest image over SSH; use `--target` for another image. See [testing](docs/testing.md#run-home-assistant-cores-ptest).
- The [Core upgrade workflow](docs/core-upgrade.md) stages changes, validates dependency ptest images and Core's dedicated ptest image, runs the required project component integration ptests, then runs full-image runtime checks without repeating Core ptests.
- Upgrades preserve existing fragment state and devtool workspaces, write review reports, and suggest finish commands without executing them.
- Python tools are separate uv workspace members under `tools/upgrade`, `tools/inventory`, and `tools/ci`, each with `src/` and `tests/`.
- Running `ha-upgrade` for the currently selected Core release refreshes integration metadata and the upgrade log; see [Core upgrade](docs/core-upgrade.md#refresh-an-existing-release).
- Setup: `uv sync --locked`. Commands: `uv run ha-upgrade`, `uv run ha-inventory`, and `uv run ha-ci-validate`.
- Checks: `uv run pytest`, `uv run ruff check`, `uv run ruff format --check`, and `uv run pyright`.

Automated validation reuses and updates its persistent wrapper from the current
configuration (creating it on the first run). BitBake signatures select affected
dependency ptests and full-image runtime checks, including transitive recipe
dependencies, instead of treating every checkout change as an image change.
Global configuration or external layer changes invalidate all results. Core
ptests are required; component integration ptests are advisory. Both suites run
once in the same QEMU session using one integration-enabled image. Only matching
successful validations are reused. See the
[testing guide](docs/testing.md#automated-validation) for an overview.

- `scripts/` contains metadata linting; `tests/image/` contains QEMU helpers, and `tests/unit/` contains shared helper tests. See [testing](docs/testing.md).

## Layer structure

- `recipes-homeassistant/`: Home Assistant Core, integration, and image recipes.
- `recipes-devtools/`: Python library recipes required by Home Assistant and its integrations.
- `recipes-support/`: supporting software recipes used by this layer.
- `conf/`: layer, distro, and machine configuration, plus build fragments.
- `classes/`: BitBake classes shared by recipes in this layer.
- `dynamic-recipes/<layername>/`: optional recipe extensions activated when that layer is present.
- `configurations/`: `bitbake-setup` build configurations.
- `kas/`: deprecated build configurations retained for existing users.
- `docs/`: build setup, testing, and Core upgrade guides.
- `scripts/`: metadata linting.
- `tools/`: uv-managed Python tools with colocated source and tests.
- `tests/image/`: image runtime and package-ptest helpers.
- `tests/unit/`: shared helper and CI-action tests; tool tests live beside their source.
- `.vscode/tasks.json`: standalone-layer build and test task shortcuts.

## Contributing

Please submit patches as pull requests on GitHub.

To maintain consistency, recipes are linted with [oelint-adv](https://github.com/priv-kweihmann/oelint-adv) using the rules configured in the layer's `.oelint.cfg`.

## Maintainers

- Tom Geelen <t.f.g.geelen@gmail.com>
- Pascal Bach <pascal.bach@nextrem.ch>
- Tim "moto-timo" Orling <ticotimo@gmail.com>
