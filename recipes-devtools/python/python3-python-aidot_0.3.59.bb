SUMMARY = "aidot control wifi lights"
HOMEPAGE = "https://github.com/Aidot-Development-Team/python-aidot"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=dbf9c267f41c4356ef8e66ed896c6819"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "c3862cac9f7e6e2b1ec706f037050f15b725c2812e8dbfa174badeb36dc46b73"

inherit pypi setuptools3 ptest-python-pytest

RDEPENDS:${PN} += "\
    python3-aiohttp \
    python3-cryptography \
    python3-dacite \
    python3-requests \
"
