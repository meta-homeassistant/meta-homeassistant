SUMMARY = "pyaprilaire is a library to interact with Aprilaire thermostats."
HOMEPAGE = "https://github.com/chamberlain2007/pyaprilaire"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=4b880a0c262aeacbae1722b00b7de60f"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "7b58d13fdf1937153d7e451e204d74fb6ad8a67ab274a9c072c45e30dd1e8e36"

DEPENDS += "python3-wheel-native"

inherit pypi python_setuptools_build_meta

RDEPENDS:${PN} = "python3-crc"
