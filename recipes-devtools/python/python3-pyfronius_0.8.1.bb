SUMMARY = "Client for Fronius SolarAPI JSON interface"
HOMEPAGE = "https://github.com/nielstron/pyfronius/"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE.txt;md5=90d9cd3b10a2c3b9b17973b0b96f80d4"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI = "git://github.com/nielstron/pyfronius.git;protocol=https;tag=${PV};nobranch=1"
SRCREV = "2df575630494a918c238223a19cbd67a2767b488"

inherit python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} += "python3-aiohttp"
RDEPENDS:${PN}-ptest += "python3-aiounittest"
