SUMMARY = "E-mail facilities by jaraco"
HOMEPAGE = "https://github.com/jaraco/jaraco.email"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=141643e11c48898150daa83802dbc65f"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS = "python3-setuptools-scm-native"

SRC_URI[sha256sum] = "7ccef35e223bc626e09832485cb0cd9dc692504ee127070a33f61391fe0f4921"

inherit pypi python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} += "\
    python3-aiosmtpd \
    python3-jaraco-collections \
    python3-jaraco-text (>=1.3) \
    python3-keyring \
"

RDEPENDS:${PN}-ptest += "\
    python3-pytest-cov \
"

PYPI_PACKAGE_SDIST = "jaraco.email"

do_install:append() {
    # externalsrc exposes WORKDIR here; it must not be installed as package data.
    rm -rf ${D}${PYTHON_SITEPACKAGES_DIR}/oe-workdir
}
