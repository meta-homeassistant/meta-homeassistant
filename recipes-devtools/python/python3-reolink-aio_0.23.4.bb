SUMMARY = "Reolink NVR and camera API library"
HOMEPAGE = "https://github.com/starkillerOG/reolink_aio"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=b87996612e5f88515ada80c5c7a1aecd"

SRC_URI += "\
    file://0001-Use-pycryptodome-instead-of-pycryptodomex.patch \
    file://0002-tests-adapt-test_baichuan_utf8_length-to-the-connect.patch \
    file://test_aes.py \
"
SRC_URI[sha256sum] = "22d6ce434f032a6ad684176085b3253fc4026846e3a7262d1e7fbd0776db1f25"

PYPI_PACKAGE = "reolink_aio"

inherit pypi setuptools3 ptest-python-pytest

do_install_ptest:append() {
    # Needs a camera
    rm ${D}${PTEST_PATH}/tests/test.py
    install -m 0644 ${UNPACKDIR}/test_aes.py ${D}${PTEST_PATH}/
}

RDEPENDS:${PN} += "\
    python3-aiohttp \
    python3-aiortsp \
    python3-asyncio \
    python3-compression \
    python3-logging \
    python3-meteorjson \
    python3-netclient \
    python3-pycryptodome \
    python3-statistics \
    python3-typing-extensions \
    python3-xml \
"
