SUMMARY = "Library to control Airzone devices"
HOMEPAGE = "https://github.com/Noltari/aioairzone"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=86d3f3a95c324c9479bd8986968f4327"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "b406499ab762ced2654d1e7f3a36140e6e3d37ad2c300e06c5a2724c684c21e2"

DEPENDS += "python3-wheel-native"

inherit pypi python_setuptools_build_meta

RDEPENDS:${PN} = "python3-aiohttp"
