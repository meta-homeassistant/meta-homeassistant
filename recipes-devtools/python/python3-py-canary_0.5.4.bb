SUMMARY = "Python API for Canary Security Camera"
HOMEPAGE = "https://github.com/snjoetw/py-canary"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=61764be905fd8aa5707070c78f0aa894"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI = "git://github.com/snjoetw/py-canary.git;protocol=https;tag=${PV};nobranch=1"
SRCREV = "a486a4c8f801d9c5a034ba14e6a555ccc8bf3761"

inherit python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} += "python3-requests"

RDEPENDS:${PN}-ptest += "\
    python3-pytest-freezer \
    python3-requests-mock \
"
