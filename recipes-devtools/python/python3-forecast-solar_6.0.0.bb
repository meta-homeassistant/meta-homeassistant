SUMMARY = "Asynchronous Python client for getting forecast solar information"
HOMEPAGE = "https://github.com/home-assistant-libs/forecast_solar"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=3b32893bb58475a5fc11ecaf8f9fe064"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "287a145c8f553db466d5fe44ad043b7ec01e3a1b5368b1e0fc44702c53061a20"

inherit pypi python_uv_build

RDEPENDS:${PN} = "\
    python3-aiohttp (>=3.14.0) \
    python3-yarl (>=1.24.2) \
"
