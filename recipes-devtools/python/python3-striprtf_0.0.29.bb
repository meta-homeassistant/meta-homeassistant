SUMMARY = "Simple library to convert RTF to text"
HOMEPAGE = "https://github.com/joshy/striprtf"
LICENSE = "BSD-3-Clause"
LIC_FILES_CHKSUM = "file://LICENSE;md5=7f34550ca55dff99b9d50c5b28f4c266"

DEPENDS += "python3-hatch-vcs-native"

# Submitted to meta-python, drop this recipe once it is available there:
# https://lore.kernel.org/all/20261223-to-meta-python-v2-0-e9ce0caf087a@roosesweb.de/
#
# The PyPI sdist lacks the tests.
SRC_URI = "git://github.com/joshy/striprtf.git;protocol=https;branch=master;tag=v${PV}"
SRCREV = "6365066867a5d94dff6d2d534e01138d34550d45"

inherit python_hatchling ptest-python-pytest

# RTF files use code pages such as cp936
RDEPENDS:${PN} += "python3-codecs"
