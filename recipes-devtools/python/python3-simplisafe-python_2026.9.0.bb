SUMMARY = "A Python3, async interface to the SimpliSafe API"
HOMEPAGE = "https://github.com/bachya/simplisafe-python"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=7f1047293ee76cb6043a1a4cfc6a4e44"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "20aa198aec4bd242810f506edea9d8423dc07eac252610c6fba6a9fb237f02a1"

inherit pypi python_poetry_core

RDEPENDS:${PN} = "\
    python3-aiohttp (>=3.9.0b0) \
    python3-backoff (>=1.11.1) \
    python3-certifi (>=2023.07.22) \
    python3-multidict (>=6.0.5) \
    python3-voluptuous (>=0.11.7) \
    python3-websockets (>=8.1) \
    python3-yarl (>=1.9.2) \
"
