SUMMARY = "Twilio API client and TwiML generator"
HOMEPAGE = "https://github.com/twilio/twilio-python/"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://PKG-INFO;beginline=161;endline=161;md5=c3f07aaf829a0fa3e19b2ed383f777ad"
RECIPE_MAINTAINER = "Tom Geelen <t.f.geelen@gmail.com>"

SRC_URI[sha256sum] = "e78a2006b9449fb9fad5050537e0998c181c7d3a62eaa9eed434e59dbaf58324"

inherit pypi setuptools3

RDEPENDS:${PN} += "\
    python3-pyjwt (>=1.4.2) \
    python3-pytz \
    python3-requests (>=2.0.0) \
    python3-six \
"
