SUMMARY = "Asynchronous Python client for SmartThings."
HOMEPAGE = "https://github.com/pySmartThings/pysmartthings"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=c11f6785f26e567a799a64201e1ce6c3"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "d4f302683662763bb274fdd9f9759ccf6bcf9e942c4746b22f6f34d42cdbaf78"

inherit pypi python_hatchling

RDEPENDS:${PN} = "\
    python3-aiohttp (>=3.0.0) \
    python3-mashumaro (>=3.11) \
    python3-orjson (>=3.9.10) \
    python3-yarl (>=1.6.0) \
"
