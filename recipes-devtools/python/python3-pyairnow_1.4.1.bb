SUMMARY = "A lightweight Python wrapper for EPA AirNow Air Quality API"
HOMEPAGE = "https://github.com/asymworks/pyairnow"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=d867984564a4e043b6c395e4826752f2"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "c11511dedb859488c06226f7f6ea4e9135e90715fa562cddf0fd534973849d22"

inherit pypi python_poetry_core

RDEPENDS:${PN} = "\
    python3-aiohttp (>=3.10.0) \
"
