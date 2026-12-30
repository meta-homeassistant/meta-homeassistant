SUMMARY = "Python wrapper for Fully Kiosk Browser REST API"
HOMEPAGE = "https://github.com/cgarwood/python-fullykiosk"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=86d3f3a95c324c9479bd8986968f4327"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "d21051efd77d48a8d22d65521624701a9286ac86437a4cca0e1487c2a5f4b539"

inherit pypi setuptools3

RDEPENDS:${PN} += "python3-aiohttp (>=3.6.3)"
