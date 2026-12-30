SUMMARY = "Pytest Snapshot Test Utility"
HOMEPAGE = "https://github.com/tophat/syrupy"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=48672cd576fa10fcb05f80eb40fff161"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "b35d3efc800a3362c20f24026d1d116b91fcd4578a315745860ec234e023592c"

inherit pypi python_hatchling

RDEPENDS:${PN} = "python3-pytest (>=8.0.0)"
