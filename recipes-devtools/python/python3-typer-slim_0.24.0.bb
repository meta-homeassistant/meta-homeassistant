SUMMARY = "Typer, build great CLIs. Easy to code. Based on Python type hints."
HOMEPAGE = "https://github.com/fastapi/typer"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=173d405eb704b1499218013178722617"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS = "python3-pdm-native"

SRC_URI[sha256sum] = "f0ed36127183f52ae6ced2ecb2521789995992c521a46083bfcdbb652d22ad34"

inherit pypi python_setuptools_build_meta

RDEPENDS:${PN} += "\
    python3-typer (>=0.24.0) \
"
