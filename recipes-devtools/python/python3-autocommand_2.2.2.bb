SUMMARY = "A library to create a command-line program from a function"
HOMEPAGE = "https://github.com/Lucretiel/autocommand"
LICENSE = "LGPL-3.0-only"
LIC_FILES_CHKSUM = "file://LICENSE;md5=8466cfc6533376d42efa6f7423f2b8e8"
RECIPE_MAINTAINER = "Tom Geelen <t.f.geelen@gmail.com>"

SRC_URI += "file://0001-fix-test-compat-with-python3.14.patch"
SRC_URI[sha256sum] = "878de9423c5596491167225c2a455043c3130fb5b7286ac83443d45e74955f34"

inherit pypi setuptools3 ptest-python-pytest

PTEST_PYTEST_DIR = "test"
