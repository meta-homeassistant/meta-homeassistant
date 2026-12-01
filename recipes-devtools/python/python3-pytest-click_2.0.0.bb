SUMMARY = "Pytest plugin for Click"
HOMEPAGE = "https://github.com/Stranger6667/pytest-click"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=1247d75b9fb098ace18e385e6e3ee5cc"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "12e314617a3d88b416d48d5afb869da75992dc08bed948d6214fff921b26daf6"

inherit pypi python_hatchling ptest-python-pytest

PTEST_PYTEST_DIR = "test"

do_install_ptest:append() {
    install -m 0644 ${S}/pyproject.toml ${D}${PTEST_PATH}/
    printf '%s\n' '#!/bin/sh' 'if pytest; then' '    echo "PASS: pytest-click"' 'else' '    echo "FAIL: pytest-click"' '    exit 1' 'fi' > ${D}${PTEST_PATH}/run-ptest
}

RDEPENDS:${PN} += "python3-click python3-pytest"
