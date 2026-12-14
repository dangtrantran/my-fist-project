import base64, hashlib, marshal, os, sys, types, zlib
from pathlib import Path
from Crypto.Cipher import AES

_B = Path(__file__).resolve().parent


def _resolve_key() -> bytes:
    env_k = os.environ.get("ONYX_MASTER_KEY", "").strip()
    if env_k:
        return base64.b64decode(env_k)
    for cand in (_B / "onyx_master.key", _B.parent / "onyx_master.key"):
        if cand.is_file():
            return base64.b64decode(cand.read_text(encoding="utf-8").strip())
    return hashlib.sha256(b"CayKonMiraiMind::Dangdz::2026::OnyxProtectedBundle").digest()


_K = _resolve_key()


def _load():
    raw = (_B / "onyx_bundle.enc").read_bytes()
    if not raw.startswith(b"ONYXENC1"):
        raise RuntimeError("Invalid encrypted bundle")
    c = AES.new(_K, AES.MODE_GCM, nonce=raw[8:20])
    c.update(b"ONYX_V1")
    data = c.decrypt_and_verify(raw[36:], raw[20:36])
    mods = marshal.loads(zlib.decompress(data))
    for name in ("local_miraimind_rpc", "onyx_album_pipeline"):
        m = types.ModuleType(name)
        m.__file__ = str(_B / f"{name}.py")
        sys.modules[name] = m
        exec(marshal.loads(mods[name]), m.__dict__)
    ui_ns = globals()
    ui_ns["__file__"] = str(_B / "onyx_bot_chat_ui.py")
    exec(marshal.loads(mods["onyx_bot_chat_ui"]), ui_ns)
    if "onyx_ui_extensions" in mods:
        ext_m = types.ModuleType("onyx_ui_extensions")
        sys.modules["onyx_ui_extensions"] = ext_m
        exec(marshal.loads(mods["onyx_ui_extensions"]), ext_m.__dict__)
        if hasattr(ext_m, "install_ui_extensions"):
            ext_m.install_ui_extensions(ui_ns)


_load()

if __name__ == "__main__":
    run_standalone()
