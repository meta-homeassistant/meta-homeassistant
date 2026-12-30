SUMMARY = "Extract KNX projects and parse the underlying XML"
HOMEPAGE = "https://github.com/XKNX/xknxproject"
LICENSE = "GPL-2.0-only"
LIC_FILES_CHKSUM = "file://LICENSE;md5=b234ee4d69f5fce4486a80fdaf4a4263"

# The PyPI sdist lacks the resources of the tests.
SRC_URI = "git://github.com/XKNX/xknxproject.git;protocol=https;branch=main;tag=${PV}"
SRCREV = "96e7b0a42f0a8e14a3724e5731c09e3858d335be"

inherit python_setuptools_build_meta ptest-python-pytest

PTEST_PYTEST_DIR = "test"

RDEPENDS:${PN} += "\
    python3-compression \
    python3-html \
    python3-logging \
    python3-pyzipper (>=0.3.6) \
    python3-striprtf (>=0.0.26) \
    python3-xml \
"

# The pytest configuration lives in pyproject.toml.
do_install_ptest:append() {
    install -m 0644 ${S}/pyproject.toml ${D}${PTEST_PATH}/
}
