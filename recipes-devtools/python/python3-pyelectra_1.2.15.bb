SUMMARY = "Electra Smart Python Integration."
HOMEPAGE = "https://github.com/jafar-atili/pyelectra/"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=86d3f3a95c324c9479bd8986968f4327"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS = "python3-wheel-native"

SRC_URI = "git://github.com/jafar-atili/pyElectra;protocol=https;branch=main;tag=${PV}"
SRCREV = "15a34250501db4d7f401c8aaee02a67c386d586b"

inherit python_setuptools_build_meta

RDEPENDS:${PN} += "\
    python3-aiohttp \
"
