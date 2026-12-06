SUMMARY = "Pairwise test combinations generator"
HOMEPAGE = "https://github.com/thombashi/allpairspy"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE.txt;md5=6619f4035f6868400ad0151496506725"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "f69d31a3b56eee119d1ec6063e9c732dd44fbba352ef738cb22d9699fc4009fe"

inherit pypi python_setuptools_build_meta ptest-python-pytest
