SUMMARY = "Server-sent events support for aiohttp."
HOMEPAGE = "https://github.com/aio-libs/aiohttp_sse/"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=ef8862d84cc786a464fcdb49f19312c9"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS += "python3-wheel-native"

SRC_URI += "file://0001-make-python-3.14-compatible.patch"
SRC_URI[sha256sum] = "a48dd5774031d3f41a29e159ebdbb93e89c8f37c1e9e83e196296be51885a5c2"

inherit pypi python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} = "\
    python3-aiohttp (>=3.0) \
"

RDEPENDS:${PN}-ptest:append = " \
    python3-pytest-aiohttp \
    python3-pytest-asyncio \
"

do_install_ptest:append() {
    install ${S}/pyproject.toml ${D}${PTEST_PATH}/
    printf '#!/bin/sh\npytest --automake --asyncio-mode=auto\n' > ${D}${PTEST_PATH}/run-ptest
    chmod 0755 ${D}${PTEST_PATH}/run-ptest
}

PYPI_PACKAGE_SDIST = "aiohttp-sse"
