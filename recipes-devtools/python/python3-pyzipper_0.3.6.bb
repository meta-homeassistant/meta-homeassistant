SUMMARY = "Replacement for zipfile that reads and writes AES encrypted zip files"
HOMEPAGE = "https://github.com/danifus/pyzipper"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=4a6ce89f8836606b2fa79b7d8e898868"

# Submitted to meta-python, drop this recipe once it is available there:
# https://lore.kernel.org/all/20261222-to-meta-python-v1-0-c8dba9241292@roosesweb.de/
SRC_URI[sha256sum] = "0adca90a00c36a93fbe49bfa8c5add452bfe4ef85a1b8e3638739dd1c7b26bfc"

inherit pypi python_setuptools_build_meta

RDEPENDS:${PN} += "\
    python3-compression \
    python3-pycryptodomex \
"
