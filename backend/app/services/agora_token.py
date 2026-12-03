"""
Builds Agora RTC tokens (AccessToken2, "007" format).

Same byte layout as Agora's official AgoraIO/Tools Python code. Only what a voice call
needs is included: join the channel and publish audio.
"""
import base64
import hmac
import secrets
import struct
import time
import zlib
from hashlib import sha256

JOIN_CHANNEL = 1
PUBLISH_AUDIO = 2


def _u16(x: int) -> bytes:
    return struct.pack("<H", x)


def _u32(x: int) -> bytes:
    return struct.pack("<I", x)


def _text(x) -> bytes:
    raw = x.encode() if isinstance(x, str) else x
    return _u16(len(raw)) + raw


def _is_hex32(x: str) -> bool:
    try:
        return len(x) == 32 and len(bytes.fromhex(x)) == 16
    except ValueError:
        return False


def build_voice_token(app_id: str, app_certificate: str, channel: str, uid: int, expire_seconds: int,
                      issued_at: int | None = None, salt: int | None = None) -> str:
    if not _is_hex32(app_id) or not _is_hex32(app_certificate):
        raise ValueError("Agora App ID and App Certificate must be 32 hex characters.")
    issued_at = issued_at or int(time.time())
    salt = salt or secrets.SystemRandom().randint(1, 99999999)

    privileges = {JOIN_CHANNEL: expire_seconds, PUBLISH_AUDIO: expire_seconds}
    service = (_u16(1) + _u16(len(privileges))
               + b"".join(_u16(k) + _u32(v) for k, v in privileges.items())
               + _text(channel) + _text(str(uid)))
    info = _text(app_id) + _u32(issued_at) + _u32(expire_seconds) + _u32(salt) + _u16(1) + service

    key = hmac.new(_u32(issued_at), app_certificate.encode(), sha256).digest()
    key = hmac.new(_u32(salt), key, sha256).digest()
    signature = hmac.new(key, info, sha256).digest()
    return "007" + base64.b64encode(zlib.compress(_text(signature) + info)).decode()
