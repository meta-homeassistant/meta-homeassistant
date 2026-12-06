SUMMARY = "Various Python utility functions"
HOMEPAGE = "https://github.com/boxine/bx_py_utils/"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=819485920c54029ef8df9b8285326139"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS = "python3-hatchling-native"
SRC_URI[sha256sum] = "742b496dc8ce5ecef7071e2f4f0ab9931f925232fd8897e8068631fe30a64992"

inherit pypi python_hatchling ptest-python-pytest

SRC_URI += "\
    file://conftest.py \
    file://run-ptest \
"

RDEPENDS:${PN}-ptest += "\
    python3-beautifulsoup4 \
    python3-boto3 \
    python3-freezegun \
    python3-lxml \
    python3-openpyxl \
    python3-parameterized \
    python3-requests \
    python3-requests-mock \
    python3-typeguard \
    python3-urllib3 \
"

PTEST_PYTEST_DIR = "bx_py_utils_tests"

do_install_ptest:append() {
    install -m 0644 ${UNPACKDIR}/conftest.py ${D}${PTEST_PATH}/conftest.py
}
