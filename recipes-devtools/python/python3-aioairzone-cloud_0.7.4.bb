SUMMARY = "Library to control Airzone Cloud devices"
HOMEPAGE = "https://github.com/Noltari/aioairzone-cloud"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=86d3f3a95c324c9479bd8986968f4327"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "aa3ab1e5fb22b7442029713cecc2d932e2266ce77c21cbfe3adcb81da1b157ba"

DEPENDS += "python3-wheel-native"

inherit pypi python_setuptools_build_meta

RDEPENDS:${PN} = "python3-aiohttp"
