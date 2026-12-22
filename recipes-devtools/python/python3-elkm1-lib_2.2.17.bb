SUMMARY = "Library for interacting with ElkM1 alarm/automation panel."
HOMEPAGE = "https://github.com/gwww/elkm1"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENCE;md5=34a0716df7fee7be0603abfdd3bf023c"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "915dd7415a89adea40cd7ec6dbde7e34578c519de564af00a833b2cb42801c8a"

inherit pypi python_hatchling ptest-python-pytest

RDEPENDS:${PN} += "python3-pyserial-asyncio-fast (>=0.11)"

RDEPENDS:${PN}-ptest += "\
    python3-attrs \
    python3-pytest-asyncio \
"

PTEST_PYTEST_DIR = "test"

do_install_ptest:append() {
    install ${S}/pyproject.toml ${D}${PTEST_PATH}/
}
