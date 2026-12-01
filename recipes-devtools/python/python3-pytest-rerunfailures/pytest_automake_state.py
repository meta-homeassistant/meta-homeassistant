import pytest
import putao.pytest as automake

_enabled_before_config = {}


def pytest_configure(config):
    _enabled_before_config[id(config)] = automake.ENABLED


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config):
    was_enabled = _enabled_before_config.pop(id(config))
    if not config.option.automake:
        # pytester reconfigures this shared plugin in-process.
        automake.ENABLED = was_enabled
