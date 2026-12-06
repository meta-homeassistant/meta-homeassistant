SUMMARY = "A library interfacing to the Abode home security system"
HOMEPAGE = "https://github.com/jaraco/jaraco.abode"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=1aeae65f25a15b1e46d4381f2f094e0a"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "3270a5344fbe1a17460f615ae72236efe545ad9ec63cce85c18fcb8acdf8fd94"

DEPENDS = "\
    python3-coherent-licensed-native \
    python3-setuptools-scm-native \
"

inherit pypi python_setuptools_build_meta ptest-python-pytest

do_install_ptest:append() {
    install -m 0644 ${S}/conftest.py ${D}${PTEST_PATH}/
}

RDEPENDS:${PN} = "\
    python3-bx-py-utils \
    python3-colorlog (>=3.0.1) \
    python3-importlib-resources (>=5.10) \
    python3-jaraco-classes \
    python3-jaraco-context \
    python3-jaraco-functools (>=3.6) \
    python3-jaraco-itertools \
    python3-jaraco-net (>=9) \
    python3-keyring \
    python3-lomond (>=0.3.3) \
    python3-more-itertools \
    python3-platformdirs \
    python3-requests (>=2.12.4) \
    python3-requests-toolbelt \
"

RDEPENDS:${PN}-ptest += "python3-pytest-responses"
