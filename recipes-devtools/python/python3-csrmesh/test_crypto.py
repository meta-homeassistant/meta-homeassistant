from csrmesh import crypto

KEY = bytes.fromhex("baadc8cbdc4deb4cc58fbf5c96d455a7")
PACKET = bytes.fromhex("010000008010141b5e709a676ce0f00fdcc86bcbff")


def test_network_key():
    assert crypto.network_key_from_pin(1234) == KEY


def test_packet():
    assert crypto.make_packet(KEY, 1, b"csrmesh") == PACKET
    packet = crypto.decrypt_packet(KEY, PACKET)
    assert packet["decpayload"] == b"csrmesh"
    assert packet["hmac_computed"] == packet["hmac_packet"]
