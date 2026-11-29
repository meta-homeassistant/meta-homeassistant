SUMMARY = "Basic bluetooth models used by Home Assistant."
HOMEPAGE = "https://github.com/home-assistant-libs/home-assistant-bluetooth"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=732518afbb3ba92dbf606e49f9045cc9"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

inherit python_poetry_core ptest-python-pytest

SRC_URI = "git://github.com/home-assistant-libs/home-assistant-bluetooth.git;protocol=https;branch=main"
SRCREV = "de507e1357efd048473cf20181687cbe63ac0af1"

RDEPENDS:${PN} = "\
    python3-core (>=3.11) \
    python3-habluetooth (>=4.0) \
"
