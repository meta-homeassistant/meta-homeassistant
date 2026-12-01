SUMMARY = "Simple creation of data classes from dictionaries."
HOMEPAGE = "https://github.com/konradhalas/dacite"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=72f6cbdc854c4c393ac30db3dbba2766"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

# nooelint: oelint.file.patchsignedoff - Upstream patch is not signed off
SRC_URI = "git://github.com/konradhalas/dacite;protocol=https;branch=master;tag=v${PV} \
           file://0001-Add-support-for-Python-3.14.patch \
"
SRCREV = "c789de1d53afcb5fb8a2b095a86a455516c633b1"

inherit python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN}-ptest += "python3-pytest-benchmark"
