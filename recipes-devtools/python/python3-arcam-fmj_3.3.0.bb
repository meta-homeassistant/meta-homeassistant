SUMMARY = "A python library for speaking to Arcam receivers"
HOMEPAGE = "https://github.com/elupus/arcam_fmj"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE.txt;md5=02633dcb18ef987489d49fb00f75ea2b"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS += "python3-uv-dynamic-versioning-native"

SRC_URI += "file://0001-add-compatibility-for-pytest-asyncio.patch"
SRC_URI[sha256sum] = "646b7d981d1fdfe50108127e1b000792fa14121ce3676390dc6fc438254e83b2"

inherit pypi python_hatchling ptest-python-pytest

RDEPENDS:${PN} = "\
    python3-aiohttp (>=3.13.2) \
    python3-attrs (>18.1) \
    python3-defusedxml (>=0.7.1) \
    python3-serialx (>=1.7.0) \
"

RDEPENDS:${PN}-ptest += "\
    python3-pytest-aiohttp \
    python3-pytest-asyncio \
    python3-pytest-cov \
    python3-pytest-mock \
"

do_install_ptest:append() {
    install ${S}/pyproject.toml ${D}${PTEST_PATH}/
}
