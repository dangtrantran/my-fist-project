"""
Frida Manager Module (core/android/hooks/frida_manager.py).
Provides platform-agnostic Frida instrumentation utilities for Android:
  - Checking if frida-server is running on the Android device.
  - Automatically starting frida-server daemon via root ('su -c ...').
  - Connecting to Frida device sessions via USB, TCP, or remote.
  - Setting up Spawn Gating to inject hook scripts into newly spawned processes.
  - Attaching to active processes and loading JavaScript hook scripts.
"""

import contextlib
import logging
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Optional, Tuple, Union

import frida

from core.android.emulators.ldplayer.manager import DeviceManager

logger = logging.getLogger(__name__)

class FridaManager:
    """
    Manages frida-server lifecycle on Android devices and coordinates script injection.
    Platform-agnostic infrastructure usable across any Android automation.
    """

    def __init__(
        self,
        device_manager: Optional[DeviceManager] = None,
        default_script_path: Optional[Path] = None,
    ):
        self._device_mgr = device_manager
        self.default_script_path = default_script_path
        self._device: Optional[frida.core.Device] = None
        self._active_sessions: dict[int, Tuple[frida.core.Session, Any]] = {}
        self._sessions_lock = threading.Lock()
        # Thời điểm tiêm hook thành công gần nhất theo tên process (vd "pkg:slot1"),
        # để broker xác nhận từng lượt mở app thật sự chạy CÓ hook.
        self._last_injection: dict[str, float] = {}
        self._config_lock = threading.Lock()
        self._process_configs: dict[str, dict[str, Any]] = {}
        self._spawn_callback: Any = None

    def set_process_runtime_config(self, process_name: str, config: dict[str, Any]) -> None:
        """Register pinned runtime identity/environment config for a target process name."""
        clean_name = process_name.strip()
        if not clean_name:
            raise ValueError("process_name must not be empty")
        with self._config_lock:
            self._process_configs[clean_name] = dict(config)

    def clear_process_runtime_config(self, process_name: str) -> None:
        """Remove registered runtime config when the target process slot finishes."""
        clean_name = process_name.strip()
        if not clean_name:
            return
        with self._config_lock:
            self._process_configs.pop(clean_name, None)

    @property
    def device_mgr(self) -> DeviceManager:
        """Lazy loads DeviceManager if not provided during init."""
        if self._device_mgr is None:
            self._device_mgr = DeviceManager()
        return self._device_mgr

    def _find_host_frida_server(self, abi: str) -> Optional[Path]:
        """
        Locates the appropriate frida-server binary on the host machine matching the device ABI.
        Automatically unpacks .xz compressed archives if needed.
        """
        project_root = (
            Path(sys.executable).resolve().parent
            if bool(sys.__dict__.get("frozen"))
            else Path(__file__).resolve().parents[3]
        )
        search_dirs = [
            project_root / "core" / "android" / "bin",
            project_root / ".analysis" / "frida",
            project_root / "core" / "android" / "frida",
        ]

        abi_lower = abi.lower()
        if "x86_64" in abi_lower or "amd64" in abi_lower:
            target_abi = "x86_64"
        elif "x86" in abi_lower or "i686" in abi_lower or "i386" in abi_lower:
            target_abi = "x86"
        elif "arm64" in abi_lower or "aarch64" in abi_lower:
            target_abi = "arm64"
        elif "arm" in abi_lower:
            target_abi = "arm"
        else:
            target_abi = abi_lower

        def matches_abi(filename: str, required_abi: str) -> bool:
            f = filename.lower()
            if "frida-server" not in f:
                return False
            if required_abi == "x86":
                return "-x86" in f and "-x86_64" not in f
            if required_abi == "x86_64":
                return "x86_64" in f or "amd64" in f
            if required_abi == "arm64":
                return "arm64" in f or "aarch64" in f
            if required_abi == "arm":
                return "-arm" in f and "arm64" not in f
            return required_abi in f

        for d in search_dirs:
            if not d.is_dir():
                continue
            # 1. Search for uncompressed binary first
            for f in d.iterdir():
                if f.is_file() and not f.name.endswith(".xz") and matches_abi(f.name, target_abi):
                    return f
            # 2. Search for .xz compressed binary and auto-decompress
            for f in d.iterdir():
                if f.is_file() and f.name.endswith(".xz") and matches_abi(f.name, target_abi):
                    unpacked = f.with_suffix("")
                    try:
                        if not unpacked.is_file():
                            import lzma
                            print(f"[FridaManager] Decompressing {f.name} -> {unpacked.name}...")
                            unpacked.write_bytes(lzma.decompress(f.read_bytes()))
                        return unpacked
                    except Exception as dec_err:
                        print(f"[FridaManager] Warning: Failed to decompress {f}: {dec_err}")

        return None

    def get_device_abi(self, serial: str) -> str:
        """
        Detects device CPU ABI with robust fallbacks:
          1. ro.product.cpu.abi
          2. ro.product.cpu.abilist (first item)
          3. uname -m
        """
        for _ in range(3):
            abi = self.device_mgr.get_prop(serial, "ro.product.cpu.abi").strip()
            if abi:
                return abi
            abilist = self.device_mgr.get_prop(serial, "ro.product.cpu.abilist").strip()
            if abilist:
                first = abilist.split(",")[0].strip()
                if first:
                    return first
            uname = self.device_mgr.shell(serial, "uname -m", timeout=5).strip()
            if uname:
                return uname
            time.sleep(0.5)
        return ""

    def is_frida_server_running(self, serial: str) -> bool:
        """
        Checks whether frida-server process is active on the device.
        Supports both modern Android ('ps -A') and legacy Android ('ps').
        """
        try:
            pid_out = self.device_mgr.shell(serial, "pidof frida-server", timeout=5).strip()
            if pid_out and any(p.isdigit() for p in pid_out.split()):
                return True

            ps_out = self.device_mgr.shell(serial, "ps -A 2>/dev/null || ps", timeout=5)
            if "frida-server" in ps_out:
                return True

            return False
        except Exception:
            return False

    def start_frida_server(self, serial: str, timeout: int = 30, *, force_restart: bool = False) -> bool:
        """
        Starts frida-server daemon safely with closed stdio to prevent ADB hanging.
        Validates binary compatibility and re-pushes if corrupted or wrong architecture.
        """
        server_path = "/data/local/tmp/frida-server"
        host_version = str(frida.__version__).strip()

        # Fast-path: if already running and not force_restart, verify version quickly and reuse
        if not force_restart and self.is_frida_server_running(serial):
            try:
                cur_ver = self.device_mgr.shell(serial, f"{server_path} --version", timeout=8).strip()
                if cur_ver == host_version:
                    print(f"[FridaManager] frida-server v{cur_ver} already active on {serial}, reusing.")
                    return True
            except Exception:
                pass

        print(f"[FridaManager] Starting frida-server on {serial} (force_restart={force_restart})...")
        self.device_mgr.ensure_root(serial)
        with contextlib.suppress(Exception):
            self.device_mgr.shell(serial, "setenforce 0 2>/dev/null || su 0 setenforce 0 2>/dev/null", timeout=5)

        # 1. Check if /data/local/tmp/frida-server exists, runs properly, and matches host Frida version
        need_push = False

        try:
            test_run = self.device_mgr.shell(serial, f"{server_path} --version", timeout=10).strip()
        except Exception:
            test_run = ""

        if not test_run or "not found" in test_run or "error" in test_run.lower() or "exec format" in test_run.lower():
            need_push = True
        elif re.match(r"^\d+\.\d+\.\d+", test_run) and test_run != host_version:
            logger.warning(
                "frida-server version mismatch on %s: device=%s != host=%s (will re-deploy)",
                serial,
                test_run,
                host_version,
            )
            print(
                f"[FridaManager] frida-server version mismatch on {serial}: "
                f"device={test_run} != host={host_version} -> updating binary..."
            )
            need_push = True

        if need_push:
            print(f"[FridaManager] Installing frida-server on {serial} (validation: '{test_run}')...")
            abi = self.get_device_abi(serial)
            print(f"[FridaManager] Detected target device ABI: '{abi}'")
            host_bin = self._find_host_frida_server(abi)
            if host_bin and host_bin.is_file():
                if self.is_frida_server_running(serial):
                    self.device_mgr.shell(serial, "pkill -9 frida-server || killall -9 frida-server", timeout=10)
                    time.sleep(0.5)
                self.device_mgr.run_adb(["-s", serial, "push", str(host_bin), server_path], timeout=90)
                self.device_mgr.shell(serial, f"chmod 755 {server_path}", timeout=10)
                print(f"[FridaManager] Successfully deployed {host_bin.name} to {server_path}")
            else:
                print(f"[FridaManager] Warning: No host frida-server binary found for ABI '{abi}'.")

        # 2. Ensure executable permissions
        with contextlib.suppress(Exception):
            self.device_mgr.shell(serial, f"chmod 755 {server_path}", timeout=10)

        # 3. Reuse if alive & binary ok
        if not need_push and not force_restart and self.is_frida_server_running(serial):
            print(f"[FridaManager] frida-server already active on {serial}, reusing (no restart).")
            return True

        # 4. Terminate only when necessary
        try:
            self.device_mgr.shell(serial, "pkill -9 frida-server || killall -9 frida-server", timeout=10)
        except Exception:
            pass
        time.sleep(0.5)

        # 5. Launch frida-server daemon (supports both Android 9 and Android 14)
        with contextlib.suppress(Exception):
            self.device_mgr.shell(serial, "setenforce 0 2>/dev/null || su 0 setenforce 0 2>/dev/null", timeout=5)
            self.device_mgr.shell(serial, "setprop persist.device_config.runtime_native.usap_pool_enabled false 2>/dev/null", timeout=5)
            self.device_mgr.shell(serial, "setprop persist.sys.usap_pool_enabled false 2>/dev/null", timeout=5)
        try:
            self.device_mgr.shell(
                serial,
                f"nohup {server_path} -D </dev/null >/dev/null 2>&1 &",
                timeout=10,
            )
        except Exception as launch_err:
            print(f"[FridaManager] Error running nohup frida-server on {serial}: {launch_err}")

        # 6. Wait for verification
        start_time = time.time()
        while time.time() - start_time < timeout:
            if self.is_frida_server_running(serial):
                time.sleep(1.5)
                print(f"[FridaManager] frida-server is ACTIVE on {serial}!")
                return True
            time.sleep(0.5)

        print(f"[FridaManager] Failed to verify frida-server running on {serial} after {timeout}s.")
        return False

    def ensure_frida_server(self, serial: str) -> bool:
        """
        Ensures frida-server is actively running on the target device with a matching version.
        """
        if self.is_frida_server_running(serial):
            server_path = "/data/local/tmp/frida-server"
            dev_ver = self.device_mgr.shell(serial, f"{server_path} --version", timeout=5).strip()
            host_ver = str(frida.__version__).strip()
            if re.match(r"^\d+\.\d+\.\d+", dev_ver) and dev_ver != host_ver:
                logger.warning(
                    "Running frida-server on %s has version %s != host %s; restarting.",
                    serial,
                    dev_ver,
                    host_ver,
                )
                return self.start_frida_server(serial, force_restart=True)
            print(f"[FridaManager] frida-server is already running on {serial} (v{dev_ver or 'unknown'}).")
            return True

        return self.start_frida_server(serial)

    def get_frida_device(self, serial: str, timeout: int = 30) -> frida.core.Device:
        """
        Returns the frida.core.Device instance for the given ADB serial.
        Avoids matching local sockets (id='socket') and supports emulator aliases (e.g. emulator-5554).
        """
        device_mgr = frida.get_device_manager()
        start = time.time()

        alt_serial = None
        if serial.startswith("127.0.0.1:"):
            try:
                port = int(serial.split(":")[1])
                alt_serial = f"emulator-{port - 1}"
            except Exception:
                pass

        while time.time() - start < timeout:
            try:
                for dev in device_mgr.enumerate_devices():
                    # Strictly match USB / ADB devices by serial or emulator alias
                    if dev.id == serial or (alt_serial and dev.id == alt_serial):
                        return dev
                device = device_mgr.get_device_matching(
                    lambda d: d.id == serial or (alt_serial and d.id == alt_serial)
                )
                if device:
                    return device
            except Exception:
                pass
            time.sleep(0.5)

        raise TimeoutError(f"Could not connect Frida to device {serial} within {timeout}s.")

    def setup_spawn_gating(
        self,
        serial: str,
        script_path: Optional[Union[str, Path]] = None,
        package_keyword: str = "",
        custom_on_message: Optional[Callable[[dict, Any], None]] = None,
    ) -> Tuple[frida.core.Device, Any]:
        """
        Enables spawn gating and automatically injects the hook script
        into newly spawned processes matching package_keyword.
        """
        target_script = Path(script_path) if script_path else self.default_script_path
        if not target_script or not target_script.is_file():
            # Check if bundle candidate exists alongside target_script
            if target_script:
                bundle_fallback = target_script.parent / f"{target_script.stem}.bundle.js"
                if bundle_fallback.is_file():
                    target_script = bundle_fallback
            if not target_script or not target_script.is_file():
                raise FileNotFoundError(f"Hook script not found: {target_script}")

        # Prefer precompiled bundle if available to eliminate runtime node_modules dependency
        bundle_candidate = target_script.parent / f"{target_script.stem}.bundle.js"
        if not target_script.name.endswith(".bundle.js") and bundle_candidate.is_file():
            print(f"[FridaManager] Using precompiled bundle: {bundle_candidate.name}")
            target_script = bundle_candidate

        is_bundle = target_script.name.endswith(".bundle.js")
        raw_content = target_script.read_text(encoding="utf-8")
        needs_compile = not is_bundle and bool(re.search(r"^\s*(?:import\s+|export\s+)", raw_content, re.MULTILINE))

        if needs_compile:
            try:
                compiler = frida.Compiler()
                project_root = (
                    Path(sys.executable).resolve().parent
                    if bool(sys.__dict__.get("frozen"))
                    else Path(__file__).resolve().parents[3]
                )
                js_code = compiler.build(str(target_script), project_root=str(project_root))
                print(f"[FridaManager] Compiled script bundle for {target_script.name} ({len(js_code)} bytes).")
            except Exception as comp_err:
                print(f"[FridaManager] Warning: Script compilation failed ({comp_err}), using raw script.")
                js_code = raw_content
        else:
            if is_bundle:
                print(f"[FridaManager] Loaded precompiled bundle: {target_script.name} ({len(raw_content)} bytes).")
            js_code = raw_content

        device = None
        for attempt in range(1, 4):
            try:
                self.ensure_frida_server(serial)
                device = self.get_frida_device(serial)
                device.enable_spawn_gating()
                break
            except Exception as exc:
                if attempt == 3:
                    raise
                print(f"[FridaManager] Connection to frida-server failed ({exc}). Retrying (attempt {attempt}/3)...")
                time.sleep(1.5)
                if not self.is_frida_server_running(serial):
                    self.start_frida_server(serial)

        def default_on_message(message: dict, data: Any) -> None:
            try:
                m_type = message.get("type")
                if m_type in ("send", "log"):
                    payload = str(message.get("payload", ""))
                    logger.info("[Frida Hook] %s", payload)
                    try:
                        print(f"   [Frida Hook] {payload}")
                    except UnicodeEncodeError:
                        safe_payload = payload.encode("ascii", errors="replace").decode("ascii")
                        print(f"   [Frida Hook] {safe_payload}")
                elif m_type == "error":
                    desc = str(message.get("description", ""))
                    logger.error("[Frida Error] %s", desc)
                    try:
                        print(f"   [Frida Error] {desc}")
                    except UnicodeEncodeError:
                        safe_desc = desc.encode("ascii", errors="replace").decode("ascii")
                        print(f"   [Frida Error] {safe_desc}")
            except Exception as msg_err:
                logger.warning("[FridaManager] default_on_message error: %s", msg_err)

        msg_callback = custom_on_message or default_on_message

        def on_spawn_added(spawn: frida.core.Spawn) -> None:
            def do_inject(s_pid: int, s_id: str) -> None:
                try:
                    if not package_keyword or package_keyword in s_id:
                        # De-dup theo PID: mỗi tiến trình con chỉ bị tiêm ĐÚNG 1 lần,
                        # kể cả khi tín hiệu spawn-added phát trùng hoặc nhiều luồng
                        # do_inject chạy song song. Giữ chỗ (None) ngay trong khóa.
                        with self._sessions_lock:
                            if s_pid in self._active_sessions:
                                return
                            self._active_sessions[s_pid] = None
                        try:
                            session = device.attach(s_pid)
                            script = session.create_script(js_code)
                            script.on("message", msg_callback)
                            script.load()
                            with self._config_lock:
                                runtime_cfg = dict(self._process_configs.get(s_id, {}))
                            if runtime_cfg:
                                rpc_applied = False
                                try:
                                    script.exports_sync.set_runtime_config(runtime_cfg)
                                    rpc_applied = True
                                except Exception as rpc_err:
                                    logger.warning(
                                        "[FridaManager] set_runtime_config RPC failed for PID=%s (%s): %s; trying script.post fallback",
                                        s_pid,
                                        s_id,
                                        rpc_err,
                                    )
                                    print(f"   [Frida Warn] set_runtime_config RPC failed for {s_id}: {rpc_err}")
                                if not rpc_applied:
                                    try:
                                        script.post({"type": "runtime_config", "payload": runtime_cfg})
                                    except Exception as post_err:
                                        logger.error(
                                            "[FridaManager] runtime_config script.post ALSO failed for PID=%s (%s): %s",
                                            s_pid,
                                            s_id,
                                            post_err,
                                        )
                                        print(f"   [Frida Error] runtime_config post failed for {s_id}: {post_err}")
                                        raise
                            # Keep strong reference to prevent GC from detaching session
                            with self._sessions_lock:
                                self._active_sessions[s_pid] = (session, script)
                                self._last_injection[s_id] = time.time()
                            def on_detach(reason: Any = None, crash: Any = None) -> None:
                                logger.debug(
                                    "[FridaManager] Session detached PID=%s (%s): reason=%s crash=%s",
                                    s_pid,
                                    s_id,
                                    reason,
                                    crash,
                                )
                                with self._sessions_lock:
                                    self._active_sessions.pop(s_pid, None)
                            with contextlib.suppress(Exception):
                                session.on("detached", on_detach)
                            logger.info(
                                "[Frida Inject] Injected %s into PID=%s (%s)",
                                target_script.name,
                                s_pid,
                                s_id,
                            )
                            print(f"   [Frida Inject] Injected {target_script.name} into PID={s_pid} ({s_id})")
                        except Exception as exc:
                            # Nhả chỗ giữ nếu tiêm thất bại để lần spawn sau còn thử lại.
                            with self._sessions_lock:
                                if self._active_sessions.get(s_pid) is None:
                                    self._active_sessions.pop(s_pid, None)
                            err_msg = str(exc)
                            if "unable to find process" in err_msg.lower() or "terminated" in err_msg.lower():
                                logger.info("[Frida Info] Process PID=%s ended before attach.", s_pid)
                                print(f"   [Frida Info] Process PID={s_pid} ended before attach.")
                            else:
                                logger.error("[Frida Error] Injection failed for PID=%s (%s): %s", s_pid, s_id, exc)
                                print(f"   [Frida Error] Injection failed for PID={s_pid}: {exc}")
                finally:
                    try:
                        device.resume(s_pid)
                    except Exception as resume_err:
                        logger.debug("[FridaManager] device.resume(%s) note: %s", s_pid, resume_err)

            threading.Thread(
                target=do_inject,
                args=(spawn.pid, spawn.identifier),
                name=f"frida-spawn-{spawn.pid}",
                daemon=True,
            ).start()

        # Gỡ handler spawn-added đã đăng ký trước đó để tránh TÍCH LŨY callback khi
        # setup_spawn_gating được gọi lại (self-heal). Nếu không, 1 spawn sẽ kích
        # hoạt nhiều on_spawn_added → tiêm nhiều lần trong cùng tiến trình.
        if self._spawn_callback is not None:
            with contextlib.suppress(Exception):
                device.off("spawn-added", self._spawn_callback)
            if self._device is not None and self._device is not device:
                with contextlib.suppress(Exception):
                    self._device.off("spawn-added", self._spawn_callback)
        self._device = device
        self._spawn_callback = on_spawn_added
        device.on("spawn-added", on_spawn_added)

        def on_device_lost() -> None:
            print(f"[FridaManager] Warning: Frida device connection to {serial} lost.")
            self._device = None

        with contextlib.suppress(Exception):
            device.on("lost", on_device_lost)

        print(f"[FridaManager] Spawn Gating active on {serial} (filter='{package_keyword}').")
        return device, on_spawn_added

    def is_spawn_gating_alive(self) -> bool:
        """Checks if spawn gating device connection is still active and valid."""
        if self._device is None:
            return False
        try:
            # Chỉ kiểm tra cờ is_lost (không chặn). TUYỆT ĐỐI không gọi RPC frida
            # chặn (enumerate_processes) ở đây: nó có thể treo cả event loop khi
            # server đang bị tranh chấp và sinh dương-tính-giả 'đã chết' → kích hoạt
            # restart war.
            if self._device.is_lost is True:
                self._device = None
                return False
            return True
        except Exception:
            self._device = None
            return False

    def wait_for_injection(self, process_name: str, *, since: float, timeout: float) -> bool:
        """Chờ tới khi process `process_name` được tiêm hook sau mốc `since` (blocking)."""
        deadline = time.time() + timeout
        while True:
            with self._sessions_lock:
                injected_at = self._last_injection.get(process_name)
            if injected_at is not None and injected_at >= since:
                return True
            if time.time() >= deadline:
                return False
            time.sleep(0.2)

    def invalidate_spawn_gating(self) -> None:
        """Bỏ kết nối spawn gating hiện tại (đã chết âm thầm) để lần setup sau dựng lại."""
        device = self._device
        if device is not None and self._spawn_callback is not None:
            with contextlib.suppress(Exception):
                device.off("spawn-added", self._spawn_callback)
        self._device = None

    def release_session(self, pid: int) -> None:
        """Safely detaches and clears Frida session for the specified PID."""
        with self._sessions_lock:
            session_entry = self._active_sessions.pop(pid, None)
        if session_entry:
            session, _ = session_entry
            with contextlib.suppress(Exception):
                session.detach()
