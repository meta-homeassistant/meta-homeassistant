SUMMARY = "Makes 'import orjson' use meteorjson"
DESCRIPTION = "Installs a startup (.pth) hook that redirects every import \
of orjson to meteorjson, the patched fork of orjson, including the \
imports inside other packages."
HOMEPAGE = "https://pypi.org/project/meteorjson-orjson/"
LICENSE = "MPL-2.0"
LIC_FILES_CHKSUM = "file://_meteorjson_orjson/__init__.py;beginline=1;endline=1;md5=dac675beff0095248c84229fa957e7cd"

# Submitted to meta-python, drop this recipe once it is available there:
# https://lore.kernel.org/all/20261222-to-meta-python-v1-0-c8dba9241292@roosesweb.de/
SRC_URI[sha256sum] = "b43973a9496bf1c36de33bd3a065e1031f2fc6e3c6779024d774e8c3ba02a652"

PYPI_PACKAGE = "meteorjson_orjson"

inherit pypi python_uv_build

FILES:${PN} += "${PYTHON_SITEPACKAGES_DIR}/meteorjson_orjson_startup.*"

RDEPENDS:${PN} += "python3-meteorjson"
