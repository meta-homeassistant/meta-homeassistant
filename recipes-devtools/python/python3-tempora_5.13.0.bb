SUMMARY = "Objects and routines pertaining to date and time (tempora)."
HOMEPAGE = "https://github.com/jaraco/tempora"
LICENSE = "Apache-2.0"
# nooelint: oelint.var.licenseremotefile - This recipe does not have a remote license file as it provides a generated image
LIC_FILES_CHKSUM = "file://${COREBASE}/meta/files/common-licenses/Apache-2.0;md5=89aea4e17d99a7cacdbeed46a0096b10"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI += "file://0001-pyproject.toml-allow-building-with-flit_core-4.patch"
SRC_URI[sha256sum] = "1e6fe03d8c9ccec557e58f18bf3743e6c1a7b09b32bcda07b73be233ef5b24c1"

inherit pypi python_flit_core ptest-python-pytest

RDEPENDS:${PN} = "\
    python3-dateutil \
    python3-jaraco-collections \
    python3-jaraco-context \
    python3-jaraco-functools \
    python3-typing-extensions \
"

RDEPENDS:${PN}-ptest += "\
    python3-freezegun \
    python3-pytest-freezer \
"
