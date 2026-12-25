SUMMARY = "Python API for interacting with Glances"
HOMEPAGE = "https://github.com/home-assistant-ecosystem/python-glances-api"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=2755c7445ae030bc6acadf229a953ad0"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "ec9860d993bbe705c28f1fe4829bbfb38dfb6098f87386affd494af3e0d48ecc"

inherit pypi python_poetry_core

RDEPENDS:${PN} = "\
    python3-httpx (>=0.28) \
"
