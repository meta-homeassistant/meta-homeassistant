SUMMARY = "Shared configuration file of caldav, calendaring and calendaring-jmap"
DESCRIPTION = "Format, discovery and credential handling of the configuration \
               file shared by caldav, calendaring and calendaring-jmap."
HOMEPAGE = "https://github.com/pycalendar/calendaring-config"
LICENSE = "Apache-2.0 OR GPL-3.0-or-later"
LIC_FILES_CHKSUM = "\
    file://COPYING.APACHE;md5=3b83ef96387f14655fc854ddc3c6bd57 \
    file://COPYING.GPL;md5=d32239bcb673463ab874e80d47fae504 \
"

SRC_URI[sha256sum] = "ed68ae96a5d9790cdf0ea6a933ddafd617523759a8a3fd273c63a4f3c3dcc41c"

PYPI_PACKAGE = "calendaring_config"

inherit pypi python_hatchling ptest-python-pytest

DEPENDS += "python3-hatch-vcs-native"

RDEPENDS:${PN} += "python3-pyyaml"

# keyring is optional at runtime (secrets from the system keyring), but
# tests/test_secrets.py imports it.
RDEPENDS:${PN}-ptest += "python3-keyring"

# The pytest configuration lives in pyproject.toml.
do_install_ptest:append() {
    install -m 0644 ${S}/pyproject.toml ${D}${PTEST_PATH}/
}
