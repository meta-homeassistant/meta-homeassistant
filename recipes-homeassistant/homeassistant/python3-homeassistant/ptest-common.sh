# The test helpers are shipped next to the tests instead of being installed,
# so load the plugin before pytest reads the conftests.
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
export PYTEST_ADDOPTS="-p pytest_homeassistant.bootstrap --disable-warnings${PYTEST_ADDOPTS:+ $PYTEST_ADDOPTS}"

# Use the service's virtual environment, as required by Home Assistant.
pytest() {
    @HOMEASSISTANT_VENV@/bin/python3 -m pytest "$@"
}
