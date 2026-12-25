import asyncio
from types import SimpleNamespace

from reolink_aio.baichuan.baichuan import Baichuan

BODY = b"<body>reolink</body>"
ENCRYPTED = bytes.fromhex("168369e2383f3541d7bca2c516a22a2ca67a52d0")


def test_aes():
    async def run():
        baichuan = Baichuan(
            host="127.0.0.1",
            username="user",
            password="password",
            http_api=SimpleNamespace(nvr_name="test", _updating=False),
        )
        baichuan._aes_key = b"0123456789ABCDEF"
        assert baichuan._aes_encrypt(BODY) == ENCRYPTED
        assert baichuan._aes_decrypt(ENCRYPTED, b"") == BODY.decode()

    asyncio.run(run())
