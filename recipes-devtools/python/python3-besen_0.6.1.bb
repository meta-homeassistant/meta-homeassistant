SUMMARY = "Async Python client for Besen EV chargers over Bluetooth and local UDP"
HOMEPAGE = "https://github.com/moryoav/py-besen"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=747b9d65822b1f178bd0f6501f0791f4"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS += "python3-wheel-native"

SRC_URI[sha256sum] = "066b9c0d98a3fd07f1b56e5896d5a6b9adce64d5f9774f92c738801845967d30"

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
