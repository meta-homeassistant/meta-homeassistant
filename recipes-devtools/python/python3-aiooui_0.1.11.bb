SUMMARY = "Async OUI lookups"
HOMEPAGE = "https://github.com/bluetooth-devices/aiooui"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=c8ea148e26a1546c1b0a99524d4da3f7"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS = "\
    python3-aiohttp-native \
    python3-requests-native \
    python3-wheel-native \
"

SRC_URI[sha256sum] = "737e1c605339a4ca3a860f0c60f1a35af0e256b44c93e8d0487ad62f3addeda8"

inherit pypi python_poetry_core

RDEPENDS:${PN} = "\
    python3-core (>3.9) \
"

RDEPENDS:${PN}-dev = "\
    python3-requests (>=2.31.0) \
"

