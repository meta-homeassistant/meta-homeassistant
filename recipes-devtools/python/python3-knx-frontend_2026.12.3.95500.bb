SUMMARY = "KNX panel for the KNX integration of Home Assistant"
HOMEPAGE = "https://github.com/XKNX/knx-frontend"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=38f6332a1e1c2c3eca4cedff90e12291"

SRC_URI[sha256sum] = "cc5beeedf21cf268b0c6989717eeb19a9fa78b82389b8845bfb653a76b1a253c"

PYPI_PACKAGE = "knx_frontend"

inherit pypi python_setuptools_build_meta
