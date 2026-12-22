SUMMARY = "Python library for Roborock vacuums"
HOMEPAGE = "https://github.com/python-roborock/python-roborock"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=3b83ef96387f14655fc854ddc3c6bd57"

SRC_URI[sha256sum] = "8c9fc0e37a923e0a0b2979460b6bb058318fad41e36c801fadf370f094eb1abe"

PYPI_PACKAGE = "python_roborock"

inherit pypi python_hatchling

RDEPENDS:${PN} += "\
    python3-aiohttp (>=3.8.2) \
    python3-aiomqtt (>=2.5.0) \
    python3-asyncio \
    python3-compression \
    python3-construct (>=2.10.57) \
    python3-json \
    python3-logging \
    python3-netclient \
    python3-paho-mqtt (>=1.6.1) \
    python3-protobuf (>=6.31.1) \
    python3-pycryptodome (>=3.18) \
    python3-pyrate-limiter (>=4.0.0) \
    python3-statistics \
    python3-vacuum-map-parser-roborock \
"
