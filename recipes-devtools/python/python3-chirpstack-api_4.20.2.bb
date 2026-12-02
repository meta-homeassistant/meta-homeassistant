SUMMARY = "Chirpstack Python API"
HOMEPAGE = "https://github.com/brocaar/chirpstack-api"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://PKG-INFO;beginline=8;endline=8;md5=8227180126797a0148f94f483f3e1489"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "a70fd28f536efe948b3f6daa7a0760f87e897e57cf34def52ddcec5dde19ee4e"

inherit pypi setuptools3

RDEPENDS:${PN} += "\
    python3-google-api-core \
    python3-grpcio \
"
