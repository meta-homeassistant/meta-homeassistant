SUMMARY = "A python client library for Google Drive API"
HOMEPAGE = "https://github.com/tronikos/python-google-drive-api"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=86d3f3a95c324c9479bd8986968f4327"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI = "git://github.com/tronikos/python-google-drive-api.git;protocol=https;tag=v${PV};nobranch=1;branch=main"
SRCREV = "24041d41edd3a417ddd080f27b0b893f01c3c4a7"

inherit python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} = "\
    python3-aiohttp (>=3.8) \
    python3-mashumaro (>=3.12) \
"

RDEPENDS:${PN}-ptest += "\
    python3-pytest-aiohttp \
    python3-pytest-asyncio \
    python3-pytest-cov \
"

do_install_ptest:append() {
    install -m 0644 ${S}/pyproject.toml ${D}${PTEST_PATH}/
}
