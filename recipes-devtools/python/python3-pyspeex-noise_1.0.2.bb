SUMMARY = "Noise suppression and automatic gain with speex"
HOMEPAGE = "https://github.com/rhasspy/pyspeex-noise"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE.md;md5=ba62b0459ce9816c2c8c3f06154aa726"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS += "\
    python3-pybind11-native \
"

SRC_URI = "git://github.com/rhasspy/pyspeex-noise.git;protocol=https;tag=${PV};nobranch=1"
SRCREV = "f8dfc837d34d61fdeb6115e2c27d09aa72f682c9"

inherit python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN}-ptest += "python3-audio python3-statistics"
