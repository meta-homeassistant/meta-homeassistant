SUMMARY = "Open-source home automation platform running on Python 3"
HOMEPAGE = "https://home-assistant.io/"
SECTION = "devel/python"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE.md;md5=86d3f3a95c324c9479bd8986968f4327"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

HOMEASSISTANT_CONFIG_DIR ?= "${localstatedir}/lib/homeassistant"
HOMEASSISTANT_CONFIG_DIR[doc] = "Configuration directory used by home-assistant."
HOMEASSISTANT_USER ?= "homeassistant"
HOMEASSISTANT_USER[doc] = "User the home-assistent service runs as."
HOMEASSISTANT_VENV ?= "${libdir}/homeassistant/venv"
HOMEASSISTANT_VENV[doc] = "Virtual environment, on top of the system packages, that the home-assistant service runs in."

# script.translations (run below) imports orjson since 2026.11
DEPENDS += "python3-orjson-native"

SRC_URI = "git://github.com/home-assistant/core.git;protocol=https;branch=master \
           file://homeassistant.service \
           file://run-ptest-core \
           file://ptest-common.sh \
           file://0001-Relax-setuptools.patch \
           file://0002-skip-unsupported-installation-method-test.patch \
           file://0003-repair-test_set_scan_interval_via_config.patch \
           file://0004-Fix-verify_event_loop_thread-when-HomeAssistant-is-p.patch \
           file://0005-Stabilize-corrupt-storage-JSON-assertion.patch \
           file://0006-Support-string-annotations-in-frozen_dataclass_compat.patch \
           file://0007-tests-adapt-to-mock-calls-of-__aenter__.patch \
           file://0001-disable-flaky-test.patch \
           "
SRCREV = "88cf139e2cae5a6b00e7c4ee747b0cf28178b572"

inherit python_setuptools_build_meta useradd systemd ptest-python-pytest

USERADD_PACKAGES = "${PN}"
GROUPADD_PARAM:${PN} = "homeassistant"
USERADD_PARAM:${PN} = "\
    --system --home ${HOMEASSISTANT_CONFIG_DIR} \
    --no-create-home --shell /bin/false \
    --groups homeassistant,dialout --gid homeassistant ${HOMEASSISTANT_USER} \
"

SYSTEMD_SERVICE:${PN} = "homeassistant.service"

FILES:${PN} += "${HOMEASSISTANT_VENV}"

do_configure:append() {
    # On startup the first boot will always fail and an error is thrown that translations are not found.
    # This is apparently the answer: https://community.home-assistant.io/t/new-install-onboarding-failedkeyerror-component-onboarding-area-living-room/689712/6
    nativepython3 -m script.translations develop --all
    # Due to running this several build files are created and they should be cleaned to avoid polluting the image with unnecessary files
    # (the translations script imports script.hassfest and packages/hassfest too)
    find ${S}/script ${S}/packages -name __pycache__ -type d -prune -exec rm -rf {} +
}

do_install:append () {
    install -d -o ${HOMEASSISTANT_USER} -g homeassistant ${D}${HOMEASSISTANT_CONFIG_DIR}

    # Install systemd unit files and set correct config directory
    install -d ${D}${systemd_unitdir}/system
    install -m 0644 ${UNPACKDIR}/homeassistant.service ${D}${systemd_unitdir}/system
    sed -i -e 's,@HOMEASSISTANT_CONFIG_DIR@,${HOMEASSISTANT_CONFIG_DIR},g' ${D}${systemd_unitdir}/system/homeassistant.service
    sed -i -e 's,@HOMEASSISTANT_USER@,${HOMEASSISTANT_USER},g' ${D}${systemd_unitdir}/system/homeassistant.service
    sed -i -e 's,@HOMEASSISTANT_VENV@,${HOMEASSISTANT_VENV},g' ${D}${systemd_unitdir}/system/homeassistant.service

    # Since 2026.11 Home Assistant refuses to start unless it runs in a
    # virtual environment or a container. Provide a venv that uses the
    # system interpreter and the packages installed by the image
    # (include-system-site-packages), so nothing is installed twice.
    install -d ${D}${HOMEASSISTANT_VENV}/bin
    ln -s ${bindir}/python3 ${D}${HOMEASSISTANT_VENV}/bin/python3
    printf 'home = %s\ninclude-system-site-packages = true\nversion = %s\n' \
        ${bindir} ${PYTHON_BASEVERSION} > ${D}${HOMEASSISTANT_VENV}/pyvenv.cfg
}

# Home Assistant core
# Home Assistant contains thousands of integrations.
# at https://www.home-assistant.io/integrations/
require ${THISDIR}/python3-homeassistant/integrations.inc
require ${THISDIR}/python3-homeassistant/integrations-tests.inc
RDEPENDS:${PN} += "\
    python3-aiodns (>=4.0.4) \
    python3-aiogithubapi (>=26.0.0) \
    python3-aiohttp (>=3.14.5) \
    python3-aiohttp-asyncmdnsresolver (>=0.2.0) \
    python3-aiohttp-cors (>=0.8.1) \
    python3-aiohttp-fast-zlib (>=0.3.0) \
    python3-aiozoneinfo (>=0.2.3) \
    python3-annotatedyaml (>=1.0.2) \
    python3-astral (>=2.2) \
    python3-async-interrupt (>=1.2.2) \
    python3-atomicwrites-homeassistant (>=1.4.1) \
    python3-attrs (>=26.1.0) \
    python3-audioop-lts (>=0.2.2) \
    python3-awesomeversion (>=25.8.0) \
    python3-bcrypt (>=5.0.0) \
    python3-certifi (>=2021.5.30) \
    python3-ciso8601 (>=2.4.1) \
    python3-core (>=3.14.2) \
    python3-cronsim (>=2.8) \
    python3-cryptography (>=50.0.2) \
    python3-fnv-hash-fast (>=2.0.3) \
    python3-hass-nabucasa (>=2.9.1) \
    python3-home-assistant-bluetooth (>=2.0.0) \
    python3-httpx2 (>=2.14.0) \
    python3-ifaddr (>=0.2.0) \
    python3-jinja2 (>=3.1.6) \
    python3-lru-dict (>=1.4.1) \
    python3-meteorjson (>=3.13.0) \
    python3-meteorjson-orjson (>=0.1.0) \
    python3-orjson (>=3.13.0) \
    python3-packaging (>=23.1) \
    python3-pillow (>=13.0.0) \
    python3-probatio (>=0.13.0) \
    python3-propcache (>=0.5.4) \
    python3-psutil-home-assistant (>=0.0.1) \
    python3-pyjwt (>=2.15.1) \
    python3-pyopenssl (>=26.4.0) \
    python3-pyserial (>=3.5) \
    python3-python-slugify (>=9.2.0) \
    python3-pyyaml (>=6.0.3) \
    python3-requests (>=2.34.2) \
    python3-securetar (>=2026.10.0) \
    python3-sqlalchemy (>=2.1.9) \
    python3-standard-aifc (>=3.13.0) \
    python3-standard-telnetlib (>=3.13.0) \
    python3-statistics \
    python3-truststore (>=0.10.4) \
    python3-typing-extensions (>=4.16.0) \
    python3-ulid-transform (>=2.2.9) \
    python3-urllib3 (>=2.0) \
    python3-uv (>=0.13.8) \
    python3-webrtc-models (>=0.3.0) \
    python3-yarl (>=1.25.1) \
    python3-zeroconf (>=0.154.0) \
"

RDEPENDS:${PN}-ptest += "\
    bash \
    python3-ast-serialize (>=0.12.1) \
    python3-astroid (>=4.3.4) \
    python3-coverage (>=7.17.3) \
    python3-freezegun (>=1.5.5) \
    python3-go2rtc-client \
    python3-license-expression (>=30.4.4) \
    python3-mock-open (>=1.4.0) \
    python3-mypy (>=2.4.1) \
    python3-pydantic (>=2.14.4) \
    python3-pygithub (>=2.10.0) \
    python3-pylint (>=4.1.4) \
    python3-pylint-per-file-ignores (>=4.0.0) \
    python3-pytest-aiohttp (>=1.1.1) \
    python3-pytest-asyncio (>=1.5.0) \
    python3-pytest-codspeed (>=5.0.4) \
    python3-pytest-cov (>=7.1.0) \
    python3-pytest-freezer (>=0.4.9) \
    python3-pytest-picked (>=0.5.1) \
    python3-pytest-socket (>=0.8.1) \
    python3-pytest-sugar (>=1.1.1) \
    python3-pytest-timeout (>=2.4.0) \
    python3-pytest-unordered (>=0.8.0) \
    python3-pytest-xdist (>=3.8.0) \
    python3-requests (>=2.34.2) \
    python3-requests-mock (>=1.12.1) \
    python3-respx (>=0.23.1) \
    python3-ruff (>=0.17.5) \
    python3-syrupy (>=7.0.2) \
    python3-tqdm (>=4.70.1) \
    python3-unidiff (>=1.0.1) \
    tzdata \
"

do_install_ptest() {
    install_ptest_tree() {
        src="$1"
        dst="$2"
        find "$src" -type f | while IFS= read -r file; do
            rel=${file#"$src"/}
            mode=0644
            if [ -x "$file" ]; then
                mode=0755
            fi
            install -D -m "$mode" "$file" "$dst/$rel"
        done
    }

    install -d ${D}${PTEST_PATH}/tests
    install -d ${D}${PTEST_PATH}/script
    install -d ${D}${PTEST_PATH}/packages
    install ${S}/pyproject.toml ${D}${PTEST_PATH}/
    install_ptest_tree ${S}/script ${D}${PTEST_PATH}/script
    install_ptest_tree ${S}/tests ${D}${PTEST_PATH}/tests
    # tests/script/test_find_due_deprecations.py loads this script from the
    # source root
    install -D -m 0644 ${S}/.claude/skills/ha-deprecation-cleanup/scripts/find_due_deprecations.py \
        ${D}${PTEST_PATH}/.claude/skills/ha-deprecation-cleanup/scripts/find_due_deprecations.py
    # tests/mypy_plugins loads the plugin from the source root
    install_ptest_tree ${S}/mypy_plugins ${D}${PTEST_PATH}/mypy_plugins
    # pyproject.toml puts packages/pylint-home-assistant on pythonpath
    install_ptest_tree ${S}/packages/pylint-home-assistant ${D}${PTEST_PATH}/packages/pylint-home-assistant
    # Upstream installs the test helpers and hassfest as editable packages.
    # Ship them next to the tests instead; the runners load the pytest plugin
    # with -p, as its pytest11 entry point only exists for an installed
    # distribution.
    install_ptest_tree ${S}/packages/pytest-homeassistant/pytest_homeassistant ${D}${PTEST_PATH}/pytest_homeassistant
    install_ptest_tree ${S}/packages/hassfest/hassfest ${D}${PTEST_PATH}/hassfest
    # Some tests read these files from the source tree.
    for component in homeassistant sensor; do
        install -D -m 0644 ${S}/homeassistant/components/$component/strings.json \
            ${D}${PTEST_PATH}/homeassistant/components/$component/strings.json
    done
    install -m 0755 ${UNPACKDIR}/run-ptest-core ${D}${PTEST_PATH}/run-ptest-core
    install -m 0644 ${UNPACKDIR}/ptest-common.sh ${D}${PTEST_PATH}/ptest-common.sh
    if ${@bb.utils.contains('PACKAGECONFIG', 'integration-tests', 'true', 'false', d)}; then
        install -m 0755 ${UNPACKDIR}/run-ptest-integrations ${D}${PTEST_PATH}/run-ptest-integrations
    fi
    sed -i -e 's,@HOMEASSISTANT_VENV@,${HOMEASSISTANT_VENV},g' ${D}${PTEST_PATH}/ptest-common.sh
}
