SUMMARY = "Asynchronous KNX library"
HOMEPAGE = "https://github.com/XKNX/xknx"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=838c366f69b72c5df05c96dff79b35f2"

SRC_URI[sha256sum] = "8e1e5e084adca05a0008f6dcf9b4ba6ab966616d4ecf343288a5a3c50662b619"

inherit pypi python_setuptools_build_meta

RDEPENDS:${PN} += "\
    python3-asyncio \
    python3-cryptography (>=35.0.0) \
    python3-ifaddr (>=0.1.7) \
    python3-json \
    python3-logging \
    python3-xml \
"
