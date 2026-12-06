SUMMARY = "Fast C based HTML 5 parsing for python"
HOMEPAGE = "https://html5-parser.readthedocs.io"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=86d3f3a95c324c9479bd8986968f4327"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS += "libxml2"

SRC_URI[sha256sum] = "8b32ed047a99c855c8a3c57d19df1fe8384dc16fc847b42847cbe202fd91cfde"
SRC_URI += "file://run-ptest"

inherit pypi python_setuptools_build_meta ptest-python-pytest pkgconfig

RDEPENDS:${PN} = "\
    python3-chardet \
    python3-lxml (>=3.8.0) \
"

RDEPENDS:${PN}-ptest += "\
    python3-beautifulsoup4 \
    python3-typing-extensions \
"

PTEST_PYTEST_DIR = "test"
