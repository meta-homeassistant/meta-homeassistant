SUMMARY = "Standard library aifc redistribution. "dead battery"."
HOMEPAGE = "https://github.com/youknowone/python-deadlib"
LICENSE = "PSF-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=4e3cd541391435e0a82da0f9f489e85f"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI = "git://github.com/youknowone/python-deadlib.git;protocol=https;branch=main \
           file://run-ptest \
"
SRCREV = "eb2588610750b9c687d417e72a743314edb107df"
S = "${UNPACKDIR}/${BP}/aifc"

inherit python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} = "\
    python3-audioop-lts \
    python3-standard-chunk \
"

RDEPENDS:${PN}-ptest += "python3-tests"
