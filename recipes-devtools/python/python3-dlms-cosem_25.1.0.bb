SUMMARY = "A Python library for DLMS/COSEM"
HOMEPAGE = "https://github.com/pwitab/dlms-cosem"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=25a7af7c07d944197cd741d316b9f38f"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI = "git://github.com/u9n/dlms-cosem.git;protocol=https;tag=${PV};nobranch=1"
SRCREV = "73eae8a0a0ec28b455181ffeda7f90293662cdb7"

inherit setuptools3 ptest-python-pytest

RDEPENDS:${PN} += "\
    python3-asn1crypto (>=1.4.0) \
    python3-attrs (>=22.2.0) \
    python3-cryptography (>=35.0.0) \
    python3-dateutil (>=2.8.1) \
    python3-pyserial (>=3.5) \
    python3-structlog (>=22.1.0) \
    python3-typing-extensions (>=3.10) \
"

RDEPENDS:${PN}-ptest += "python3-pytest python3-pytest-cov python3-pytest-sugar"

do_configure:prepend() {
    # The 25.1.0 tag still reports 24.1.0 in setup.py.
    sed -i 's/^VERSION = ".*"/VERSION = "${PV}"/' ${S}/setup.py
}
