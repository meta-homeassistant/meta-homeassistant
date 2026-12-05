SUMMARY = "jaraco.itertools"
HOMEPAGE = "https://github.com/jaraco/jaraco.itertools"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=1aeae65f25a15b1e46d4381f2f094e0a"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS += "\
    python3-coherent-licensed-native \
    python3-setuptools-scm-native \
"

SRC_URI[sha256sum] = "06c8727afcad659e29ce78773870428500f4daf6f13b9c2f5154ddb21cbca90d"

inherit pypi python_setuptools_build_meta

RDEPENDS:${PN} = "\
    python3-inflect \
    python3-more-itertools (>=4.0.0) \
"
