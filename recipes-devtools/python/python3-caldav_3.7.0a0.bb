SUMMARY = "CalDAV (RFC4791) client library"
HOMEPAGE = "https://github.com/python-caldav/caldav"
LICENSE = "GPL-3.0-or-later OR Apache-2.0"
LIC_FILES_CHKSUM = "\
    file://COPYING.APACHE;md5=3b83ef96387f14655fc854ddc3c6bd57 \
    file://COPYING.GPL;md5=d32239bcb673463ab874e80d47fae504 \
"
RECIPE_MAINTAINER = "Tom Geelen <t.f.g.geelen@gmail.com>"

SRC_URI[sha256sum] = "970e8b35312b4926942d170a8cadbb3b79760db31560bc80914701a5c49704ff"

DEPENDS += "python3-hatch-vcs-native python3-setuptools-scm-native"

inherit pypi python_hatchling ptest-python-pytest

RDEPENDS:${PN} = "\
    python3-calendaring-config (>=0.5) \
    python3-dateutil \
    python3-dnspython \
    python3-icalendar (>=6.0.0) \
    python3-icalendar-searcher (>=1.1.0) \
    python3-lxml \
    python3-niquests \
    python3-pyyaml \
    python3-recurring-ical-events (>=2.0.0) \
    python3-typing-extensions \
"

RDEPENDS:${PN}-ptest += "\
    bash \
    python3-coverage \
    python3-deptry \
    python3-httpx \
    python3-pyfakefs \
    python3-pytest-asyncio \
    python3-radicale \
    python3-tzlocal \
    python3-vobject \
    python3-xandikos \
"
