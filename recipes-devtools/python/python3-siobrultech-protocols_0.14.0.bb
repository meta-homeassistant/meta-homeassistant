SUMMARY = "A Sans-I/O Python client library for Brultech Devices"
HOMEPAGE = "https://github.com/sdwilsh/siobrultech-protocols"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=2612cb5366f6508860afc059e2ce0eaa"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS += "python3-wheel-native"

SRC_URI = "git://github.com/sdwilsh/siobrultech-protocols.git;protocol=https;branch=v0.14 \
           file://run-ptest \
"
SRCREV = "78196f68b6a2a437783d99162a262708f4c233a9"

inherit python_setuptools_build_meta ptest-python-pytest

# Upstream wheel/sdist installs a top-level "tests" package, which collides
# with other Python recipes that also ship /site-packages/tests/__init__.py.
do_install:append() {
    rm -rf ${D}${libdir}/${PYTHON_DIR}/site-packages/tests
}
