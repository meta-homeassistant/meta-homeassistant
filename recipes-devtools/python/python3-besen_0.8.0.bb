SUMMARY = "Async Python client for Besen EV chargers over Bluetooth and local UDP"
HOMEPAGE = "https://github.com/moryoav/py-besen"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=747b9d65822b1f178bd0f6501f0791f4"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS += "python3-wheel-native"

SRC_URI[sha256sum] = "f9623b9d910e02344c631dd8eadcb3356a45eb098bff7e840ffa841b6d5900f8"

inherit pypi python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} += "\
    python3-bleak-retry-connector (>=3.10.0) \
"

RDEPENDS:${PN}-ptest += "\
    python3-pytest-asyncio (>=0.23.0) \
    python3-pytest-cov \
"

do_install_ptest:append() {
    install ${S}/pyproject.toml ${D}${PTEST_PATH}/
}
