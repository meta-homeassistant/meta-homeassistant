SUMMARY = "Cisco Meraki Dashboard API library"
HOMEPAGE = "https://github.com/meraki/dashboard-api-python"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=34f3ba4e7dae46d2d691e7b414e2fc81"

SRC_URI[sha256sum] = "f066d60b17ee234e003067fd5034c66380a962e87c55eaa9e1df324e5656fd96"

inherit pypi python_hatchling

RDEPENDS:${PN} += "python3-httpx"
