SUMMARY = "reStructuredText linter"
HOMEPAGE = "https://github.com/twolfson/restructuredtext-lint"
LICENSE = "Unlicense"
LIC_FILES_CHKSUM = "file://UNLICENSE;md5=7246f848faa4e9c9fc0ea91122d6e680"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "dd25209b9e0b726929d8306339faf723734a3137db382bcf27294fa18a6bc52b"

inherit pypi setuptools3 ptest-python-pytest

PTEST_PYTEST_DIR = "restructuredtext_lint/test"

do_install_ptest:append() {
    install -m 0644 ${S}/restructuredtext_lint/cli.py ${S}/restructuredtext_lint/VERSION ${D}${PTEST_PATH}/restructuredtext_lint/
    printf '%s\n' '#!/bin/sh' 'pytest --automake restructuredtext_lint/test/test.py' > ${D}${PTEST_PATH}/run-ptest
}

RDEPENDS:${PN} += "python3-docutils"
