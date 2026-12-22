SUMMARY = "API to interact with an OpenThread border router via its REST API"
HOMEPAGE = "https://github.com/home-assistant-libs/python-otbr-api"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=5a588bcbe30e4d6b149fa57244eede5e"

# The PyPI sdist lacks the conftest.py of the tests.
SRC_URI = "git://github.com/home-assistant-libs/python-otbr-api.git;protocol=https;branch=main;tag=${PV}"
SRCREV = "9b796dbe2fab6b3e49a0a0fef140f8da7748cf54"

inherit python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} += "\
    python3-aiohttp \
    python3-bitstruct \
    python3-cryptography \
    python3-json \
    python3-typing-extensions \
    python3-voluptuous \
"

RDEPENDS:${PN}-ptest += "python3-pytest-asyncio"

# The pytest configuration lives in pyproject.toml.
do_install_ptest:append() {
    install -m 0644 ${S}/pyproject.toml ${D}${PTEST_PATH}/
}
