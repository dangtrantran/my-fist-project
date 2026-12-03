"""
Local offline implementation of MiraiMind native crypto & CloudJobClient replacement.
Eliminates all network calls to TTMTool's Cloudflare Worker (miraimind-accounting-api).
"""

from __future__ import annotations

import ast
import base64
import hashlib
import json
import time
from typing import Any

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad

_MMUID_KEY = b"CAg3ZgqjY20eHnn4"
_MMUID_IV = b"Nrq2CYQskOPt8ERM"
_MMUID_CHK_SALT = "ZG&928!@YnG*5&UYGJYGV9"


def _derive_native_key_iv(native_key: str) -> tuple[bytes, bytes]:
    """Derive AES-256-CBC key and IV matching libmessage_crypto_android.so."""
    k_buf = bytearray(hashlib.sha512(native_key.encode("utf-8")).hexdigest()[:32].encode("ascii"))
    k_buf[0:3] = b"mms"
    k_buf[30] = ord("c")
    k_buf[31] = ord("e")
    iv = hashlib.sha1(native_key.encode("utf-8")).hexdigest()[:16].encode("ascii")
    return bytes(k_buf), iv


def native_m(plaintext_json: str, native_key: str) -> str:
    """Encrypt plaintext_json with native_key (MNative.m equivalent)."""
    key, iv = _derive_native_key_iv(native_key)
    ct = AES.new(key, AES.MODE_CBC, iv).encrypt(pad(plaintext_json.encode("utf-8"), 16))
    mac = hashlib.sha1(ct).digest()
    return base64.b64encode(mac + ct).decode("ascii")


def decrypt_response(encrypted_response: str, native_key: str) -> str:
    """Decrypt encrypted_response with native_key (MNative.h equivalent)."""
    raw = base64.b64decode(encrypted_response)
    if len(raw) < 20:
        raise ValueError("encrypted_response shorter than 20-byte SHA-1 prefix")
    mac, ct = raw[:20], raw[20:]
    if hashlib.sha1(ct).digest() != mac:
        raise ValueError("encrypted_response SHA-1 integrity check failed")
    key, iv = _derive_native_key_iv(native_key)
    pt = unpad(AES.new(key, AES.MODE_CBC, iv).decrypt(ct), 16)
    return pt.decode("utf-8")


def _aes128_cbc_b64_encrypt(plaintext: str) -> str:
    ct = AES.new(_MMUID_KEY, AES.MODE_CBC, _MMUID_IV).encrypt(pad(plaintext.encode("utf-8"), 16))
    return base64.b64encode(ct).decode("ascii")


def _aes128_cbc_b64_decrypt(b64_text: str) -> str:
    ct = base64.b64decode(b64_text)
    pt = unpad(AES.new(_MMUID_KEY, AES.MODE_CBC, _MMUID_IV).decrypt(ct), 16)
    return pt.decode("utf-8")


def decode_mmuid_107(server_response: str) -> str:
    """Decode command-107 MMUID supplement response (libsharedId.so cmd 107)."""
    s = server_response.strip()
    if s.startswith("{"):
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                data = obj.get("data")
                if isinstance(data, dict):
                    s = str(data.get("mzip") or data.get("mmuid") or data.get("value") or "")
                elif isinstance(data, str):
                    s = data.strip()
                else:
                    s = ""
        except Exception:
            pass
    if not s:
        return ""
    decoded = _aes128_cbc_b64_decrypt(s)
    return decoded.split(":", 1)[0]


def _parse_dict_like(val: Any) -> dict[str, Any]:
    if isinstance(val, dict):
        return dict(val)
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return {}
        try:
            res = json.loads(s)
            if isinstance(res, dict):
                return res
        except Exception:
            pass
        try:
            res = ast.literal_eval(s)
            if isinstance(res, dict):
                return res
        except Exception:
            pass
        if s.startswith("{") and s.endswith("}") and "=" in s:
            out: dict[str, Any] = {}
            for part in s[1:-1].split(","):
                if "=" in part:
                    k, _, v = part.partition("=")
                    out[k.strip()] = v.strip()
            if out:
                return out
        return {}
    return dict(val) if val else {}


def sign_mmuid_101(fingerprint: dict[str, Any] | str, timestamp_seconds: int | None = None) -> str:
    """Encode command-101 mzip payload (libsharedId.so cmd 101)."""
    fp = _parse_dict_like(fingerprint)
    sessionid = str(fp.get("sessionid") or "")
    ts = str(int(timestamp_seconds if timestamp_seconds is not None else time.time()))

    shared_device = str(fp.get("shared_device") or "").strip()
    sign_mmuid = ""
    if shared_device:
        try:
            dec = _aes128_cbc_b64_decrypt(shared_device)
            if ":" in dec:
                identity = dec.split(":", 1)[0]
                chk = hashlib.md5((identity + _MMUID_CHK_SALT + ts).encode("utf-8")).hexdigest()[:6]
                sign_mmuid = base64.b64encode(f"{identity}:{ts}:{chk}".encode("utf-8")).decode("ascii")
        except Exception:
            sign_mmuid = ""

    if not sign_mmuid:
        dev = _parse_dict_like(fp.get("device") or {})
        ordered_dev = {
            "androidid": str(dev.get("androidid", "")),
            "model": str(dev.get("model", "")),
            "imei": str(dev.get("imei", "")),
            "oaid": str(dev.get("oaid", "")),
            "serialno": str(dev.get("serialno", "")),
            "mac": str(dev.get("mac", "")),
            "drmuid": str(dev.get("drmuid", "")),
            "wifi_state": str(dev.get("wifi_state", "1")),
            "screen": str(dev.get("screen", "")),
            "cid": str(dev.get("cid", "")),
        }
        dev_json = json.dumps(ordered_dev, ensure_ascii=False, separators=(", ", ": "))
        b64_dev = _aes128_cbc_b64_encrypt(f"{{ {dev_json[1:-1]} }}")
        chk = hashlib.md5((b64_dev + _MMUID_CHK_SALT + ts).encode("utf-8")).hexdigest()[:6]
        sign_mmuid = base64.b64encode(f"{b64_dev}:{ts}:{chk}".encode("utf-8")).decode("ascii")

    outer_json = f'{{ "sessionid": {json.dumps(sessionid)}, "sign_mmuid": {json.dumps(sign_mmuid)} }}'
    p1 = _aes128_cbc_b64_encrypt(outer_json)
    p2_hex = hashlib.sha512((p1 + sessionid).encode("utf-8")).hexdigest()
    p2 = base64.b64encode(p2_hex.encode("ascii")).decode("ascii")
    return f"{p1}.{p2}"


def build_mdata(params: dict[str, Any]) -> tuple[str, str]:
    """Build (encrypted_mdata, response_decryption_key) locally via native_m + java_urlencode."""
    from core.platforms.miraimind.mdata_emulator import (
        build_login_plaintext,
        derive_mdata_key,
        java_urlencode,
    )

    public_key = str(params.get("public_key") or "")
    plaintext_json = str(params.get("plaintext_json") or "")
    if not plaintext_json:
        plaintext_json = build_login_plaintext(
            mdp_login_type=params.get("mdp_login_type", 0),
            email=params.get("email"),
            email_code=params.get("email_code"),
            chat_user_id=params.get("chat_user_id"),
            region_code=params.get("region_code"),
            rom=params.get("rom"),
            extra=params.get("extra"),
            common_params=params.get("common_params"),
        )

    mdata_key = derive_mdata_key(public_key)
    m_val = native_m(plaintext_json, mdata_key)
    encrypted_mdata = java_urlencode(f"{m_val}&{public_key}")
    return encrypted_mdata, mdata_key


class LocalCloudJobClient:
    """Offline drop-in replacement for core.api.cloud_client.CloudJobClient."""

    def __init__(self, base_url: str = "", api_key: str = "", device_id: str = "", **kwargs: Any) -> None:
        self.base_url = "offline://local"
        self.api_key = api_key
        self.device_id = device_id

    async def start(self) -> None:
        return None

    async def stop(self) -> None:
        return None

    async def get_me(self) -> dict[str, Any]:
        return {"ok": True, "offline": True}

    async def list_ad_pool_accounts(self, platform: str = "miraimind", **kwargs: Any) -> list[dict[str, Any]]:
        return []

    async def lease_ad_pool_accounts(self, platform: str = "miraimind", **kwargs: Any) -> list[dict[str, Any]]:
        return []

    async def save_ad_pool_accounts(self, **kwargs: Any) -> dict[str, Any]:
        return {"ok": True, "offline": True}

    async def heartbeat_ad_pool_account(self, **kwargs: Any) -> dict[str, Any]:
        return {"ok": True, "offline": True}

    async def release_ad_pool_account(self, **kwargs: Any) -> dict[str, Any]:
        return {"ok": True, "offline": True}

    async def miraimind_rpc(self, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        p = dict(params or {})
        if action == "native_m":
            from core.platforms.miraimind.mdata_emulator import java_urlencode
            out = java_urlencode(native_m(str(p.get("plaintext_json", "")), str(p.get("native_key", ""))))
            return {"mdata": out, "native_m": out, "plaintext_json": out, "result": out}
        if action == "decrypt_response":
            out = decrypt_response(str(p.get("encrypted_response", "")), str(p.get("native_key", "")))
            return {"decrypt_response": out, "plaintext": out, "result": out}
        if action == "build_mdata":
            mdata, resp_key = build_mdata(p)
            return {"mdata": mdata, "response_decryption_key": resp_key}
        if action == "sign_mmuid_101":
            mzip = sign_mmuid_101(p.get("fingerprint", {}), p.get("timestamp_seconds"))
            return {"mzip": mzip}
        if action == "decode_mmuid_107":
            mmuid = decode_mmuid_107(str(p.get("server_response", "")))
            return {"mmuid": mmuid, "server_response": mmuid, "decode_mmuid_107": mmuid, "result": mmuid}
        raise RuntimeError(f"Offline mode: optional telemetry RPC '{action}' skipped locally.")


def encode_command_101_result(fingerprint: dict[str, Any] | str, *, timestamp_seconds: int | None = None) -> Any:
    """Return Command101Result compatible with core.platforms.miraimind.mmuid_codec.command_101."""
    from core.platforms.miraimind.mmuid_codec.command_101 import Command101Result

    fp = _parse_dict_like(fingerprint)
    mzip = sign_mmuid_101(fp, timestamp_seconds)
    return Command101Result(
        normalized_fingerprint=fp,
        plaintext="",
        ciphertext_base64="",
        signature_hex="",
        native_output="",
        mzip=mzip,
    )


def install_offline_patch() -> None:
    """Monkey-patch CloudJobClient and stripped local crypto helpers."""
    import core.api.cloud_client as cc

    cc.CloudJobClient = LocalCloudJobClient  # type: ignore[misc]

    try:
        import core.platforms.miraimind.mdata_emulator as me
        me.native_m = native_m  # type: ignore[attr-defined]
        me.native_h = decrypt_response  # type: ignore[attr-defined]
    except Exception:
        pass

    try:
        import core.platforms.miraimind.mmuid_codec.command_101 as c101
        c101.encode_command_101 = encode_command_101_result  # type: ignore[attr-defined]
    except Exception:
        pass

    try:
        import core.platforms.miraimind.mmuid_codec.command_107 as c107
        c107.decode_command_107 = decode_mmuid_107  # type: ignore[attr-defined]
    except Exception:
        pass

    for mod_name in (
        "core.platforms.miraimind.fetcher",
        "core.platforms.miraimind.runners.invitation_job_runner",
    ):
        try:
            import importlib
            m = importlib.import_module(mod_name)
            if hasattr(m, "encode_command_101"):
                setattr(m, "encode_command_101", encode_command_101_result)
            if hasattr(m, "decode_command_107"):
                setattr(m, "decode_command_107", decode_mmuid_107)
            if hasattr(m, "native_m"):
                setattr(m, "native_m", native_m)
            if hasattr(m, "native_h"):
                setattr(m, "native_h", decrypt_response)
        except Exception:
            pass
