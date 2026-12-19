SUMMARY = "Python package for interacting with AirPatrol devices."
HOMEPAGE = "https://github.com/antondalgren/airpatrol"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=d0b9f1d9f0b440f53394b30ef1af88ef"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS = "python3-wheel-native"

SRC_URI[sha256sum] = "342444101dea047cf63ed1e429f0ce9b4efeee47860966443df037a20275a3a7"

inherit pypi python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} = "python3-aiohttp"

RDEPENDS:${PN}-ptest += "\
    python3-pytest-asyncio \
"
