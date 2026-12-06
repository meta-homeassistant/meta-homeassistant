SUMMARY = "pathvalidate is a Python library to sanitize/validate a string such as filenames/file-paths/etc."
HOMEPAGE = "https://github.com/thombashi/pathvalidate"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=5936a2ac3ff61cef91b1ebcb9800dbd8"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS = "python3-setuptools-scm-native"

SRC_URI[sha256sum] = "b18c07212bfead624345bb8e1d6141cdcf15a39736994ea0b94035ad2b1ba177"

inherit pypi python_setuptools_build_meta ptest-python-pytest

PTEST_PYTEST_DIR = "test"

RDEPENDS:${PN}-ptest += "\
    python3-allpairspy \
    python3-click \
    python3-tcolorpy \
"
