SUMMARY = "tcolopy is a Python library to apply true color for terminal text."
HOMEPAGE = "https://github.com/thombashi/tcolorpy"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=9a60157f275e35b77d8b152898f325b2"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS = "python3-setuptools-scm-native"

SRC_URI[sha256sum] = "0fbf6bf238890bbc2e32662aa25736769a29bf6d880328f310c910a327632614"

inherit pypi python_setuptools_build_meta ptest-python-pytest

PTEST_PYTEST_DIR = "test"
