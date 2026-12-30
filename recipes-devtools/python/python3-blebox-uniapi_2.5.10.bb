SUMMARY = "Python API for accessing BleBox smart home devices"
HOMEPAGE = "https://github.com/blebox/blebox_uniapi"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=ad92c4624dccd116fcc1816c7b9283ec"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS += "python3-wheel-native"

SRC_URI += "file://0001-make-PEP-517-compatible.patch \
           file://0002-fix-compilation.patch \
           "
SRC_URI[sha256sum] = "6cd73dfc0a9aeda18a5def4f459c83eb3e9ef3513db37471036f486def164802"

inherit pypi python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} += "\
    python3-aiohttp (>=3.8.5) \
    python3-jmespath (>=1.0.0) \
"
