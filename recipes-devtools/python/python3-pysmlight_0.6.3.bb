SUMMARY = "API client for SMLIGHT SLZB devices"
HOMEPAGE = "https://github.com/smlight-workspace/pysmlight"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=86d3f3a95c324c9479bd8986968f4327"

SRC_URI[sha256sum] = "617c7afdbf6f12b35de8f496e0ba710768d2c0e5befd7092d4dcb45c35effe6c"

inherit pypi python_hatchling ptest-python-pytest

DEPENDS += "python3-hatch-vcs-native"

RDEPENDS:${PN} += "\
    python3-aiohttp (>=3.9.3) \
    python3-aiohttp-sse-client2 (>=0.3.0) \
    python3-asyncio \
    python3-awesomeversion (>=24.6.0) \
    python3-json \
    python3-logging \
    python3-mashumaro (>=3.10) \
    python3-netclient \
"

RDEPENDS:${PN}-ptest += "\
    python3-aresponses \
    python3-pytest-asyncio \
    python3-syrupy \
"

# The pytest configuration lives in pyproject.toml.
do_install_ptest:append() {
    install -m 0644 ${S}/pyproject.toml ${D}${PTEST_PATH}/
    # The snapshots of these tests are from an older syrupy, which used the
    # repr() of dataclasses.
    sed -i -e "/--automake/ s/$/ -k 'not (test_info_device_info or test_info_device_mr_info or test_ultima_info or test_info_sensors or test_ultima_sensors)'/" \
        ${D}${PTEST_PATH}/run-ptest
}
