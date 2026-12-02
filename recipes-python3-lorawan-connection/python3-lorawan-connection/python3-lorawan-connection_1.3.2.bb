SUMMARY = "Backend-neutral LoRaWAN events and device collections for Python."
HOMEPAGE = "https://github.com/home-assistant-libs/lorawan-connection"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=3b83ef96387f14655fc854ddc3c6bd57"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "f0c4bbd4ab7b17ed02dad7d47d7d9e30cdcd58b1febfe0243cfda75ee7cf13c7"

inherit pypi python_hatchling ptest-python-pytest

PACKAGECONFIG ??= "chirpstack tts"
PACKAGECONFIG[chirpstack] = ",,,python3-chirpstack-api (>=4.19.0)"
PACKAGECONFIG[tts] = ",,,python3-grpcio (>=1.84.4) python3-protobuf (>=6.31)"

RDEPENDS:${PN}-ptest += "\
    python3-pytest-asyncio \
    python3-pytest-cov \
"

do_install_ptest:append() {
    install -m 0644 ${S}/pyproject.toml ${D}${PTEST_PATH}/pyproject.toml
    cd ${S}/examples
    find . -type f -exec install -D -m 0644 {} ${D}${PTEST_PATH}/examples/{} \;
}
