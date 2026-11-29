SUMMARY = "A small sentence splitter for text streams"
HOMEPAGE = "http://github.com/OHF-Voice/sentence-stream"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE.md;md5=86d3f3a95c324c9479bd8986968f4327"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI = "git://github.com/OHF-Voice/sentence-stream.git;protocol=https;branch=main"
SRCREV = "d458dd472ccdab57d746816b211969b8f973214a"

inherit python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} = "python3-regex (>=2024.11.6)"
RDEPENDS:${PN}-ptest += "python3-pytest-asyncio"
