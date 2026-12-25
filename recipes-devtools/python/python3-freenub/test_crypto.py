from pubnub.pnconfiguration import PNConfiguration


def test_message():
    config = PNConfiguration()
    config.use_random_initialization_vector = False
    encrypted = config.crypto.encrypt("secret", "hello")
    assert encrypted == "WF2zjydSXKfGcC7iXecwOw=="
    assert config.crypto.decrypt("secret", encrypted) == "hello"


def test_file():
    crypto = PNConfiguration().file_crypto
    assert crypto.decrypt("secret", crypto.encrypt("secret", b"x" * 40)) == b"x" * 40
