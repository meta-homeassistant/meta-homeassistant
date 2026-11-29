SUMMARY = "A Python library for interacting with Google Assistant API via text"
HOMEPAGE = "https://github.com/tronikos/gassist_text"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=86d3f3a95c324c9479bd8986968f4327"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI = "git://github.com/tronikos/gassist_text.git;branch=main;protocol=https"
SRCREV = "564a12bf478341460cfabc0ed0dd154393904311"

inherit python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} += "\
    python3-cryptography \
    python3-google-auth (>=0.3.0) \
    python3-grpcio (>=1.48.0) \
    python3-protobuf (>=3.20.0) \
    python3-requests (>=2.20.0 ) \
"
