SUMMARY = "Websocket Client Library"
HOMEPAGE = "https://github.com/wildfoundry/dataplicity-lomond"
LICENSE = "BSD-3-Clause"
LIC_FILES_CHKSUM = "file://LICENSE.md;md5=d7e8407793d97bc825cfcab5bbdbe2fa"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS += "python3-pytest-runner-native"

SRC_URI = "\
    git://github.com/wildfoundry/dataplicity-lomond.git;protocol=https;branch=master;tag=v${PV} \
    file://run-ptest \
"
SRC_URI[sha256sum] = "250202a83ba45e3b265bf5dfef4db54d9c46b981230579dbe3b453dad320ba71"

inherit setuptools3 ptest-python-pytest

RDEPENDS:${PN} += "python3-six (>=1.10.0)"

RDEPENDS:${PN}-ptest += "\
    python3-freezegun \
    python3-pytest-cov \
    python3-pytest-mock \
    python3-tornado \
"
