SUMMARY = "Cryptographic library for Python (Cryptodome namespace)"
DESCRIPTION = "PyCryptodomex is PyCryptodome installed under the Cryptodome \
package name, independent of the old PyCrypto library. PyCryptodome 4.x \
is only released as pycryptodome (Crypto namespace); the 3.x branch of \
pycryptodomex still gets security fixes, and packages such as reolink-aio \
import Cryptodome."
HOMEPAGE = "https://www.pycryptodome.org"
LICENSE = "BSD-2-Clause AND Unlicense"
LIC_FILES_CHKSUM = "file://LICENSE.rst;md5=29242a70410a4eeff488a28164e7ab93"

# Submitted to meta-python, drop this recipe once it is available there:
# https://lore.kernel.org/all/20261222-to-meta-python-v1-0-c8dba9241292@roosesweb.de/
SRC_URI[sha256sum] = "e4dbc29e2575365d15e272f769329106277649aea081e2119cf43d66950f8f8f"

inherit pypi python_setuptools_build_meta

CVE_PRODUCT = "pycryptodome:pycryptodome pycryptodome:pycryptodomex"

RDEPENDS:${PN} += "\
    python3-cffi \
    python3-ctypes \
"

PACKAGES =+ "${PN}-tests"

FILES:${PN}-tests = " \
    ${PYTHON_SITEPACKAGES_DIR}/Cryptodome/SelfTest/ \
"

RDEPENDS:${PN}-tests += "\
    python3-unittest \
"

BBCLASSEXTEND = "native nativesdk"
