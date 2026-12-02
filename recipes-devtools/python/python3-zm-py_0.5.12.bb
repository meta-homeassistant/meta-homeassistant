SUMMARY = "A loose python wrapper around the ZoneMinder REST API."
HOMEPAGE = "https://github.com/rohankapoorcom/zm-py"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE.md;md5=2b42edef8fa55315f34f2370b4715ca9"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "c50fc37ff2a4c3279272893413e41d781cb00206da17c0520599a1a91a228cc7"

inherit pypi python_poetry_core ptest-python-pytest

RDEPENDS:${PN} = "python3-requests (>=2.32.2)"
