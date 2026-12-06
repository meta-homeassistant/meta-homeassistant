def pytest_configure():
    from bx_py_utils_tests.tests import pre_configure_tests

    pre_configure_tests()
