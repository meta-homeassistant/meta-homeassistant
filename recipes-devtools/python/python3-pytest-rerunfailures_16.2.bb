SUMMARY = "pytest plugin to re-run tests to eliminate flaky failures"
HOMEPAGE = "https://github.com/pytest-dev/pytest-rerunfailures"
LICENSE = "MPL-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=06238b648baf0545473491607f3093c5"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "5f5a32f15674a3d54f7598388fcd3cc1bc5c37284731a4704a44485dcdda5e23"

SRC_URI += "\
    file://pytest_automake_state.py \
    file://run-ptest \
"

inherit pypi python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} = "\
    python3-packaging \
    python3-pytest (>=8.1) \
"

do_install_ptest:append() {
    install -m 0644 ${UNPACKDIR}/pytest_automake_state.py ${D}${PTEST_PATH}/
}
