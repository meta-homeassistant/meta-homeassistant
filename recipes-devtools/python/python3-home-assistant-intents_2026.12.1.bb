SUMMARY = "Intent parsing for Home Assistant"
HOMEPAGE = "https://github.com/home-assistant/intents"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE.md;md5=86d3f3a95c324c9479bd8986968f4327"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

inherit pypi python_setuptools_build_meta ptest-python-pytest

SRC_URI[sha256sum] = "4c2761a5c1d41fd6ee3ad5e0c87721ddc0541bc9d6ab15c1e53debfb0c908a63"

RDEPENDS:${PN}-ptest += "\
    python3-hassil \
    python3-pyyaml \
"
