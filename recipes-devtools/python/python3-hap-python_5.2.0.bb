SUMMARY = "HomeKit Accessory Protocol implementation in python"
HOMEPAGE = "https://github.com/ikalchev/HAP-python"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=9a7f7961e2e1d54a12aca53beeb18701"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI = "git://github.com/ikalchev/HAP-python.git;protocol=https;branch=master;tag=v${PV}"
SRCREV = "13569343833e67547366ef3f5db183c47ba7baab"

inherit python_setuptools_build_meta ptest-python-pytest

PACKAGECONFIG ?= "qrcode"
PACKAGECONFIG[qrcode] = ",,,python3-base36 python3-pyqrcode"

RDEPENDS:${PN} += "\
    python3-async-timeout \
    python3-chacha20poly1305-reuseable \
    python3-cryptography \
    python3-h11 \
    python3-orjson (>=3.7.2) \
    python3-zeroconf (>=0.36.2) \
"

RDEPENDS:${PN}-ptest += "\
    python3-pyqrcode \
    python3-pytest-asyncio \
    python3-pytest-timeout \
"
