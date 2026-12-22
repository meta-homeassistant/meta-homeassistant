SUMMARY = "A library with modules for working with Zabbix (Zabbix API, Zabbix sender, Zabbix get)"
HOMEPAGE = "https://github.com/zabbix/python-zabbix-utils"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=710a016c654729e2084ef6ac8b242c7f"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "824facd0f87ddb57397528b2c9568036f394f8fc88a4709ec92f15a0a8b6f14f"

inherit pypi setuptools3

RDEPENDS:${PN} += "python3-aiohttp"
