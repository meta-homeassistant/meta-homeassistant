SUMMARY = "Discover, connect and control Gree based minisplit systems"
HOMEPAGE = "https://github.com/cmroche/greeclimate"
LICENSE = "GPL-3.0-only"
LIC_FILES_CHKSUM = "file://LICENSE.txt;md5=e49f4652534af377a713df3d9dec60cb"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI = "git://github.com/cmroche/greeclimate;protocol=https;tag=v${PV};branch=master"
SRCREV = "eaca8ca4a204c2095618526af0c8d94f9f6391a1"

inherit setuptools3 ptest-python-pytest

RDEPENDS:${PN} += "\
    python3-ifaddr (>=0.2.0) \
    python3-pycryptodome (>=3.24) \
"

RDEPENDS:${PN}-ptest:append = " \
    python3-pytest-asyncio \
"

do_install_ptest:append() {
    # asyncio_mode = auto lives in the [tool:pytest] section of setup.cfg
    install -m 0644 ${S}/setup.cfg ${D}${PTEST_PATH}/
    # the emulator tests load the example emulator configurations
    install -d ${D}${PTEST_PATH}/examples
    install -m 0644 ${S}/examples/*.json ${D}${PTEST_PATH}/examples/
    # the emulator catalog tests check docs/HIDS.md against the device catalog
    install -d ${D}${PTEST_PATH}/docs
    install -m 0644 ${S}/docs/HIDS.md ${D}${PTEST_PATH}/docs/
    # test_release checks upstream's .github/scripts/validate-release.py with
    # git; it tests their release tooling, not the library
    rm -f ${D}${PTEST_PATH}/tests/test_release.py
}
