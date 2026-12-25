SUMMARY = "Fast ISO8601 date time parser for Python written in C"
HOMEPAGE = "https://github.com/closeio/ciso8601"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=650b6b7ede4fbd14ab012aceb71d69d7"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

inherit pypi setuptools3 ptest-python-pytest

SRC_URI[sha256sum] = "76452eacea17b948645c66ca92b7d282e909dc04e9b158340adced09b3f77ee3"

RDEPENDS:${PN} = "\
    python3-pytz \
"
