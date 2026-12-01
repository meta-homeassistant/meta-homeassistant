SUMMARY = "Aussie Broadband API module"
HOMEPAGE = "https://github.com/yaleman/pyaussiebb"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=f84fdac7ad977505bc14b523db5af7f7"

DEPENDS += "\
    python3-pdm-backend-native \
    python3-pdm-native \
"

SRC_URI[sha256sum] = "7771fe856d189f00a9e7de9614dffb74649cdf0b25d3422826b47eba07021bff"
SRC_URI += "file://run-ptest"

inherit pypi python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} = "\
    python3-aiohttp \
    python3-pydantic \
    python3-requests \
"

RDEPENDS:${PN}-ptest += "python3-pytest-asyncio"

do_install_ptest:append() {
    install -m 0644 ${S}/pyproject.toml ${D}${PTEST_PATH}/
}
