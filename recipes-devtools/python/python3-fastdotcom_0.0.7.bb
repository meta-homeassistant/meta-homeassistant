SUMMARY = "Python API for testing internet speed on Fast.com"
HOMEPAGE = "https://github.com/nkgilley/fast.com"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=e6a600fd5e1d9cbde2d983680233ad02"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "a3343477508822c30e76f2bd521467af67367e62339197298d9ae36637e79272"

inherit pypi setuptools3

RDEPENDS:${PN} += "\
    python3-icmplib (>=3.0.0) \
    python3-requests (>=2.0) \
"
