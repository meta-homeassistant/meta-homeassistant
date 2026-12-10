SUMMARY = "The Cython language"
HOMEPAGE = "https://pypi.org/project/Cython/"
# nooelint: oelint.var.order.DESCRIPTION
DESCRIPTION = "Cython is a language specially designed for writing Python extension modules. \
It's designed to bridge the gap between the nice, high-level, easy-to-use world of Python \
and the messy, low-level world of C."
SECTION = "devel/python"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE.txt;md5=61c3ee8961575861fa86c7e62bc9f69c"

SRC_URI[sha256sum] = "e0e45989e821bef6aa9ae15c7d583ab5e055f7406c4b3624e49e06d24e90375a"

inherit pypi setuptools3 cython

SRC_URI += "file://0001-Replace-not-predictable-build-path-prefix-with-hardc.patch"

# Cython 3.3 races when it builds itself in parallel: setuptools runs
# cythonize in threads and Cython keeps global state, which fails
# intermittently (https://github.com/cython/cython/issues/7997, not fixed
# in 3.3.1). Build serially until upstream fixes it.
PARALLEL_MAKE = ""

# No need to depend on self
# nooelint: oelint.var.order.DEPENDS
DEPENDS:remove = "python3-cython-native"

do_install:append() {
    # rename scripts that would conflict with the Python 2 build of Cython
    mv ${D}${bindir}/cython ${D}${bindir}/cython3
    mv ${D}${bindir}/cythonize ${D}${bindir}/cythonize3
    mv ${D}${bindir}/cygdb ${D}${bindir}/cygdb3
}

# nooelint: oelint.vars.overrideappend
RDEPENDS:${PN}:class-target += "\
    python3-misc \
    python3-netserver \
    python3-pkgutil \
    python3-pyparsing \
    python3-setuptools \
    python3-shell \
    python3-xml \
"

# nooelint: oelint.vars.overrideappend
RDEPENDS:${PN}:class-nativesdk += "\
    nativesdk-python3-misc \
    nativesdk-python3-netserver \
    nativesdk-python3-pkgutil \
    nativesdk-python3-pyparsing \
    nativesdk-python3-setuptools \
    nativesdk-python3-shell \
    nativesdk-python3-xml \
"

BBCLASSEXTEND = "native nativesdk"
