SUMMARY = "A python client library for Google Photos Library API"
HOMEPAGE = "https://github.com/allenporter/python-google-photos-library-api"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=86d3f3a95c324c9479bd8986968f4327"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI = "git://github.com/allenporter/python-google-photos-library-api.git;protocol=https;branch=main"
SRCREV = "b5285c64e2f3525cc57b7e6b46fcb9ca525daa7b"

inherit setuptools3 ptest-python-pytest

RDEPENDS:${PN} += "python3-aiohttp python3-google-api-python-client python3-google-auth python3-mashumaro"

RDEPENDS:${PN}-ptest += "python3-pytest-aiohttp python3-pytest-asyncio"

do_install_ptest:append() {
    install -m 0644 ${S}/pytest.ini ${D}${PTEST_PATH}/
}
