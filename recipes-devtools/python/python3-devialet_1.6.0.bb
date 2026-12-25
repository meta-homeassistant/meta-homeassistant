SUMMARY = "Devialet API"
HOMEPAGE = "https://github.com/fwestenberg/devialet"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=9912f72ab3db23de2af9d399b440c0f7"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "9cea660147ee108cbfb8038cb4e0e874999b7eb1097bd8037a481ed7a1fd4e39"

inherit pypi setuptools3

RDEPENDS:${PN} += "python3-aiohttp python3-async-upnp-client"
