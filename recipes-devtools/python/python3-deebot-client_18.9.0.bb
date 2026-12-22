SUMMARY = "Deebot client library in python 3"
HOMEPAGE = "https://github.com/DeebotUniverse/client.py"
LICENSE = "GPL-3.0-or-later"
LIC_FILES_CHKSUM = "file://LICENSE.txt;md5=d32239bcb673463ab874e80d47fae504"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "eaa84623ebab564221c7c311edfa49ef92a1bf9d409d8d7b877d895814408696"

require ${BPN}-crates.inc

inherit pypi python_maturin cargo-update-recipe-crates pkgconfig

RDEPENDS:${PN} += "\
    python3-aiohttp (>=3.13.3) \
    python3-aiomqtt (>=2.5.0) \
    python3-cachetools (>=5.0.0) \
    python3-defusedxml (>=0.7.1) \
    python3-meteorjson (>=3.13) \
"
