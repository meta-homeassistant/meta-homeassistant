SUMMARY = "Package to connect to a Droplet device."
HOMEPAGE = "https://github.com/Hydrific/pydroplet"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=c34de4144b049ee21ab8008469f668cb"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "15f9fdbc7d4214a80b9ae410b76153662c32f736f0f66631f2a8b14dc718d282"

inherit pypi python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} += "python3-aiohttp"

RDEPENDS:${PN}-ptest += "python3-pytest-asyncio"
