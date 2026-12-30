SUMMARY = "Detect a bad power supply on Raspberry Pi"
HOMEPAGE = "https://github.com/shenxn/rpi-bad-power"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=edc14750c3b3ffd0a85e263fb32b18cf"

SRC_URI[sha256sum] = "8d9f6e2c3a4f213e4c61acf618880d6fd2a384fe26b4f35a64a9fdfa3a38d079"

DEPENDS += "python3-wheel-native"

PYPI_PACKAGE_SDIST = "rpi-bad-power"

inherit pypi python_setuptools_build_meta

RDEPENDS:${PN} += "python3-logging"
