SUMMARY = "Simple API to access fibaro home center from any Python 3 script. Designed for Home Assistant (but not only)"
HOMEPAGE = "https://github.com/rappenze/pyfibaro"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=3926fb84508447a7bc95790bfaf0a38d"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI = "git://github.com/rappenze/pyfibaro.git;protocol=https;tag=${PV};nobranch=1"
SRCREV = "8ce789d231c0721dc21190d72f6eaa05fa8b8e65"

inherit python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} = "\
    python3-requests (>=2.32) \
"

RDEPENDS:${PN}-ptest += "python3-requests-mock"
