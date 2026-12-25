SUMMARY = "AsyncSSH: Asynchronous SSHv2 client and server library"
HOMEPAGE = "https://pypi.org/project/asyncssh/"
LICENSE = "EPL-2.0 AND GPL-2.0-or-later"
LIC_FILES_CHKSUM = "file://COPYRIGHT;md5=a3d68919d4bc3d853512d45cbd1cc345 \
                    file://LICENSE;md5=2dd765ca47a05140be15ebafddbeadfe \
                    "
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "efcd36e9b35f79873535b06444a7c9b0a3c61d97081b208c7fdd3fd8a40f1eca"

inherit pypi python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} = "python3-cryptography (>=48.0.1) python3-typing-extensions (>=4.0.0)"
