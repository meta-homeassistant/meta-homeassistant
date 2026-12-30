SUMMARY = "Pilot your Ezviz cameras"
HOMEPAGE = "https://github.com/RenierM26/pyEzvizApi/"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=86d3f3a95c324c9479bd8986968f4327 \
                    file://LICENSE.md;md5=86d3f3a95c324c9479bd8986968f4327"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "e33873413e02fddd0709e6332847332f8b259b79256f1aa5d800679637a97eb8"

DEPENDS += "python3-wheel-native"

inherit pypi python_setuptools_build_meta

RDEPENDS:${PN} += "\
    python3-cryptography \
    python3-paho-mqtt (>=2.0) \
    python3-pycryptodome \
    python3-requests \
    python3-tzdata \
    python3-xmltodict \
"
