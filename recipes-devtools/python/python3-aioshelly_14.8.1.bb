SUMMARY = "Python library to control Shelly"
HOMEPAGE = "https://github.com/home-assistant-libs/aioshelly"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=dab31a1d28183826937f4b152143a33f"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

inherit python_setuptools_build_meta ptest-python-pytest

SRC_URI = "git://github.com/home-assistant-libs/aioshelly;protocol=https;tag=${PV};branch=main"
SRCREV = "7d34488dbf5433144540035fc0680bdb7bb88703"

RDEPENDS:${PN} = "\
    python3-aiohttp (>=3.14.0) \
    python3-bleak-retry-connector (>=3.0.0) \
    python3-bluetooth-data-tools (>=1.28.0) \
    python3-habluetooth (>=6.3.0) \
    python3-meteorjson (>=3.13.0) \
    python3-yarl \
    python3-zeroconf (>=0.148.0) \
"

RDEPENDS:${PN}-ptest:append = " \
    python3-pytest-asyncio \
    python3-pytest-cov \
    python3-requests \
    python3-aioresponses \
"

do_install_ptest:append() {
    install ${S}/pyproject.toml ${D}${PTEST_PATH}/
}
