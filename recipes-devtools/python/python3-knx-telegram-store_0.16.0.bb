SUMMARY = "Host-agnostic Python library for KNX telegram persistence"
HOMEPAGE = "https://github.com/XKNX/knx-telegram-store"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://LICENSE;md5=768804e722cc42fd18012f62916254f7"

# The PyPI sdist lacks the conftest.py of the tests.
SRC_URI = "git://github.com/XKNX/knx-telegram-store.git;protocol=https;branch=main;tag=v${PV}"
SRCREV = "d58ceb24135fb832cc3466e5a2c2c5017dc39c4f"

inherit python_setuptools_build_meta ptest-python-pytest

# Home Assistant uses the sqlite and postgres extras. Only the default SQLite
# backend is supported, asyncpg for PostgreSQL is not packaged.
RDEPENDS:${PN} += "\
    python3-aiosqlite (>=0.20) \
    python3-asyncio \
    python3-defusedxml (>=0.7.1) \
    python3-greenlet \
    python3-json \
    python3-logging \
    python3-netclient \
    python3-sqlalchemy (>=2.0) \
    python3-xml \
"

RDEPENDS:${PN}-ptest += "\
    python3-pytest-asyncio \
    python3-sqlite3 \
    python3-tzdata \
    python3-unittest \
    python3-zoneinfo \
"

# The pytest configuration lives in pyproject.toml.
do_install_ptest:append() {
    install -m 0644 ${S}/pyproject.toml ${D}${PTEST_PATH}/
    # Two tests expect that a read-only directory cannot be written, which does
    # not hold for root. The third one needs asyncpg.
    sed -i -e "/--automake/ s/$/ -k 'not (test_sqlite_check_config_readonly_dir or test_evaluate_sqlite_path_write_edge_cases or test_postgres_does_not_advertise_optimize)'/" \
        ${D}${PTEST_PATH}/run-ptest
}
