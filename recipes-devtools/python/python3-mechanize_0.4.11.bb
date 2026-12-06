SUMMARY = "Stateful, programmatic web browsing"
HOMEPAGE = "https://github.com/python-mechanize/mechanize"
LICENSE = "BSD-3-Clause"
LIC_FILES_CHKSUM = "file://COPYRIGHT;md5=320539bf8938310624c540ee2647883f \
                    file://LICENSE;md5=621053d4e9daec9454e15e60fe40214f"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "544d1e5c97a03f20e726551fea80b5fe46db720491746923e89c9c6960c4b7e8"
SRC_URI += "file://run-ptest"

inherit pypi setuptools3 ptest-python-pytest

PACKAGECONFIG ?= "binarytest fast"
PACKAGECONFIG[binarytest] = ",,,python3-html5-parser python3-lxml"
PACKAGECONFIG[fast] = ",,,python3-html5-parser"

RDEPENDS:${PN} += "python3-html5lib"

RDEPENDS:${PN}-ptest += "\
    python3-service-identity \
    python3-six \
    python3-twisted \
"

PTEST_PYTEST_DIR = "test"

do_install_ptest:append() {
    install -m 0644 ${S}/run_tests.py ${D}${PTEST_PATH}/
    install -d ${D}${PTEST_PATH}/test-tools ${D}${PTEST_PATH}/mechanize \
        ${D}${PTEST_PATH}/examples/forms
    install -m 0644 ${S}/test-tools/*.py ${D}${PTEST_PATH}/test-tools/
    install -m 0644 ${S}/mechanize/*.py ${D}${PTEST_PATH}/mechanize/
    install -m 0644 ${S}/examples/forms/example.html ${D}${PTEST_PATH}/examples/forms/
}
