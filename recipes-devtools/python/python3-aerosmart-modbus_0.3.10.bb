SUMMARY = "A typed Modbus device model for aerosmart ventilation/heat-pump units"
HOMEPAGE = "https://github.com/kayloehmann/aerosmart-modbus"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=27ebf0bdcea05a8f1d2c55ac0f2ae8e4"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "0e4c5d8851df2d63462c37ba0da1e727b724554bf6398a8a4e9363ba9df1deae"

inherit pypi python_hatchling ptest-python-pytest

RDEPENDS:${PN} += "\
    python3-modbus-connection (>=4.12) \
"

RDEPENDS:${PN}-ptest += "\
    python3-pytest-asyncio (>=0.24) \
"

do_install_ptest:append() {
    install ${S}/pyproject.toml ${D}${PTEST_PATH}/
}
