SUMMARY = "A python library for syncing Google Calendar to local storage"
HOMEPAGE = "https://github.com/allenporter/gcal_sync"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=86d3f3a95c324c9479bd8986968f4327"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI = "git://github.com/allenporter/gcal_sync.git;branch=main;protocol=https;tag=${PV}"
SRCREV = "9c5dcc529077a9083f787f6d9980683219c739cd"

inherit python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} += "\
    python3-aiohttp (>=3.8.1) \
    python3-ical (>=11.0.0) \
    python3-pydantic (>=2.10.4) \
"

RDEPENDS:${PN}-ptest += "\
    python3-freezegun \
    python3-pytest-aiohttp \
    python3-pytest-asyncio \
    python3-zoneinfo \
    tzdata \
"

do_install_ptest:append() {
    install -m 0644 ${S}/pytest.ini ${D}${PTEST_PATH}/
}
