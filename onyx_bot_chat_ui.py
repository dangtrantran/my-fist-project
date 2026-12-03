import base64, marshal, sys, types, zlib
from pathlib import Path
from Crypto.Cipher import AES

_B = Path(__file__).resolve().parent
_K = base64.b64decode('/br9ZJDYZUnDsmBJoqrSSJn1mxc+dXlAhK+gQjaAkEA=')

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
