SUMMARY = "Read data from GoodWe inverter via local network"
HOMEPAGE = "https://github.com/marcelblijleven/goodwe"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=1e510f973b16ceb41507167a31a34684"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

DEPENDS += "python3-wheel-native"

SRC_URI = "git://github.com/marcelblijleven/goodwe.git;branch=master;protocol=https"
SRCREV = "66dfcdd9cd947bfd799f2bddb40b4e05ba9db6f6"

inherit python_setuptools_build_meta ptest-python-pytest
