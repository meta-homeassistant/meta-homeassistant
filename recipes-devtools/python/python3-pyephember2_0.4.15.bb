SUMMARY = "Python library to work with ember from EPH Controls"
HOMEPAGE = "https://github.com/roberty99/pyephember2"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE.txt;md5=8243bf8086b220567889d5044109d778"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "a396c8f9a1216fb0c3014802e6044401284489158b59542c7d016004094c4592"

inherit pypi setuptools3

RDEPENDS:${PN} += "python3-paho-mqtt python3-requests"
