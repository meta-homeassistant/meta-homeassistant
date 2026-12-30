SUMMARY = "Python 3 API wrapper for FireServiceRota/BrandweerRooster"
HOMEPAGE = "https://github.com/cyberjunky/python-fireservicerota"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=a6b577fee70e992fb738a8c899402b2b"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "197fe13aa627bf467876d720493ccd734f3fcd399261a1aa0dabc0908e891bf3"

DEPENDS = "python3-pdm-backend-native"

inherit pypi python_pdm

RDEPENDS:${PN} = "\
    python3-oauthlib \
    python3-pytz \
    python3-requests \
    python3-websocket-client \
"
