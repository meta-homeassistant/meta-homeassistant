SUMMARY = "Python library for EDL21 smart meters using Smart Message Language (SML)"
HOMEPAGE = "https://github.com/mtdcr/pysml"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=1d47ee609473f8daf8d7749baae1d496"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "7ec8e97dcf320d7e684698d63ac44e31f4fdf8dbbad5314720bf28fdce6f9b2d"

inherit pypi python_poetry_core

RDEPENDS:${PN} = "\
    python3-aiohttp (>=3.8.4) \
    python3-bitstring (>=3.1) \
    python3-serialx (>=1.8.0) \
"
