SUMMARY = "An unofficial Dynalite DyNET interface creating devices."
HOMEPAGE = "https://github.com/ziv1234/python-dynalite-devices"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE.md;md5=faa1c3d6d578e37f941055bc27cc6a3b"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI = "git://github.com/ziv1234/python-dynalite-devices.git;protocol=https;tag=v${PV};nobranch=1"
SRCREV = "04d7e316a99d2c3ce9944ccd545202db4687d6bf"

inherit setuptools3 ptest-python-pytest

RDEPENDS:${PN}-ptest += "python3-pytest-asyncio"
