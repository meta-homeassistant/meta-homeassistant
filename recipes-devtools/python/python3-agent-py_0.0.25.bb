SUMMARY = "A python wrapper around the Agent REST API."
HOMEPAGE = "https://github.com/ispysoftware/agent-py"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE.md;md5=4307adfb48e9af7d15224db7286b4f40"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "135231bc6413a89c534df8f4ca065d4c14b17a3263d7f36e9920d7dca601fd42"

inherit pypi setuptools3

RDEPENDS:${PN} += "python3-aiohttp"
