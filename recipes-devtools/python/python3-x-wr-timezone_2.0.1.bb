SUMMARY = "Repair Google Calendar - This Python module and program makes ICS/iCalendar files using X-WR-TIMEZONE compatible with the RFC 5545 standard."
HOMEPAGE = "https://github.com/niccokunzmann/x-wr-timezone"
LICENSE = "LGPL-3.0-only"
LIC_FILES_CHKSUM = "file://LICENSE;md5=3000208d539ec061b899bce1d9ce9404"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI = "git://github.com/PyCalendar/x-wr-timezone.git;protocol=https;branch=main"
SRCREV = "a1bf7aee9dec8abe7e4e051ed25ca3b618cc267d"

inherit setuptools3 ptest-python-pytest

PTEST_PYTEST_DIR = "test"

do_install_ptest:append() {
    install -m 0644 ${S}/README.rst ${D}${PTEST_PATH}/
    printf '%s\n' '#!/bin/sh' 'pytest --automake --x-wr-timezone=all' > ${D}${PTEST_PATH}/run-ptest
}

RDEPENDS:${PN} += "\
    python3-click \
    python3-icalendar (>=6.1.0) \
    python3-tzdata \
"

RDEPENDS:${PN}-ptest += "python3-pytest-click python3-pytz python3-restructuredtext-lint"
