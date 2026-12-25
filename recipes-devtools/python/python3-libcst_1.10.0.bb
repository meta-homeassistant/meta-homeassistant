SUMMARY = "A concrete syntax tree with AST-like properties"
HOMEPAGE = "https://github.com/Instagram/LibCST"
LICENSE = "MIT"

LIC_FILES_CHKSUM = "\
    file://LICENSE;md5=25472fa3e2e493916c6944877a116db7 \
    file://native/libcst/LICENSE;md5=ae79e563b8a09c8fc37978f18dbaa640 \
    file://native/libcst_derive/LICENSE;md5=bb0bb1a5e064e5019d855a2d28147544 \
"

SRC_URI[sha256sum] = "3d0a2a2aaee4eb5f70eba9339284a67cc48d1fc7d680a081c2b5075472a58222"

DEPENDS += "python3-setuptools-scm-native python3-wheel-native"

require ${BPN}-crates.inc

inherit pypi python_setuptools3_rust cargo-update-recipe-crates

RDEPENDS:${PN} += "python3-pyyaml-ft"
