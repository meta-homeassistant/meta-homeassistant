SUMMARY = "Python library to interact with eQ-3 Bluetooth Smart thermostats"
HOMEPAGE = "https://github.com/eulemitkeule/eq3btsmart"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE.md;md5=bf5fb2a10583f6fee2a78fd69b9452ae"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI = "git://github.com/EuleMitKeule/eq3btsmart.git;protocol=https;tag=${PV};nobranch=1"
SRCREV = "a2c8c06f0a206aca6744dde5c0120ff63a490e07"

inherit python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} += "\
    python3-bleak \
    python3-bleak-retry-connector \
    python3-construct-typing \
"

RDEPENDS:${PN}-ptest += "python3-pytest-asyncio"
