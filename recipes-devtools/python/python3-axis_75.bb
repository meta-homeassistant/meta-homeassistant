SUMMARY = "Python library enabling easy communication with Axis devices and its metadatastream"
HOMEPAGE = "https://github.com/Kane610/axis"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=78a6a0bb7d76993abedec7510368fb0e"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS += "python3-wheel-native"

SRC_URI = "git://github.com/Kane610/axis;protocol=https;tag=v${PV};branch=master \
           file://0001-relax-build-reqs.patch \
           "
SRCREV = "9385ed8df61598a1d2f02c4da2f823f179ce2c33"

inherit python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} = "\
    python3-aiohttp (>=3.12) \
    python3-faust-cchardet (>=2.1.18) \
    python3-orjson (>=3.9) \
    python3-packaging (>=23) \
    python3-tomli (>=2.0) \
    python3-tomli-w (>=1.0) \
    python3-xmltodict (>=0.13.0) \
    python3-zeroconf (>=0.150.0) \
"

RDEPENDS:${PN}-ptest:append = " \
    python3-pytest-aiohttp \
    python3-pytest-asyncio \
    python3-respx \
"

do_install_ptest:append() {
    install ${S}/pyproject.toml ${D}${PTEST_PATH}/
    # The v75 tests expected axis/__main__.py and axis/cli/main.py under the ptest directory
    install -D -m 0644 ${S}/axis/__main__.py ${D}${PTEST_PATH}/axis/__main__.py
    install -D -m 0644 ${S}/axis/cli/main.py ${D}${PTEST_PATH}/axis/cli/main.py
    printf '%s\n' '#!/bin/sh' 'pytest --automake -o addopts=' > ${D}${PTEST_PATH}/run-ptest
    chmod 0755 ${D}${PTEST_PATH}/run-ptest
}
