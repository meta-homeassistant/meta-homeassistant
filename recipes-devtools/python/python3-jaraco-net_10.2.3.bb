SUMMARY = "Networking tools by jaraco"
HOMEPAGE = "https://github.com/jaraco/jaraco.net"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=141643e11c48898150daa83802dbc65f"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS = "python3-setuptools-scm-native"

SRC_URI[sha256sum] = "ff38140aaf0eb632a632bed93288bc1d127887cc9971c459ecf8268b13e67c18"

inherit pypi python_setuptools_build_meta ptest-python-pytest

do_install:append() {
    # externalsrc exposes WORKDIR here; it must not be installed as package data.
    rm -rf ${D}${PYTHON_SITEPACKAGES_DIR}/oe-workdir
    rm -rf ${D}${PYTHON_SITEPACKAGES_DIR}/build
}

RDEPENDS:${PN} = "\
    python3-autocommand \
    python3-beautifulsoup4 \
    python3-dateutil \
    python3-feedparser \
    python3-icmplib  \
    python3-jaraco-collections \
    python3-jaraco-email \
    python3-jaraco-functools \
    python3-jaraco-logging \
    python3-jaraco-text \
    python3-jsonpickle \
    python3-keyring (>=0.6) \
    python3-mechanize \
    python3-more-itertools \
    python3-path (>=16.6) \
    python3-pathvalidate \
    python3-requests \
"

RDEPENDS:${PN}-ptest += "\
    python3-pytest-cov \
    python3-pytest-responses \
"
