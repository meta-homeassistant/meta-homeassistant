SUMMARY = "py.test integration for responses"
HOMEPAGE = "https://github.com/getsentry/pytest-responses"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=b18972a4a3063e7f9280989ef39db9c5"

SRC_URI = "git://github.com/getsentry/pytest-responses.git;protocol=https;branch=main;tag=${PV}"
SRCREV = "3d532bc5c21532fc2ea6e281386bd73472f92a8b"

inherit setuptools3 ptest-python-pytest

RDEPENDS:${PN} += "python3-packaging python3-pytest python3-responses"

RDEPENDS:${PN}-ptest += "${PN}"

do_install_ptest:append() {
    install -m 0644 ${S}/test_pytest_responses.py ${D}${PTEST_PATH}/
}
