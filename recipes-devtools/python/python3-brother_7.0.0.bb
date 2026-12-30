SUMMARY = "Python wrapper for getting data from Brother laser and inkjet printers via SNMP."
HOMEPAGE = "https://github.com/bieniu/brother"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=1e506a4eaa03b7d260c571595271a50f"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "ad8a3597df15bcece6165c310e33b3f1631aa5c81d40661a058982cea3d3a858"

inherit pypi python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} += "\
    python3-dacite (>=1.7.0) \
    python3-pyasn1 (>=0.6.4) \
    python3-pysnmp (>=7.1.27) \
    python3-tenacity (>=9.0.0) \
"
