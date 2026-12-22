SUMMARY = "Simple library to convert RTF to text"
HOMEPAGE = "https://github.com/joshy/striprtf"
LICENSE = "BSD-3-Clause"
LIC_FILES_CHKSUM = "file://LICENSE;md5=7f34550ca55dff99b9d50c5b28f4c266"

# Submitted to meta-python, drop this recipe once it is available there:
# https://lore.kernel.org/all/20261222-to-meta-python-v1-0-c8dba9241292@roosesweb.de/
SRC_URI[sha256sum] = "5a822d075e17417934ed3add6fc79b5fc8fb544fe4370b2f894cdd28f0ddd78e"

inherit pypi python_hatchling

DEPENDS += "python3-hatch-vcs-native"
