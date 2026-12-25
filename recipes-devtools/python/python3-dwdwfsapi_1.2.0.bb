SUMMARY = "Python client to retrieve data provided by DWD via their geoserver WFS API"
HOMEPAGE = "https://github.com/stephan192/dwdwfsapi"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=f3860ed3972d6075a00893ecb959e331"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS = "python3-hatchling-native"
SRC_URI[sha256sum] = "5e3d5250f9ad67bef7fadad791dbd92beb94175fb09949cc95196db029a1b423"

inherit pypi python_hatchling

RDEPENDS:${PN} = "\
    python3-requests (>=2.31.0) \
    python3-urllib3 (>=1.26.5) \
"
