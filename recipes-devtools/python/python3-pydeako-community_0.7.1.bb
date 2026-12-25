SUMMARY = "Discover and control Deako smart switches on the local network"
HOMEPAGE = "https://github.com/pydeako-community/pydeako"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE.txt;md5=3371a93fd3d1c4458a0bf9ace47953d3"

SRC_URI[sha256sum] = "4a5b392b9e411b27504122555f5c99bdec96663df54a1824c2afc8c436e11423"

PYPI_PACKAGE = "pydeako_community"

inherit pypi python_setuptools_build_meta ptest-python-pytest

RDEPENDS:${PN} += "python3-zeroconf"

# Community fork of pydeako: both install the pydeako module.
RCONFLICTS:${PN} = "python3-pydeako"

RDEPENDS:${PN}-ptest += "\
    python3-hypothesis \
    python3-pytest-asyncio \
"

# The pytest configuration lives in pyproject.toml, and
# tests/test_readme_examples.py runs the examples in README.md.
do_install_ptest:append() {
    install -m 0644 ${S}/pyproject.toml ${S}/README.md ${D}${PTEST_PATH}/
}
