SUMMARY = "This is a fork of pubnub when it still had an MIT license"
HOMEPAGE = "https://github.com/bdraco/freenub"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=075824fb5a6827c1707eff27a4b6a621"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

# The PyPI sdist lacks the tests.
SRC_URI = "\
    git://github.com/bdraco/freenub.git;protocol=https;branch=main;tag=v${PV} \
    file://0001-Use-pycryptodome-instead-of-pycryptodomex.patch \
    file://test_crypto.py \
"
SRCREV = "e3f3dd06e2002a65177f166308a1d61e85829167"

inherit python_poetry_core ptest-python-pytest

do_install_ptest:append() {
    install -m 0644 ${UNPACKDIR}/test_crypto.py ${D}${PTEST_PATH}/
}

RDEPENDS:${PN} = "\
    python3-aiohttp (>=3.9.5) \
    python3-cbor2 (>=5.6.4) \
    python3-pycryptodome (>=3.3) \
    python3-requests (>=2.4) \
"
