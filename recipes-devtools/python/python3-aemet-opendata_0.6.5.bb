SUMMARY = "AEMET OpenData Rest API library"
HOMEPAGE = "https://github.com/Noltari/AEMET-OpenData"
LICENSE = "GPL-2.0-only"
LIC_FILES_CHKSUM = "file://LICENSE.md;md5=60d644347832d2dd9534761f6919e2a6"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "8c02c5bbbec1f5c7d8ade530e45acc9ccc99ccc3c3f6c51cd2896ec1026cf0bf"

DEPENDS += "python3-wheel-native"

inherit pypi python_setuptools_build_meta

RDEPENDS:${PN} = "\
    python3-aiohttp \
    python3-geopy\
"
