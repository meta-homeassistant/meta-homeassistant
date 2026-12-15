SUMMARY = "Protobuf definitions for Bitvis Power Hub"
HOMEPAGE = "https://bitvis.se"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=86d3f3a95c324c9479bd8986968f4327"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS = "\
    python3-grpcio-tools-native \
    python3-wheel-native \
"

SRC_URI += "file://0001-relax-build-deps.patch"
SRC_URI[sha256sum] = "4cdc60057e6dd2e14a9b4b8b0e8c39b921c4e529d9ccdd794ca86142078a3fb9"

inherit pypi python_setuptools_build_meta

RDEPENDS:${PN} += "python3-protobuf (>=4.25.0)"
