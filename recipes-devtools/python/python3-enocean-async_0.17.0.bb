SUMMARY = "An async implementation of the EnOcean Serial Protocol Version 3."
DESCRIPTION = "Asynchronous implementation of the EnOcean Serial Protocol version \
               3 (ESP3) for EnOcean USB and serial gateways."
HOMEPAGE = "https://github.com/henningkerstan/enocean-async"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=86d3f3a95c324c9479bd8986968f4327"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

# The PyPI sdist ships no tests.
SRC_URI = "git://github.com/henningkerstan/enocean-async.git;protocol=https;branch=main;tag=v${PV}"
SRCREV = "2cce79cbd24ca73c19666816b7900fd25332a1a0"

inherit python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} += "\
    python3-serialx (>=1.2.2) \
"

RDEPENDS:${PN}-ptest += "\
    python3-pytest-asyncio \
"

# The pytest configuration lives in pyproject.toml.
do_install_ptest:append() {
    install -m 0644 ${S}/pyproject.toml ${D}${PTEST_PATH}/
}
