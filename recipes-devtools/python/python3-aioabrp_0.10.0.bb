SUMMARY = "Async Python client for the A Better Routeplanner (ABRP) / Iternio telemetry API"
HOMEPAGE = "https://github.com/mtandersson/aioabrp"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=cc1c790c16ecacfbc7c92d06025463bb"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS = "python3-hatch-vcs-native"

SRC_URI[sha256sum] = "9a0f699edc9dfa32a48dda461d7cab1b262063720dbbb0a0b29a4e0ae34c7507"

inherit pypi python_hatchling ptest-python-pytest

RDEPENDS:${PN} += "python3-aiohttp"

RDEPENDS:${PN}-ptest += "\
    python3-aioresponses \
    python3-pytest-asyncio \
"

PYPI_PACKAGE = "aioabrp"

do_install_ptest:append() {
    install ${S}/pyproject.toml ${D}${PTEST_PATH}/
}
