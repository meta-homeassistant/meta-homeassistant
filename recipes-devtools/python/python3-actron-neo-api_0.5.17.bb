SUMMARY = "Python API wrapper for the Actron Air API, supporting Neo and Que systems."
HOMEPAGE = "https://github.com/kclif9/actronneoapi"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=ac677477c99ffc6783a1a7f35b2548a8"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS = "python3-hatch-vcs-native"
SRC_URI[sha256sum] = "abfdc5b22fa34960cf7a75a5f199412d9c865e9be10565229ddbcca64d93fdda"

inherit pypi python_hatchling ptest-python-pytest

RDEPENDS:${PN} = "\
    python3-aiohttp (>=3.8.0) \
    python3-aiomqtt (>=2.0.0) \
    python3-pydantic (>=2.0.0) \
"

RDEPENDS:${PN}-ptest += "\
    python3-pytest-asyncio \
    python3-pytest-cov \
"
