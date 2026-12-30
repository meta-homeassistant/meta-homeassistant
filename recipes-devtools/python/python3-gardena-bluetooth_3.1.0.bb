SUMMARY = "This module support controlling gardena bluetooth enabled watering computers."
HOMEPAGE = "https://github.com/elupus/gardena-bluetooth"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE.txt;md5=11afde19ff9d72b16eafac777ea8ca32"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS += "python3-uv-dynamic-versioning-native"

SRC_URI[sha256sum] = "1e8cb35176b9e7bbc6efcfe22338a33d544b68f99d32822c646654b12d0ec25c"

inherit pypi python_hatchling

RDEPENDS:${PN} = "\
    python3-bleak (>=0.20.2) \
    python3-bleak-retry-connector (>=3.0.2) \
    python3-tzlocal (>=5.0.1) \
"
