SUMMARY = "Async-first pure-Python client for AnyList, reconstructed from the official web application"
HOMEPAGE = "https://github.com/BookCatKid/aioanylist"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=92dadc14d1851ede69db9f36eec8b79a"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "d78bc44f9a60d3350c8961e02f8ea73a7cfde3e7e5fed92bf648ef14210a622f"

inherit pypi python_setuptools_build_meta

RDEPENDS:${PN} = "\
    python3-aiohttp (>=3.10) \
    python3-protobuf (>=5.27) \
"
