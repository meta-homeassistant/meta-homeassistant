SUMMARY = "Fast serialization library on top of dataclasses"
HOMEPAGE = "https://github.com/Fatal1ty/mashumaro"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=e7bdee652937974f23d94be386c358bd"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI = "git://github.com/Fatal1ty/mashumaro.git;protocol=https;branch=master;tag=v${PV}"
SRCREV = "005ee9054c416d34916066d77c06337bbf17c203"

inherit python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} += "\
    python3-typing-extensions (>=4.14.0) \
    python3-zoneinfo \
"

RDEPENDS:${PN}-ptest += "\
    python3-ciso8601 \
    python3-msgpack \
    python3-orjson \
    python3-pendulum \
    python3-pytest-mock \
    python3-pyyaml \
    python3-tomli-w \
    python3-tzdata \
"

do_install_ptest:append() {
    install -d ${D}${PTEST_PATH}/web/docs
    install -m 0644 ${S}/web/build.py ${D}${PTEST_PATH}/web/
    install -m 0644 ${S}/web/docs/*.md ${D}${PTEST_PATH}/web/docs/
}
