SUMMARY = "Package to integrate with Flume Sensor"
HOMEPAGE = "https://github.com/ChrisMandich/PyFlume"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=6afc05073e74a6c51ea5a9a435159e13"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

# Home Assistant 2026.11 pins PyFlume 0.6.5. 0.8.x renamed the
# flume_token_file argument of FlumeAuth, which the flume integration
# still passes, so its setup fails with a TypeError.
SRC_URI = "git://github.com/ChrisMandich/PyFlume.git;protocol=https;tag=v${PV};nobranch=1"
SRCREV = "7821f8302f6622bbdbd2e418ae6dde8e074917c4"

inherit setuptools3 ptest-python-pytest

RDEPENDS:${PN} += "python3-pyjwt python3-pytz python3-ratelimit python3-requests"
RDEPENDS:${PN}-ptest += "python3-requests-mock"

# setup.py installs the test suite as a top-level "tests" package, which
# collides with other packages that do the same (python3-pycontrol4).
do_install:append() {
    rm -rf ${D}${PYTHON_SITEPACKAGES_DIR}/tests
}
