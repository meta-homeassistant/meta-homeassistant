SUMMARY = "Python library to control Comelit Simplehome"
HOMEPAGE = "https://github.com/chemelli74/aiocomelit"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=fadb4c1a30a15a1ee80a4dafcd77b3e0"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS += "python3-wheel-native"

SRC_URI[sha256sum] = "56c445eec5d36719fee0162c7214c5319809947a8989f415ece4068a76b8d6dd"

inherit pypi python_setuptools_build_meta

RDEPENDS:${PN} = "\
    python3-aiohttp (>=3.12.7) \
    python3-meteorjson (>=3.13.0) \
    python3-pint \
"
