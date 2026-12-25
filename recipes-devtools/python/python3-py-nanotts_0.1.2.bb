SUMMARY = "Python bindings for NanoTTS (PicoTTS)"
DESCRIPTION = "Offline text-to-speech with the SVOX Pico engine. The engine \
               sources and voice data are bundled and built into the module."
HOMEPAGE = "https://github.com/rhasspy/py-nanotts"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE.md;md5=86d3f3a95c324c9479bd8986968f4327"

SRC_URI[sha256sum] = "b1c9f3c39b5fe2f3bed7e65dbc8a22ae4cccec427a52ad7a640541300b83bbe2"

PYPI_PACKAGE = "py_nanotts"

DEPENDS += "python3-wheel-native"

inherit pypi python_setuptools_build_meta ptest-python-pytest
