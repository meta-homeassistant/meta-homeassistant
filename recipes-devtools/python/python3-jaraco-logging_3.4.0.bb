SUMMARY = "Support for Python logging facility"
HOMEPAGE = "https://github.com/jaraco/jaraco.logging"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=1aeae65f25a15b1e46d4381f2f094e0a"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS = "\
    python3-coherent-licensed-native \
    python3-setuptools-scm-native \
"

SRC_URI[sha256sum] = "e7d6dc8368477ce69eb1d6ed851d805896a1ca942ce3fd1773580311b0b775fb"

inherit pypi python_setuptools_build_meta

RDEPENDS:${PN} += "python3-tempora"
