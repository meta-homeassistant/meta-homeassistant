SUMMARY = "Python wrapper for the DoorBird LAN API"
HOMEPAGE = "https://gitlab.com/klikini/doorbirdpy"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE.txt;md5=b28eb8fc319eb8f3e78193983dfb80bd"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI = "git://gitlab.com/klikini/doorbirdpy.git;protocol=https;tag=${PV};branch=master"
SRCREV = "4bc71e2ee3ddb3516f59f027e505f7ddf8b2deb8"

inherit setuptools3 ptest-python-pytest

RDEPENDS:${PN} += "\
    python3-aiohttp \
    python3-tenacity (>=9) \
"

RDEPENDS:${PN}-ptest += "\
    python3-aioresponses \
    python3-pytest-asyncio \
"
