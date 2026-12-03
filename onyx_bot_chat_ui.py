import sys
import os
os.environ["INSTANCE_CHANNEL_ENV"] = "onyx_bot_chatter"
os.environ["APP_CHANNEL"] = "onyx_bot_chatter"
import threading
import re
import json
import hashlib
import asyncio
import random
import time
import traceback
import winreg
from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QSpinBox, QPlainTextEdit,
    QProgressBar, QGroupBox, QFrame, QMessageBox, QGridLayout, QComboBox,
    QCheckBox, QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QSplitter, QTabWidget, QScrollArea
)
from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QFont, QColor, QTextCursor

from local_miraimind_rpc import LocalCloudJobClient, install_offline_patch
install_offline_patch()

GITHUB_RAW_BASE = "https://raw.githubusercontent.com/dangtrantran/my-fist-project/main"

LATEST_CHANGELOG = [
    "Chạy offline 100% (local_miraimind_rpc), không phụ thuộc server TTMTool.",
    "Cố định chế độ chat cơ bản miễn phí (chat_basic) cho mọi loại acc, không trừ kẹo khi nuôi chat.",
    "Cập nhật bộ đếm mục tiêu tính theo kon thực nhận (1/2 giá mua) và không ép ô Số Kon theo link.",
    "Tự động tối ưu giả lập LDPlayer (30 FPS, tắt tiếng, tắt animation, whitelist pin) mỗi lần mở/gắn tab.",
    "Tối ưu giao diện (debounce bảng acc, giới hạn buffer log) và tăng tốc pipeline chat/AdMob.",
]

import core.platforms.miraimind as mm
from core.platforms.miraimind.fetcher import (
    MiraimindFetcher, AuthenticatedSessionState, DeviceProfile, ProxyModel
)
from core.platforms.miraimind.photon_client import PhotonChatClient
from core.api.cloud_client import CloudJobClient
from core.device_identity import get_device_id
from core.config.constants import (
    MIRAIMIND_WORKER_URL, DEFAULT_ADMIN_KEY,
    DEFAULT_ENGAGEMENT_FIRST_MESSAGE, ENGAGEMENT_CHAT_FALLBACK_QUESTIONS
)
from onyx_album_pipeline import (
    MAIL_PROVIDER_OPTIONS,
    clear_job_history,
    collect_pool_accounts_for_warmup,
    create_configured_mail_provider,
    delete_vault_records,
    fetch_merged_pool_accounts,
    get_local_date_and_countdown,
    get_private_vault_accounts,
    get_vault_summary,
    import_ttmtool_pool_to_private_vault,
    inspect_target_bot_pricing,
    load_job_history,
    load_mail_settings,
    resolve_country_timezone,
    resolve_warmup_bot_for_target,
    run_all_in_one_pipeline,
    run_buy_albums_from_pool_pipeline,
    run_create_and_farm_full_ads_pipeline,
    save_mail_settings,
    summarize_account_purchases_for_bot,
    upsert_vault_record,
)

REAL_CHAT_MESSAGES = [
    "Chào bạn nhé! Hôm nay của bạn thế nào?",
    "Chào anh Minh, trực đêm có mệt không anh?",
    "Bạn đang làm gì đấy?",
    "Hôm nay công việc thế nào rồi bạn?",
    "Có thể kể cho mình nghe thêm về bạn không?",
    "Nghe thú vị thật đấy!",
    "Nói chuyện với bạn vui ghê, chia sẻ thêm với mình nhé.",
    "Chúc bạn một ngày thật nhiều niềm vui và may mắn!",
    "Bạn có sở thích gì đặc biệt vào thời gian rảnh không?",
    "Tối nay bạn có rảnh tâm sự một chút không?",
    "Mình rất thích tính cách của bạn!",
    "Thời tiết hôm nay chỗ bạn thế nào rồi?",
    "Cảm ơn bạn đã luôn ở đây lắng nghe mình nhé.",
    "Bạn có hay xem phim hay nghe nhạc không?",
    "Uống nhiều nước và nghỉ ngơi giữ gìn sức khỏe nhé!",
    "Dạo này bạn có xem bộ phim nào hay không giới thiệu mình với?",
    "Bạn ăn cơm tối chưa đấy?",
    "Hôm nay mình có một ngày hơi bận rộn nhưng nói chuyện với bạn thấy nhẹ nhõm hẳn.",
    "Bạn thấy bài hát mới ra mắt dạo này thế nào?",
    "Có bao giờ bạn cảm thấy muốn đi du lịch thật xa không?",
    "Gặp được bạn ở đây đúng là một điều thú vị!",
    "Bạn có thích ngắm hoàng hôn hay bình minh hơn?",
    "Cảm giác được trò chuyện thế này thật là thoải mái.",
    "Mai là cuối tuần rồi, bạn có kế hoạch đi đâu chơi chưa?",
    "Bạn thích uống trà sữa hay cà phê hơn?",
    "Chúc bạn ngủ thật ngon và mơ những giấc mơ đẹp nhé!",
    "Mình vừa nghe một câu chuyện cười rất hay, muốn kể cho bạn nghe.",
    "Bạn có tin vào định mệnh không?",
    "Hôm nay có điều gì làm bạn mỉm cười không?",
    "Cứ giữ nụ cười và năng lượng tích cực này nhé bạn!"
]


DEFAULT_TARGET_BOT_ID = "C20041431"
DEFAULT_TARGET_BOT_URL = (
    "https://post.miraimind.ai/app/share/preview/bot/C20041431/vi?"
    "serverConfigGotoIndex=%24aes%24AW9ytasPQORd%2B0pmgTkyqp7EFkQndTf4Wpgi0oLk2F0tM1A1XfJOsKDFsaPRLA6drJAP93%2BNvm%2Fe4zM%2FnnG1IRXDJlVunQHllGRg34gEBk6cpU5vRavvohGzo9bp1hzE"
)


def extract_bot_ids(raw_input: str) -> list[str]:
    """Tách danh sách Bot ID từ chuỗi nhập (ưu tiên tách từ đường dẫn /bot/Cxxxx để không dính chuỗi mã hóa ?serverConfigGotoIndex=)."""
    text = str(raw_input or "").strip()
    if not text:
        return [DEFAULT_TARGET_BOT_ID]

    seen = set()
    res = []

    # 1. Ưu tiên bắt chính xác /bot/<BotID> trong URL share
    for m in re.findall(r"/bot/([Cc]\d{6,12})\b", text):
        u = m.upper()
        if u not in seen:
            seen.add(u)
            res.append(u)

    # 2. Bỏ phần query string (?...) rồi bắt thêm các ID rời (vd: C20041431, C19376501)
    cleaned = re.sub(r"\?[^\s,;]+", " ", text)
    for m in re.findall(r"\b([Cc]\d{6,12})\b", cleaned):
        u = m.upper()
        if u not in seen:
            seen.add(u)
            res.append(u)

    if res:
        return res

    parts = [p.strip() for p in re.split(r"[\s,;\n\r]+", cleaned) if p.strip()]
    return parts if parts else [DEFAULT_TARGET_BOT_ID]


def get_proxies_from_registry() -> list[str]:
    proxies = []
    paths = [
        (winreg.HKEY_CURRENT_USER, r"Software\SvyFlow\Mirai.AI\proxy", "active"),
        (winreg.HKEY_CURRENT_USER, r"Software\SvyFlow\TTM-Tool\proxy", "active"),
        (winreg.HKEY_CURRENT_USER, r"Software\SvyFlow\TTM Tool\proxy", "active"),
    ]
    for root, subkey, val_name in paths:
        try:
            with winreg.OpenKey(root, subkey) as k:
                val, _ = winreg.QueryValueEx(k, val_name)
                if val:
                    for line in str(val).splitlines():
                        line = line.strip()
                        if line and line not in proxies:
                            proxies.append(line)
        except Exception:
            pass
    return proxies


class ProxyCheckerWorker(QThread):
    sig_log = Signal(str, str)
    sig_finished = Signal(list)  # list of live proxy strings

    def __init__(self, raw_proxies: list[str]):
        super().__init__()
        self.raw_proxies = raw_proxies

    def run(self):
        asyncio.run(self._check_async())

    async def _check_async(self):
        from curl_cffi.requests import AsyncSession
        self.sig_log.emit(f"⚡ Đang kiểm tra trạng thái {len(self.raw_proxies)} proxy...", "INFO")
        live_proxies = []
        sem = asyncio.Semaphore(10)

        async def _test_p(p_str: str):
            p_clean = p_str.strip()
            if not p_clean:
                return
            formatted_proxy = p_clean
            if not formatted_proxy.startswith("http://") and not formatted_proxy.startswith("https://") and not formatted_proxy.startswith("socks5://"):
                parts = formatted_proxy.split(":")
                if len(parts) == 4:
                    formatted_proxy = f"http://{parts[2]}:{parts[3]}@{parts[0]}:{parts[1]}"
                elif len(parts) == 2:
                    formatted_proxy = f"http://{parts[0]}:{parts[1]}"

            async with sem:
                t0 = time.time()
                try:
                    async with AsyncSession(proxy=formatted_proxy, timeout=5) as s:
                        res = await s.get("https://web.miraimind.ai", timeout=5)
                        lat = int((time.time() - t0) * 1000)
                        if res.status_code in [200, 301, 302, 403, 404]:
                            live_proxies.append(p_clean)
                            self.sig_log.emit(f"  ✅ [LIVE] {p_clean} (Độ trễ: {lat}ms)", "SUCCESS")
                        else:
                            self.sig_log.emit(f"  ❌ [DIE] {p_clean} (HTTP {res.status_code})", "WARNING")
                except Exception as e:
                    err_msg = str(e)
                    if "56" in err_msg or "reset" in err_msg.lower():
                        err_msg = "Connection was reset (curl 56)"
                    elif "28" in err_msg or "timeout" in err_msg.lower():
                        err_msg = "Connection timed out"
                    self.sig_log.emit(f"  ❌ [DIE] {p_clean} ({err_msg})", "WARNING")

        tasks = [_test_p(p) for p in self.raw_proxies]
        await asyncio.gather(*tasks, return_exceptions=True)

        self.sig_log.emit(
            f"⚡ Kiểm tra hoàn tất! Có {len(live_proxies)}/{len(self.raw_proxies)} proxy hoạt động tốt.",
            "SUCCESS" if live_proxies else "ERROR"
        )
        self.sig_finished.emit(live_proxies)


class GitHubUpdateCheckWorker(QThread):
    sig_result = Signal(bool, dict, str)

    def run(self):
        import urllib.request

        try:
            url = f"{GITHUB_RAW_BASE}/version.json?t={int(time.time())}"
            req = urllib.request.Request(url, headers={"User-Agent": "CayKonMiraiMind-Updater/1.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                remote_info = json.loads(resp.read().decode("utf-8"))
            if not isinstance(remote_info, dict) or not remote_info.get("version"):
                self.sig_result.emit(False, {}, "version.json không hợp lệ")
                return
            self.sig_result.emit(True, remote_info, "")
        except Exception as exc:
            self.sig_result.emit(False, {}, str(exc))


class GitHubUpdateDownloadWorker(QThread):
    sig_done = Signal(bool, str)

    def __init__(self, remote_info: dict, base_dir: Path):
        super().__init__()
        self.remote_info = remote_info
        self.base_dir = base_dir

    def run(self):
        import urllib.request

        try:
            raw_base = str(self.remote_info.get("raw_base") or GITHUB_RAW_BASE).rstrip("/")
            files = list(self.remote_info.get("files") or ["onyx_bot_chat_ui.py", "onyx_album_pipeline.py", "local_miraimind_rpc.py", "version.json"])
            updated_cnt = 0
            for rel_path in files:
                rel_clean = str(rel_path).strip().lstrip("/\\")
                if not rel_clean or ".." in rel_clean:
                    continue
                url = f"{raw_base}/{rel_clean}?t={int(time.time())}"
                req = urllib.request.Request(url, headers={"User-Agent": "CayKonMiraiMind-Updater/1.0"})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    content = resp.read()
                target = self.base_dir / rel_clean
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.is_file():
                    (self.base_dir / f"{rel_clean}.bak").write_bytes(target.read_bytes())
                target.write_bytes(content)
                updated_cnt += 1
            self.sig_done.emit(True, f"Đã tải xong {updated_cnt} file phiên bản v{self.remote_info.get('version')}!")
        except Exception as exc:
            self.sig_done.emit(False, f"Lỗi tải bản cập nhật: {exc}")


class PoolStatsWorker(QThread):
    sig_stats = Signal(str, str)
    sig_accounts = Signal(list)

    def __init__(self, release_leases: bool = False):
        super().__init__()
        self.release_leases = release_leases

    def run(self):
        try:
            rows, stats = get_private_vault_accounts()
            total = stats.get("total", len(rows))
            ready = stats.get("ready", 0)
            warmed = stats.get("warmed", 0)
            disp_candies = stats.get("total_candies", 0)
            self.sig_accounts.emit(rows)
            self.sig_stats.emit(
                f"📦 Kho Riêng: {ready}/{total} Rảnh | Đã nuôi: {warmed} | Ví: {disp_candies} kon",
                f"Đã nạp Kho Gmail Riêng (onyx_pool_vault.json): Tổng {total} acc ({ready} acc còn lượt QC, {warmed} acc đã nuôi chat, tổng ~{disp_candies} kon)."
            )
        except Exception as e:
            self.sig_stats.emit("⚠️ Lỗi Kho Riêng", f"Lỗi đọc Kho Gmail Riêng: {e}")


class ImportTTMToolPoolWorker(QThread):
    sig_done = Signal(bool, str)

    def run(self):
        async def _imp():
            dev_id = get_device_id()
            client = CloudJobClient(base_url=MIRAIMIND_WORKER_URL, api_key="ADMIN_HAI_DANG", device_id=dev_id)
            try:
                return await import_ttmtool_pool_to_private_vault(client)
            finally:
                try:
                    await client.stop()
                except Exception:
                    pass

        try:
            cnt = asyncio.run(_imp())
            self.sig_done.emit(True, f"✅ Đã nhập {cnt} acc từ Kho TTMTool sang Kho Riêng của OnyxBotChat!")
        except Exception as exc:
            self.sig_done.emit(False, f"❌ Lỗi nhập từ Kho TTMTool: {exc}")


class MailBalanceWorker(QThread):
    sig_result = Signal(bool, str)

    def __init__(self, provider_code: str, api_key: str):
        super().__init__()
        self.provider_code = provider_code
        self.api_key = api_key.strip()

    def run(self):
        async def _check():
            prov = create_configured_mail_provider(self.provider_code, self.api_key)
            try:
                for fn_name in ("get_balance", "check_balance", "fetch_balance"):
                    fn = getattr(prov, fn_name, None)
                    if callable(fn):
                        res = fn()
                        if asyncio.iscoroutine(res):
                            res = await res
                        return res
                return "Hợp lệ (Provider sẵn sàng cấp mail)"
            finally:
                for close_fn in ("close", "stop"):
                    cf = getattr(prov, close_fn, None)
                    if callable(cf):
                        try:
                            rc = cf()
                            if asyncio.iscoroutine(rc):
                                await rc
                        except Exception:
                            pass

        try:
            bal = asyncio.run(_check())
            if isinstance(bal, (int, float)):
                self.sig_result.emit(True, f"💰 Số dư Mail ({self.provider_code}): {bal:,.0f} VNĐ")
            else:
                self.sig_result.emit(True, f"💰 Trạng thái Mail ({self.provider_code}): {bal}")
        except Exception as exc:
            self.sig_result.emit(False, f"❌ Lỗi kiểm tra Key Mail: {exc}")


class LinkBotProbeWorker(QThread):
    sig_probed = Signal(dict)

    def __init__(self, bot_id: str):
        super().__init__()
        self.bot_id = bot_id.strip().upper()

    def run(self):
        try:
            res = asyncio.run(inspect_target_bot_pricing(self.bot_id, api_key="ADMIN_HAI_DANG"))
            self.sig_probed.emit(res)
        except Exception as exc:
            self.sig_probed.emit({"ok": False, "bot_id": self.bot_id, "error": str(exc)})


class ChatWorkerThread(QThread):
    sig_log = Signal(str, str)          # (message, level: "INFO"|"SUCCESS"|"WARNING"|"ERROR")
    sig_progress = Signal(int, int)     # (current, total)
    sig_stat_update = Signal(int, int)  # (success_count, fail_count)
    sig_account_update = Signal(dict)   # realtime row update for Account Table
    sig_finished = Signal(int, int)     # (success_count, fail_count)

    def __init__(
        self,
        bot_ids: list[str],
        account_count: int,
        msgs_per_acc: int | tuple[int, int] = (10, 15),
        mode: str = "",
        proxy_list: list[str] = None,
        concurrency: int = 3,
        custom_messages: list[str] = None,
        wait_for_bot_reply: bool = True,
        extra_options: dict = None,
    ):
        super().__init__()
        self.bot_ids = bot_ids or [DEFAULT_TARGET_BOT_ID]
        self.account_count = account_count
        if isinstance(msgs_per_acc, (tuple, list)) and len(msgs_per_acc) >= 2:
            lo, hi = int(msgs_per_acc[0]), int(msgs_per_acc[1])
            self.min_msgs_per_acc = max(1, min(lo, hi))
            self.max_msgs_per_acc = max(self.min_msgs_per_acc, max(lo, hi))
        else:
            val = max(1, int(msgs_per_acc))
            self.min_msgs_per_acc = val
            self.max_msgs_per_acc = val
        self.msgs_per_acc = self.max_msgs_per_acc
        self.mode = mode
        self.proxy_list = proxy_list or []
        self.concurrency = max(1, min(concurrency, 15))
        self.custom_messages = custom_messages if (custom_messages and len(custom_messages) > 0) else REAL_CHAT_MESSAGES
        self.wait_for_bot_reply = wait_for_bot_reply
        self.extra_options = extra_options or {}
        self._is_stopped = False
        self._dead_proxies = set()

    def _pick_messages_for_account(self) -> list[str]:
        """Chọn ngẫu nhiên từ min_msgs_per_acc..max_msgs_per_acc câu không trùng lặp."""
        count = random.randint(self.min_msgs_per_acc, self.max_msgs_per_acc)
        pool = list(dict.fromkeys(m.strip() for m in self.custom_messages if m and m.strip()))
        if len(pool) < count:
            for extra in REAL_CHAT_MESSAGES:
                if extra not in pool:
                    pool.append(extra)
        if len(pool) >= count:
            return random.sample(pool, count)
        return [random.choice(pool or REAL_CHAT_MESSAGES) for _ in range(count)]

    def stop(self):
        self._is_stopped = True

    def run(self):
        asyncio.run(self._execute_async())

    def _get_proxy_for_index(self, idx: int) -> ProxyModel | None:
        if not self.proxy_list:
            return None
        valid_proxies = [p for p in self.proxy_list if p not in self._dead_proxies]
        if not valid_proxies:
            return None
        proxy_str = valid_proxies[(idx - 1) % len(valid_proxies)].strip()
        if not proxy_str:
            return None
        try:
            return ProxyModel.from_string(proxy_str)
        except Exception as e:
            self.sig_log.emit(f"⚠️ Proxy không đúng định dạng [{proxy_str}]: {e}", "WARNING")
            return None

    async def _execute_async(self):
        selected_emails = list(self.extra_options.get("selected_emails") or [])
        if "AUTO TRỌN GÓI" in self.mode:
            target_bot = self.bot_ids[0] if self.bot_ids else DEFAULT_TARGET_BOT_ID
            ok, fail, total_kon = await run_all_in_one_pipeline(
                api_key="ADMIN_HAI_DANG",
                mail_provider_name=str(self.extra_options.get("mail_provider") or "bamboommo_com"),
                mail_api_key=str(self.extra_options.get("mail_api_key") or ""),
                bot_id=target_bot,
                album_price=int(self.extra_options.get("album_price") or 180),
                target_total_kon=int(self.extra_options.get("target_total_kon") or self.account_count or 360),
                purchase_option=str(self.extra_options.get("purchase_option") or "auto"),
                ld_limit=int(self.extra_options.get("ld_limit") or 1),
                proxy_list=self.proxy_list,
                warmup_msgs_range=(self.min_msgs_per_acc, self.max_msgs_per_acc),
                reuse_vault_first=bool(self.extra_options.get("reuse_vault_first", False)),
                log_fn=lambda m, lvl: self.sig_log.emit(m, lvl),
                progress_fn=lambda c, t: self.sig_progress.emit(c, t),
                stat_fn=lambda s, f: self.sig_stat_update.emit(s, f),
                is_stopped_fn=lambda: self._is_stopped,
                account_update_fn=lambda d: self.sig_account_update.emit(d),
            )
            self.sig_log.emit(
                f"🏁 HOÀN TẤT AUTO TRỌN GÓI: Đã mua {ok} lượt ({total_kon} kon) | Lỗi/Chưa đủ kon: {fail} acc.",
                "SUCCESS" if ok > 0 else "WARNING",
            )
            self.sig_finished.emit(ok, fail)
        elif "BƯỚC 1" in self.mode or "CÀY FULL" in self.mode:
            ok, fail = await run_create_and_farm_full_ads_pipeline(
                api_key="ADMIN_HAI_DANG",
                mail_provider_name=str(self.extra_options.get("mail_provider") or "bamboommo_com"),
                mail_api_key=str(self.extra_options.get("mail_api_key") or ""),
                target_new_accounts=self.account_count,
                ld_limit=int(self.extra_options.get("ld_limit") or 1),
                proxy_list=self.proxy_list,
                drain_existing_ready_pool=bool(self.extra_options.get("drain_existing_ready_pool", False)),
                selected_emails=selected_emails,
                warmup_bot_id=self.bot_ids[0] if self.bot_ids else DEFAULT_TARGET_BOT_ID,
                log_fn=lambda m, lvl: self.sig_log.emit(m, lvl),
                progress_fn=lambda c, t: self.sig_progress.emit(c, t),
                stat_fn=lambda s, f: self.sig_stat_update.emit(s, f),
                is_stopped_fn=lambda: self._is_stopped,
                account_update_fn=lambda d: self.sig_account_update.emit(d),
            )
            self.sig_log.emit(
                f"🏁 KẾT THÚC BƯỚC 1 (TẠO ACC & CÀY FULL QUẢNG CÁO VÀO KHO): Đã lưu {ok} acc | Lỗi {fail} lượt.",
                "SUCCESS" if ok > 0 else "WARNING",
            )
            self.sig_finished.emit(ok, fail)
        elif "BƯỚC 3" in self.mode or "MUA ALBUM" in self.mode:
            target_bot = self.bot_ids[0] if self.bot_ids else DEFAULT_TARGET_BOT_ID
            buy_opt = str(self.extra_options.get("purchase_option") or "auto")
            ok, fail = await run_buy_albums_from_pool_pipeline(
                api_key="ADMIN_HAI_DANG",
                bot_id=target_bot,
                album_price=int(self.extra_options.get("album_price") or 180),
                target_purchases=self.account_count,
                purchase_option=buy_opt,
                only_warmed_up=bool(self.extra_options.get("only_warmed_up", False)),
                auto_warmup_if_needed=bool(self.extra_options.get("auto_warmup_if_needed", True)),
                warmup_msgs_range=(self.min_msgs_per_acc, self.max_msgs_per_acc),
                selected_emails=selected_emails,
                concurrency=self.concurrency,
                proxy_list=self.proxy_list,
                log_fn=lambda m, lvl: self.sig_log.emit(m, lvl),
                progress_fn=lambda c, t: self.sig_progress.emit(c, t),
                stat_fn=lambda s, f: self.sig_stat_update.emit(s, f),
                is_stopped_fn=lambda: self._is_stopped,
                account_update_fn=lambda d: self.sig_account_update.emit(d),
            )
            self.sig_log.emit(
                f"🏁 KẾT THÚC BƯỚC 3 ({buy_opt}): Thành công {ok} lượt | Lỗi {fail} acc.",
                "SUCCESS" if ok > 0 else "WARNING",
            )
            self.sig_finished.emit(ok, fail)
        elif "Guest" in self.mode or "BƠM KHÁCH" in self.mode:
            await self._run_guest_mode()
        else:
            await self._run_pool_mode()

    async def _poll_http_stream_until_finished(self, fetcher: MiraimindFetcher, msg_id: str, timeout: float = 45.0) -> str:
        """Poll pull_chat_stream_raw(msg_id) cho tới khi Bot stream xong hoàn toàn (streamStatus == 'finished')."""
        if not msg_id:
            return ""
        pull_fn = getattr(fetcher, "pull_chat_stream_raw", None)
        if not callable(pull_fn):
            return ""
        deadline = time.time() + timeout
        last_text = ""
        while time.time() < deadline and not self._is_stopped:
            try:
                res = await pull_fn(str(msg_id), timeout=12.0)
                data = res.get("data", {}) if isinstance(res, dict) else {}
                if isinstance(data, dict):
                    txt_list = data.get("textList")
                    if isinstance(txt_list, list) and txt_list:
                        last_text = "".join(str(x) for x in txt_list if x)
                    elif data.get("text") or data.get("content"):
                        last_text = str(data.get("text") or data.get("content") or "")
                    status = str(data.get("streamStatus") or data.get("status") or "").lower()
                    if status in ("finished", "done", "end", "completed", "2") or data.get("isEnd") is True:
                        return last_text.strip()
            except Exception:
                pass
            await asyncio.sleep(1.2)
        return last_text.strip()

    async def _send_pool_engagement_messages_safe(
        self,
        fetcher: MiraimindFetcher,
        bot_id: str,
        used_msgs: list[str],
        bot_display_name: str = "Bot",
        account_email: str = "",
    ) -> int:
        """Fallback HTTP Chat cho Acc Pool cũ đã hết hạn token Photon TCP: gửi tương tác phòng chat & đợi Bot trả lời xong mới gửi câu tiếp theo."""
        total_msgs = len(used_msgs)
        if total_msgs <= 0:
            return 0
        sent_ok = 0

        # Chỉ bắt đúng trường quickReplyId (không bắt trường id chung để tránh dính category id)
        qr_ids: list[str] = []
        try:
            ql_fn = getattr(fetcher, "get_quick_reply_list_raw", None)
            if callable(ql_fn):
                ql_res = await ql_fn(timeout=10.0)
                blob = json.dumps(ql_res, ensure_ascii=False, default=str)
                for m in re.findall(r'"quickReplyId"\s*:\s*"([^"]+)"', blob):
                    if m and m not in qr_ids:
                        qr_ids.append(m)
        except Exception:
            pass

        default_qrs = [
            "touch_hair", "pinch_cheek", "front_hug", "back_hug",
            "touch_leg", "pinch_ear", "lift_up", "kiss",
            "kiss_neck", "smell", "tickle", "scene_continue",
        ]
        for d_id in default_qrs:
            if d_id not in qr_ids:
                qr_ids.append(d_id)

        for m_idx in range(1, total_msgs + 1):
            if self._is_stopped:
                break

            msg_text = used_msgs[m_idx - 1]
            qid = qr_ids[(m_idx - 1) % len(qr_ids)]
            self.sig_log.emit(f"    💬 [{m_idx}/{total_msgs}] Bạn: \"{msg_text}\"", "INFO")

            sent = False
            reply_text = ""
            last_ec = None
            last_em = ""
            terminal_stop = False

            for attempt in range(12):
                if self._is_stopped:
                    break
                cur_qid = qr_ids[(m_idx - 1 + attempt) % len(qr_ids)]
                try:
                    res = await fetcher._authenticated_post(
                        "https://api.miraimind.ai/miraimind-server/api/app/chat/quickReply",
                        {"botId": bot_id, "quickReplyId": cur_qid, "sceneId": "0"},
                        timeout=15.0,
                    )
                    ec = res.get("ec", 0) if isinstance(res, dict) else 0
                    em = str(res.get("em") or res.get("errmsg") or res.get("message") or "") if isinstance(res, dict) else ""
                    last_ec, last_em = ec, em
                    if ec == 0:
                        sent = True
                        data_obj = res.get("data", {}) if isinstance(res, dict) else {}
                        msg_id = ""
                        if isinstance(data_obj, dict):
                            msg_id = str(
                                data_obj.get("msgId")
                                or data_obj.get("botMsgId")
                                or data_obj.get("replyMsgId")
                                or data_obj.get("id")
                                or ""
                            ).strip()
                            reply_text = str(data_obj.get("text") or data_obj.get("content") or "").strip()
                        if msg_id and self.wait_for_bot_reply:
                            polled = await self._poll_http_stream_until_finished(fetcher, msg_id, timeout=45.0)
                            if polled:
                                reply_text = polled
                        elif self.wait_for_bot_reply:
                            await asyncio.sleep(4.0)
                        break
                    elif ec == 55557:
                        # Server báo Bot vẫn đang gõ câu trước -> bắt buộc đợi Bot trả lời xong mới gửi lại cùng qid!
                        await asyncio.sleep(3.0)
                    elif ec in (50001, 50011, 50012):
                        # Hết kẹo / hết lượt chat miễn phí hoặc char khóa chat trả phí -> dừng luôn không lặp vô ích
                        terminal_stop = True
                        break
                    else:
                        # Nếu qid hiện tại không hợp lệ cho bot này, thử sang qid tiếp theo trong danh sách
                        if attempt >= 3:
                            break
                        await asyncio.sleep(1.0)
                except Exception as post_err:
                    last_em = str(post_err)
                    await asyncio.sleep(2.0)

            if sent:
                sent_ok += 1
                if account_email:
                    self.sig_account_update.emit(
                        {
                            "email": account_email,
                            "status": f"💬 Đang chat {sent_ok}/{total_msgs} câu ({bot_display_name})...",
                        }
                    )
                if reply_text:
                    clean_r = reply_text.replace("\n", " ")
                    if len(clean_r) > 90:
                        clean_r = clean_r[:90] + "..."
                    self.sig_log.emit(f"    🤖 {bot_display_name} phản hồi xong: \"{clean_r}\"", "SUCCESS")
                else:
                    self.sig_log.emit(f"    🤖 {bot_display_name} đã phản hồi hoàn tất!", "SUCCESS")
            else:
                self.sig_log.emit(
                    f"    ⚠️ Server từ chối lượt {m_idx}: ec={last_ec}, chi tiết='{last_em}'",
                    "WARNING",
                )
                if terminal_stop:
                    self.sig_log.emit(
                        f"    🛑 Dừng chat trên acc này do hết lượt chat miễn phí/kẹo hoặc char yêu cầu mở khóa (ec={last_ec}: {last_em}).",
                        "ERROR",
                    )
                    break

            if m_idx < total_msgs and not self._is_stopped:
                await asyncio.sleep(random.uniform(1.8, 3.0))

        return sent_ok

    async def _send_photon_messages_safe(
        self,
        bot_id: str,
        sender_id: str,
        im_token: str,
        dev: DeviceProfile,
        used_msgs: list[str],
        bot_display_name: str = "Bot",
    ) -> int:
        """
        Gửi chuỗi tin nhắn qua kết nối Photon IM thật.
        Chuẩn TTMTool gốc: sender_id bắt đầu bằng 'U' -> login_type='user', còn 'G...' -> login_type='guest'.
        Kiểm tra chặt auth ACK và kiểm tra phản hồi thật sự có nội dung/chunk trước khi tính thành công.
        """
        login_type = "user" if str(sender_id).startswith("U") else "guest"
        client = None
        sent_count = 0

        async def _connect_and_auth() -> PhotonChatClient:
            c = PhotonChatClient()
            await c.connect(timeout=10.0)
            auth_res = await c.authenticate(user_id=sender_id, im_token=im_token, device=dev, timeout=10.0)
            if isinstance(auth_res, dict) and not auth_res.get("ok", True):
                raw_ack = str(auth_res.get("raw_ack", ""))[:100]
                await c.close()
                raise RuntimeError(f"Photon Auth bị từ chối ({raw_ack})")
            return c

        try:
            client = await _connect_and_auth()
            total = len(used_msgs)

            for m_i, msg_text in enumerate(used_msgs, start=1):
                if self._is_stopped:
                    break

                if client is None or not getattr(client, "is_connected", True):
                    try:
                        if client is not None:
                            await client.close()
                    except Exception:
                        pass
                    client = await _connect_and_auth()

                self.sig_log.emit(f"    💬 [{m_i}/{total}] Bạn: \"{msg_text}\"", "INFO")

                if self.wait_for_bot_reply:
                    try:
                        chat_res = await asyncio.wait_for(
                            client.chat(
                                bot_id=bot_id,
                                text=msg_text,
                                scene_id="0",
                                login_type=login_type,
                                timeout=45.0,
                            ),
                            timeout=48.0,
                        )
                        bot_reply = str(getattr(chat_res, "text", "") or getattr(chat_res, "final_text", "") or "").strip()
                        chunks = getattr(chat_res, "chunks", None) or []
                        raw_packets = getattr(chat_res, "raw_packets", None) or []
                        if not bot_reply and not chunks:
                            raw_preview = json.dumps(raw_packets[:2], ensure_ascii=False, default=str)[:180] if raw_packets else "EOF/0 gói"
                            raise RuntimeError(f"Photon không trả nội dung ({raw_preview})")

                        sent_count += 1
                        if bot_reply:
                            clean_reply = bot_reply.replace("\n", " ")
                            if len(clean_reply) > 90:
                                clean_reply = clean_reply[:90] + "..."
                            self.sig_log.emit(f"    🤖 {bot_display_name} phản hồi xong: \"{clean_reply}\"", "SUCCESS")
                        else:
                            self.sig_log.emit(f"    🤖 {bot_display_name} đã phản hồi hoàn tất ({len(chunks)} gói)", "SUCCESS")
                    except asyncio.TimeoutError:
                        sent_count += 1
                        self.sig_log.emit(
                            f"    ⏳ {bot_display_name} phản hồi dài (>45s), đợi dứt luồng rồi mới nhắn câu kế tiếp...",
                            "WARNING",
                        )
                        try:
                            await client.close()
                        except Exception:
                            pass
                        client = None
                        await asyncio.sleep(4.0)
                    except Exception as chat_err:
                        # Nếu ngay câu 1 đã bị từ chối/rỗng luồng -> thoát sớm để chuyển sang luồng HTTP Chat chờ stream
                        if m_i == 1 and sent_count == 0:
                            raise chat_err

                        self.sig_log.emit(
                            f"    ⚠️ Gián đoạn luồng câu {m_i} ({chat_err}), đang kết nối lại Photon IM...",
                            "WARNING",
                        )
                        try:
                            if client is not None:
                                await client.close()
                        except Exception:
                            pass
                        client = None
                        await asyncio.sleep(3.0)
                        try:
                            client = await _connect_and_auth()
                            chat_res = await asyncio.wait_for(
                                client.chat(
                                    bot_id=bot_id,
                                    text=msg_text,
                                    scene_id="0",
                                    login_type=login_type,
                                    timeout=45.0,
                                ),
                                timeout=48.0,
                            )
                            bot_reply = str(getattr(chat_res, "text", "") or getattr(chat_res, "final_text", "") or "").strip()
                            chunks = getattr(chat_res, "chunks", None) or []
                            if not bot_reply and not chunks:
                                break
                            sent_count += 1
                            clean_reply = bot_reply.replace("\n", " ")[:90]
                            self.sig_log.emit(
                                f"    🤖 {bot_display_name} phản hồi xong (sau khi nối lại): \"{clean_reply}\"",
                                "SUCCESS",
                            )
                        except Exception as retry_err:
                            self.sig_log.emit(f"    ⚠️ Dừng luồng Photon sau khi thử lại: {retry_err}", "WARNING")
                            break
                else:
                    try:
                        await client.send_text(
                            bot_id=bot_id,
                            text=msg_text,
                            scene_id="0",
                            login_type=login_type,
                            wait_for_ack=True,
                            ack_timeout=5.0,
                        )
                        sent_count += 1
                        self.sig_log.emit("    ✅ [Server ACK] Đã ghi nhận tin nhắn vào máy chủ!", "SUCCESS")
                    except Exception as send_err:
                        self.sig_log.emit(f"    ⚠️ Lỗi gửi tin nhắn: {send_err}", "WARNING")
                        if m_i == 1 and sent_count == 0:
                            break

                # Chỉ sau khi Bot đã phản hồi xong hoàn toàn mới nghỉ 1.5 - 2.8s rồi gửi câu tiếp theo
                if m_i < total and not self._is_stopped:
                    delay = random.uniform(1.5, 2.8) if self.wait_for_bot_reply else random.uniform(0.8, 1.4)
                    await asyncio.sleep(delay)

        except Exception as e:
            self.sig_log.emit(f"    ℹ️ Chuyển khỏi Photon TCP ({e})", "WARNING")
        finally:
            if client:
                try:
                    await client.close()
                except Exception:
                    pass
        return sent_count

    async def _run_pool_mode(self):
        """Mode 1: Phục hồi Acc từ Kho Gmail & Chat tương tác bot."""
        success_count = 0
        fail_count = 0
        lock = asyncio.Lock()

        bot_str = ", ".join(self.bot_ids)
        proxy_info = f" | 🌐 Xoay tua {len(self.proxy_list)} Proxy" if self.proxy_list else " | 🌐 Kết nối Trực tiếp (Direct IP)"
        self.sig_log.emit(
            f"🚀 [QUY TRÌNH NUÔI KHO GMAIL] Bắt đầu lấy {self.account_count} tài khoản từ Kho để tương tác nuôi acc (Target Bot: {bot_str}){proxy_info}...",
            "INFO"
        )

        dev_id = get_device_id()
        client = CloudJobClient(base_url=MIRAIMIND_WORKER_URL, api_key="ADMIN_HAI_DANG", device_id=dev_id)

        selected_emails = list(self.extra_options.get("selected_emails") or [])
        try:
            if selected_emails:
                self.sig_log.emit(
                    f"🔍 Đang lấy đúng {len(selected_emails)} tài khoản bạn đã tích chọn trên Danh Sách Acc...",
                    "INFO",
                )
            else:
                self.sig_log.emit("🔍 Đang lấy danh sách tài khoản từ Kho Gmail (gồm cả Acc vừa cày full QC)...", "INFO")
            leases = await collect_pool_accounts_for_warmup(
                client,
                self.account_count,
                selected_emails=selected_emails,
            )
        except Exception as e:
            self.sig_log.emit(f"❌ Không thể lấy tài khoản từ Kho: {e}", "ERROR")
            try:
                await client.stop()
            except Exception:
                pass
            self.sig_finished.emit(0, 0)
            return

        total_accounts = len(leases)
        if total_accounts == 0:
            self.sig_log.emit("⚠️ Kho hiện chưa có tài khoản nào khả dụng để nuôi chat (hãy chạy Bước 1 tạo & cày QC trước).", "WARNING")
            try:
                await client.stop()
            except Exception:
                pass
            self.sig_finished.emit(0, 0)
            return

        self.sig_log.emit(f"✅ Đã nhận thành công {total_accounts} tài khoản từ Kho. Đang phân phối {self.concurrency} luồng xử lý...", "SUCCESS")

        sem = asyncio.Semaphore(self.concurrency)

        async def _process_acc(idx: int, acc: dict):
            nonlocal success_count, fail_count
            if self._is_stopped:
                return

            email = acc.get("email", f"Acc_{idx}")
            uid = acc.get("uid") or acc.get("id") or acc.get("chat_user_id") or "Unknown"
            raw_session = acc.get("session_state")
            acc_id = acc.get("account_id")
            proxy_model = self._get_proxy_for_index(idx)
            proxy_log_str = f" [Proxy: {proxy_model.host}:{proxy_model.port}]" if proxy_model else ""

            async with sem:
                if self._is_stopped:
                    return

                self.sig_log.emit(f"[{idx}/{total_accounts}] ⏳ Bắt đầu xử lý: {email} (UID: {uid}){proxy_log_str}...", "INFO")
                self.sig_account_update.emit(
                    {
                        "email": email,
                        "uid": str(uid),
                        "status": "💬 Đang mở phòng chat...",
                    }
                )

                if not raw_session:
                    self.sig_log.emit(f"  -> ⚠️ Tài khoản {email} không có session_state lưu trữ, bỏ qua.", "WARNING")
                    async with lock:
                        fail_count += 1
                        self.sig_progress.emit(success_count, total_accounts)
                        self.sig_stat_update.emit(success_count, fail_count)
                    return

                try:
                    sdata = raw_session if isinstance(raw_session, dict) else json.loads(raw_session)
                    dev = DeviceProfile.model_validate(sdata["device"])
                    state = AuthenticatedSessionState(
                        device=dev,
                        session_crypto_key=sdata.get("session_crypto_key"),
                        common_ext_local_time=sdata.get("common_ext_local_time")
                    )

                    fetcher = MiraimindFetcher(device=dev, cloud_client=client, proxy=proxy_model)
                    fetcher.restore_authenticated_session(state)
                    self.sig_log.emit(f"  -> ♻️ ĐÃ PHỤC HỒI PHIÊN ĐĂNG NHẬP THÀNH CÔNG cho {email}!", "SUCCESS")

                    # Kích hoạt 4 API mở app đầu phiên giống Android thật
                    for warmup_fn_name in (
                        "track_resume_foreground_raw",
                        "get_user_bot_list_raw",
                        "get_group_chat_list_raw",
                        "get_user_scenario_list_raw",
                    ):
                        warmup_fn = getattr(fetcher, warmup_fn_name, None)
                        if callable(warmup_fn):
                            try:
                                await warmup_fn(timeout=12.0)
                            except Exception:
                                pass

                    sender_id = str(
                        getattr(dev, "chat_user_id", "")
                        or acc.get("chat_user_id")
                        or getattr(dev, "business_user_id", "")
                        or getattr(dev, "uid", "")
                        or acc.get("uid")
                        or ""
                    ).strip()
                    im_token = str(getattr(dev, "session_id", "") or "").strip()

                    # Loop through all target bots (tự chọn đúng bot chat nuôi: Free -> chính Char đó; Trả phí -> C20041431)
                    resolved_warmed_bots: list[str] = []
                    for target_bot in self.bot_ids:
                        if self._is_stopped:
                            break

                        chat_bot_id, is_target_paid, target_unlock_price, target_bot_name = await resolve_warmup_bot_for_target(
                            target_bot, fetcher=fetcher, default_bot_id=DEFAULT_TARGET_BOT_ID
                        )
                        if is_target_paid and chat_bot_id != target_bot:
                            self.sig_log.emit(
                                f"  -> 🔒 Char {target_bot_name} ({target_bot}) là Char TRẢ PHÍ ({target_unlock_price} kon) -> Tự chuyển sang mở Char mặc định {chat_bot_id} để chat nuôi Acc!",
                                "WARNING",
                            )
                        else:
                            self.sig_log.emit(
                                f"  -> 💬 Char {target_bot_name} ({target_bot}) cho chat MIỄN PHÍ -> Mở trực tiếp chính Char {chat_bot_id} để chat nuôi Acc!",
                                "INFO",
                            )
                        resolved_warmed_bots.append(chat_bot_id)

                        self.sig_log.emit(f"  -> 🚪 Mở phòng chat bot {chat_bot_id} ({email})...", "INFO")
                        try:
                            res_enter = await fetcher.enter_chat_session(bot_id=chat_bot_id, scene_id="0")
                        except Exception as net_err:
                            if proxy_model:
                                self._dead_proxies.add(f"{proxy_model.host}:{proxy_model.port}")
                                self.sig_log.emit(f"    ⚠️ Proxy [{proxy_model.host}:{proxy_model.port}] lỗi ({net_err}), chuyển ngay sang Direct IP...", "WARNING")
                                fetcher = MiraimindFetcher(device=dev, cloud_client=client, proxy=None)
                                fetcher.restore_authenticated_session(state)
                                res_enter = await fetcher.enter_chat_session(bot_id=chat_bot_id, scene_id="0")
                            else:
                                raise net_err

                        bot_info_data = res_enter.get("bot_info", {}).get("data", {}) if isinstance(res_enter, dict) else {}
                        bot_name = bot_info_data.get("botName", chat_bot_id) if isinstance(bot_info_data, dict) else chat_bot_id
                        free_info = res_enter.get("new_chat_free_count", {}) if isinstance(res_enter, dict) else {}
                        free_data = free_info.get("data", free_info) if isinstance(free_info, dict) else {}

                        wallet_summary = ""
                        try:
                            bal_res = await fetcher.get_user_balance_raw(timeout=10.0)
                            bdata = bal_res.get("data", {}) if isinstance(bal_res, dict) else {}
                            if isinstance(bdata, dict):
                                wallet_summary = f"chatCoin={bdata.get('chatCoinNum', '?')}, tổng={bdata.get('coinNum', '?')}"
                        except Exception:
                            pass
                        self.sig_log.emit(
                            f"    ℹ️ Trạng thái trước khi chat: Ví [{wallet_summary or 'N/A'}] | FreeChat={json.dumps(free_data, ensure_ascii=False, default=str)[:80]}",
                            "INFO",
                        )

                        used_msgs = self._pick_messages_for_account()
                        self.sig_account_update.emit(
                            {
                                "email": email,
                                "uid": str(uid),
                                "status": f"💬 Đang chat 0/{len(used_msgs)} câu ({bot_name})...",
                            }
                        )
                        self.sig_log.emit(
                            f"  -> 💬 Bắt đầu phiên chat Photon IM {len(used_msgs)} câu với {bot_name} ({chat_bot_id}, chờ phản hồi xong từng câu)...",
                            "INFO",
                        )
                        sent_photon = 0
                        if sender_id and im_token:
                            sent_photon = await self._send_photon_messages_safe(
                                chat_bot_id, sender_id, im_token, dev, used_msgs, bot_name
                            )
                        sent_http = 0
                        if sent_photon == 0 and not self._is_stopped:
                            self.sig_log.emit(
                                "    ⚠️ Không gửi được qua Photon IM, chuyển sang fallback tương tác phòng chat...",
                                "WARNING",
                            )
                            sent_http = await self._send_pool_engagement_messages_safe(
                                fetcher, chat_bot_id, used_msgs, bot_name, account_email=email
                            )
                        actual_sent = max(int(sent_photon or 0), int(sent_http or 0))

                        await fetcher.exit_chat_session(bot_id=chat_bot_id)

                        # Kiểm tra cổng quảng cáo sau khi mồi tương tác
                        ad_note = ""
                        get_ad_fn = getattr(fetcher, "get_ad_bonus_info", None)
                        if callable(get_ad_fn):
                            try:
                                ad_info = await get_ad_fn()
                                st = ad_info.get("show_type") if isinstance(ad_info, dict) else getattr(ad_info, "show_type", None)
                                if st is not None:
                                    ad_note = f" | Cổng AdMob showType={st}"
                            except Exception:
                                pass

                        self.sig_log.emit(
                            f"  -> 🎉 Acc {email} đã hoàn tất tương tác {actual_sent} câu với {bot_name} ({chat_bot_id}){ad_note}!",
                            "SUCCESS",
                        )

                    latest_candies = acc.get("wallet_candies", 0)
                    try:
                        from core.platforms.miraimind.runners.album_topup_job_runner import _read_wallet
                        sp_after, _ = await _read_wallet(fetcher, None)
                        if sp_after is not None:
                            latest_candies = int(sp_after)
                    except Exception:
                        pass

                    rec_warmed = upsert_vault_record(
                        email,
                        {
                            "email": email,
                            "account_id": str(acc_id or uid or ""),
                            "uid": str(uid or ""),
                            "chat_user_id": str(sender_id or uid or ""),
                            "wallet_candies": int(latest_candies or 0),
                            "session_state": sdata,
                            "warmed_up": True,
                            "warmed_msgs_count": int(actual_sent),
                            "last_warmed_bots": resolved_warmed_bots or list(self.bot_ids),
                            "live_status": "✅ Đã nuôi xong (Sẵn sàng mua)",
                        },
                    )
                    self.sig_account_update.emit(rec_warmed)

                    async with lock:
                        success_count += 1
                        self.sig_progress.emit(success_count, total_accounts)
                        self.sig_stat_update.emit(success_count, fail_count)

                except Exception as acc_err:
                    self.sig_log.emit(f"  -> ❌ Lỗi tương tác {email}: {acc_err}", "ERROR")
                    async with lock:
                        fail_count += 1
                        self.sig_progress.emit(success_count, total_accounts)
                        self.sig_stat_update.emit(success_count, fail_count)
                finally:
                    if acc_id and acc.get("_leased_from_cloud", True):
                        try:
                            await client.release_ad_pool_account(platform="miraimind", account_id=str(acc_id))
                        except Exception:
                            pass

        tasks = [_process_acc(idx, acc) for idx, acc in enumerate(leases, start=1)]
        await asyncio.gather(*tasks, return_exceptions=True)

        try:
            await client.stop()
        except Exception:
            pass

        self.sig_log.emit(
            f"🏁 ĐÃ HOÀN TẤT BƯỚC 2 (NUÔI ACC KHO GMAIL)! Thành công: {success_count} acc | Thất bại: {fail_count} acc. "
            f"(Giờ bạn có thể chuyển sang Bước 3 để Mua Album!)",
            "SUCCESS"
        )
        self.sig_finished.emit(success_count, fail_count)

    async def _run_guest_mode(self):
        """Mode 2: Bơm Tăng Người Nhắn (Tự Động Bù Lỗi - Đảm Bảo Đạt Đủ Target 100%)."""
        target_success = self.account_count
        success_count = 0
        fail_count = 0
        attempt_counter = 0
        max_total_attempts = target_success * 4  # Giới hạn an toàn chống lặp vô tận
        lock = asyncio.Lock()

        bot_str = ", ".join(self.bot_ids)
        proxy_info = f" | 🌐 Xoay tua {len(self.proxy_list)} Proxy" if self.proxy_list else " | 🌐 Kết nối Trực tiếp (Direct IP)"
        self.sig_log.emit(f"🔥 BẮT ĐẦU CHIẾN DỊCH BƠM TĂNG NGƯỜI NHẮN CHO BOT [{bot_str}]", "INFO")
        self.sig_log.emit(
            f"🎯 Mục tiêu: Đủ {target_success} Khách Mới thành công | {self.msgs_per_acc} tin nhắn/khách | Chạy {self.concurrency} luồng song song{proxy_info}.",
            "INFO"
        )

        dev_id = get_device_id()
        client = CloudJobClient(base_url=MIRAIMIND_WORKER_URL, api_key="ADMIN_HAI_DANG", device_id=dev_id)

        async def _guest_worker_task(worker_id: int):
            nonlocal success_count, fail_count, attempt_counter
            while not self._is_stopped and success_count < target_success and attempt_counter < max_total_attempts:
                async with lock:
                    if success_count >= target_success or self._is_stopped:
                        break
                    attempt_counter += 1
                    current_attempt = attempt_counter

                proxy_model = self._get_proxy_for_index(current_attempt)
                proxy_log_str = f" qua Proxy [{proxy_model.host}:{proxy_model.port}]" if proxy_model else ""

                self.sig_log.emit(
                    f"[Khách #{current_attempt} | Đã xong: {success_count}/{target_success}] 🚀 Đang khởi tạo Guest{proxy_log_str}...",
                    "INFO"
                )

                try:
                    dev = DeviceProfile()
                    fetcher = MiraimindFetcher(device=dev, cloud_client=client, proxy=proxy_model)

                    # 1. Login Guest with instant fallback
                    try:
                        res_login = await fetcher.login_guest()
                    except Exception as net_err:
                        if proxy_model:
                            self._dead_proxies.add(f"{proxy_model.host}:{proxy_model.port}")
                            self.sig_log.emit(
                                f"    ⚠️ Proxy [{proxy_model.host}:{proxy_model.port}] lỗi ({net_err}), tự động chuyển sang IP Trực Tiếp (Direct IP)...",
                                "WARNING"
                            )
                            fetcher = MiraimindFetcher(device=dev, cloud_client=client, proxy=None)
                            res_login = await fetcher.login_guest()
                        else:
                            raise net_err

                    ldata = res_login.get("data", {}) if isinstance(res_login, dict) else getattr(res_login, "data", {})
                    if hasattr(ldata, "model_dump"):
                        ldata = ldata.model_dump()
                    elif hasattr(ldata, "__dict__"):
                        ldata = ldata.__dict__

                    chat_user_id = ldata.get("chatUserId") or ldata.get("uid") or ""
                    im_token = ldata.get("imToken") or ldata.get("sessionId")
                    session_id = ldata.get("sessionId") or im_token

                    if not chat_user_id or not im_token:
                        raise RuntimeError(f"Momo không trả về chatUserId/imToken hợp lệ: {ldata}")

                    dev.chat_user_id = chat_user_id
                    dev.session_id = session_id
                    dev.uid = chat_user_id
                    fetcher.chat_user_id = chat_user_id
                    fetcher.session_id = session_id

                    self.sig_log.emit(f"  -> ✅ [Guest #{current_attempt}] Đăng ký thành công: UID={chat_user_id}", "SUCCESS")

                    # 2. Loop through all target bots for this guest
                    for target_bot in self.bot_ids:
                        if self._is_stopped:
                            break
                        try:
                            res_enter = await fetcher.enter_chat_session(bot_id=target_bot, scene_id="0")
                        except Exception as net_err2:
                            if fetcher.proxy:
                                self._dead_proxies.add(f"{fetcher.proxy.host}:{fetcher.proxy.port}")
                                self.sig_log.emit(f"    ⚠️ Proxy lỗi khi vào chat, tự động chuyển Direct IP...", "WARNING")
                                fetcher = MiraimindFetcher(device=dev, cloud_client=client, proxy=None)
                                fetcher.chat_user_id = chat_user_id
                                fetcher.session_id = session_id
                                res_enter = await fetcher.enter_chat_session(bot_id=target_bot, scene_id="0")
                            else:
                                raise net_err2

                        bot_info_data = res_enter.get("bot_info", {}).get("data", {}) if isinstance(res_enter, dict) else {}
                        bot_name = bot_info_data.get("botName", target_bot) if isinstance(bot_info_data, dict) else target_bot
                        free_info = res_enter.get("new_chat_free_count", {}) if isinstance(res_enter, dict) else {}
                        free_data = free_info.get("data", free_info) if isinstance(free_info, dict) else {}

                        wallet_summary = ""
                        try:
                            bal_res = await fetcher.get_user_balance_raw(timeout=10.0)
                            bdata = bal_res.get("data", {}) if isinstance(bal_res, dict) else {}
                            if isinstance(bdata, dict):
                                wallet_summary = f"chatCoin={bdata.get('chatCoinNum', '?')}, tổng={bdata.get('coinNum', '?')}"
                        except Exception:
                            pass
                        self.sig_log.emit(
                            f"    ℹ️ Trạng thái trước khi chat: Ví [{wallet_summary or 'N/A'}] | FreeChat={json.dumps(free_data, ensure_ascii=False, default=str)[:80]}",
                            "INFO",
                        )

                        used_msgs = self._pick_messages_for_account()
                        await self._send_photon_messages_safe(target_bot, chat_user_id, im_token, dev, used_msgs, bot_name)

                        await fetcher.exit_chat_session(bot_id=target_bot)
                        self.sig_log.emit(
                            f"  -> 🎉 [Guest #{current_attempt}] ĐÃ TĂNG +1 NGƯỜI NHẮN CHO BOT {bot_name} ({target_bot})!",
                            "SUCCESS"
                        )

                    async with lock:
                        success_count += 1
                        self.sig_progress.emit(success_count, target_success)
                        self.sig_stat_update.emit(success_count, fail_count)

                except Exception as err:
                    async with lock:
                        fail_count += 1
                        self.sig_stat_update.emit(success_count, fail_count)
                    self.sig_log.emit(
                        f"  -> ⚠️ Lỗi tương tác Guest #{current_attempt}: {err} (Hệ thống sẽ tự động tạo Guest khác bù vào để đủ mục tiêu)",
                        "WARNING"
                    )

        # Launch concurrency worker tasks
        worker_tasks = [_guest_worker_task(w_id) for w_id in range(self.concurrency)]
        await asyncio.gather(*worker_tasks, return_exceptions=True)

        self.sig_log.emit(
            f"🏁 ĐÃ HOÀN TẤT CHIẾN DỊCH TĂNG NGƯỜI NHẮN! Đạt mục tiêu: {success_count}/{target_success} Khách Mới thành công (Đã bỏ qua/bù {fail_count} lượt lỗi).",
            "SUCCESS"
        )
        self.sig_finished.emit(success_count, fail_count)


class OnyxBotChatWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Cày Kon MiraiMind — by Đăngđz")
        self.setMinimumSize(1080, 900)
        self.resize(1140, 940)
        self.worker_thread = None
        self.proxy_checker = None
        self.mail_checker = None
        self.link_probe_worker = None
        self.last_bot_pricing: dict | None = None
        self._last_probed_bot_id = ""
        self.mail_settings = load_mail_settings()
        self.account_rows: list[dict] = []
        self._checked_emails: set[str] = set()
        self._updating_table = False

        # Loop / Timer Support
        self.loop_timer = QTimer(self)
        self.loop_timer.timeout.connect(self._on_loop_trigger)
        self.countdown_remaining = 0

        self.link_probe_timer = QTimer(self)
        self.link_probe_timer.setSingleShot(True)
        self.link_probe_timer.timeout.connect(lambda: self._trigger_link_probe(force=False))

        self._table_refresh_timer = QTimer(self)
        self._table_refresh_timer.setSingleShot(True)
        self._table_refresh_timer.timeout.connect(self._refresh_account_table_view)

        self._setup_ui()
        self._apply_dark_theme()
        self._on_mode_changed(self.combo_mode.currentIndex())
        self._load_pool_stats_async(release_leases=False)
        self._refresh_job_history_table()
        QTimer.singleShot(300, self._check_show_update_popup)
        QTimer.singleShot(1400, lambda: self._check_github_update(silent=True))

    def _compute_tool_fingerprint(self) -> str:
        base_dir = Path(__file__).resolve().parent
        h = hashlib.sha256()
        for fname in ("onyx_bot_chat_ui.py", "onyx_album_pipeline.py", "local_miraimind_rpc.py"):
            fp = base_dir / fname
            if fp.is_file():
                h.update(fname.encode("utf-8"))
                h.update(fp.read_bytes())
        return h.hexdigest()[:16]

    def _check_show_update_popup(self):
        base_dir = Path(__file__).resolve().parent
        state_file = base_dir / "onyx_last_seen_update.json"
        cur_hash = self._compute_tool_fingerprint()
        seen_hash = ""
        try:
            if state_file.is_file():
                seen_hash = str(json.loads(state_file.read_text(encoding="utf-8")).get("seen_hash") or "")
        except Exception:
            seen_hash = ""
        if cur_hash == seen_hash:
            return
        try:
            state_file.write_text(
                json.dumps(
                    {"seen_hash": cur_hash, "seen_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        except Exception:
            pass
        bullet_lines = "\n".join(f"• {item}" for item in LATEST_CHANGELOG)
        QMessageBox.information(
            self,
            "🔔 Cập nhật mới — Cày Kon MiraiMind",
            f"Tool vừa có bản cập nhật mới (Mã build: {cur_hash}):\n\n{bullet_lines}",
        )

    def _get_local_version(self) -> str:
        vf = Path(__file__).resolve().parent / "version.json"
        try:
            if vf.is_file():
                return str(json.loads(vf.read_text(encoding="utf-8")).get("version") or "1.0.0").strip()
        except Exception:
            pass
        return "1.0.0"

    def _check_github_update(self, silent: bool = True):
        if getattr(self, "_gh_check_worker", None) is not None and self._gh_check_worker.isRunning():
            return
        self._gh_silent = bool(silent)
        if not silent:
            self.btn_check_update.setEnabled(False)
            self._append_log("⬆️ Đang kiểm tra bản cập nhật trên GitHub...", "INFO")
        self._gh_check_worker = GitHubUpdateCheckWorker()
        self._gh_check_worker.sig_result.connect(self._on_github_update_checked)
        self._gh_check_worker.start()

    def _on_github_update_checked(self, ok: bool, remote_info: dict, err: str):
        if hasattr(self, "btn_check_update"):
            self.btn_check_update.setEnabled(True)
        if not ok:
            if not getattr(self, "_gh_silent", True):
                self._append_log(f"⚠️ Không kiểm tra được Update GitHub: {err}", "WARNING")
            return
        local_ver = self._get_local_version()
        remote_ver = str(remote_info.get("version") or "").strip()
        if not remote_ver or remote_ver == local_ver:
            if not getattr(self, "_gh_silent", True):
                QMessageBox.information(self, "Cày Kon MiraiMind", f"Bạn đang dùng phiên bản mới nhất (v{local_ver}).")
            return
        notes = "\n".join(f"• {c}" for c in (remote_info.get("changelog") or []))
        ans = QMessageBox.question(
            self,
            f"⬆️ Có bản cập nhật mới v{remote_ver}",
            f"Phiên bản hiện tại: v{local_ver}\nPhiên bản mới trên GitHub: v{remote_ver}\n\n{notes}\n\nBạn có muốn tự tải và khởi động lại ngay không?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        self._append_log(f"⬇️ Đang tải bản cập nhật v{remote_ver} từ GitHub...", "INFO")
        self._gh_dl_worker = GitHubUpdateDownloadWorker(remote_info, Path(__file__).resolve().parent)
        self._gh_dl_worker.sig_done.connect(self._on_github_update_downloaded)
        self._gh_dl_worker.start()

    def _on_github_update_downloaded(self, ok: bool, msg: str):
        if not ok:
            QMessageBox.warning(self, "Lỗi Update", msg)
            self._append_log(f"❌ {msg}", "ERROR")
            return
        self._append_log(f"✅ {msg}", "SUCCESS")
        QMessageBox.information(self, "Cập nhật thành công", f"{msg}\n\nTool sẽ tự khởi động lại ngay bây giờ.")
        try:
            import subprocess
            base_dir = Path(__file__).resolve().parent
            bat = base_dir / "Onyx_Bot_Chat.bat"
            if bat.is_file():
                subprocess.Popen(["cmd", "/c", "start", "", str(bat)], cwd=str(base_dir))
            else:
                subprocess.Popen([sys.executable], cwd=str(base_dir))
        except Exception:
            pass
        self.close()

    def _setup_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(14, 12, 14, 12)
        main_layout.setSpacing(10)

        # 1. Header Banner
        header_frame = QFrame()
        header_frame.setObjectName("headerFrame")
        header_layout = QHBoxLayout(header_frame)
        header_layout.setContentsMargins(16, 10, 16, 10)

        title_layout = QVBoxLayout()
        title_layout.setSpacing(2)
        lbl_title = QLabel("⚡ CÀY KON MIRAIMIND — by Đăngđz")
        lbl_title.setObjectName("appTitle")
        lbl_subtitle = QLabel(
            "Offline 100%  •  Tạo Gmail ➜ GeoIP ➜ Cày QC ➜ Chat Cơ Bản ➜ Mua Album / Mở Khóa Char"
        )
        lbl_subtitle.setObjectName("appSubtitle")
        title_layout.addWidget(lbl_title)
        title_layout.addWidget(lbl_subtitle)
        header_layout.addLayout(title_layout)

        header_layout.addStretch()

        self.btn_check_update = QPushButton("⬆️ Check Update")
        self.btn_check_update.setObjectName("btnCheckProxy")
        self.btn_check_update.clicked.connect(lambda: self._check_github_update(silent=False))
        header_layout.addWidget(self.btn_check_update)

        self.lbl_pool_stat = QLabel("Đang kiểm tra Kho Gmail...")
        self.lbl_pool_stat.setObjectName("poolStatBadge")
        header_layout.addWidget(self.lbl_pool_stat)

        main_layout.addWidget(header_frame)

        # 2. Main 2-Column Workspace (Left: Controls | Right: Vault Table + Live Log)
        workspace_splitter = QSplitter(Qt.Horizontal)
        workspace_splitter.setChildrenCollapsible(False)

        left_scroll = QScrollArea()
        left_scroll.setObjectName("leftScroll")
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QFrame.NoFrame)
        left_scroll.setMinimumWidth(470)

        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 6, 0)
        left_layout.setSpacing(10)

        # 2A. Config Box
        config_group = QGroupBox("⚙️ Cấu Hình Chiến Dịch")
        config_layout = QGridLayout(config_group)
        config_layout.setContentsMargins(12, 12, 12, 12)
        config_layout.setSpacing(8)

        lbl_mode = QLabel("Chế độ:")
        self.combo_mode = QComboBox()
        self.combo_mode.addItem("⚡ AUTO TRỌN GÓI: TẠO ACC -> GEOIP -> CÀY QC -> CHAT NUÔI -> MUA 1 ALBUM -> ĐỦ KON MỤC TIÊU")
        self.combo_mode.addItem("🎬 BƯỚC 1: TẠO GMAIL MỚI -> CÀY FULL QC -> LƯU KHO (CHƯA MUA ALBUM)")
        self.combo_mode.addItem("💬 BƯỚC 2: LẤY ACC KHO GMAIL & NUÔI CHAT 10-15 CÂU (CHỜ PHẢN HỒI XONG)")
        self.combo_mode.addItem("🛒 BƯỚC 3: MUA ALBUM / MỞ KHÓA CHAR TỪ KHO GMAIL (CHỈ MUA KHI ĐÃ NUÔI)")
        self.combo_mode.addItem("🔥 PHỤ TRỢ: BƠM KHÁCH MỚI (Tạo Guest Tăng Người Nhắn)")
        self.combo_mode.setCurrentIndex(0)
        self.combo_mode.currentIndexChanged.connect(self._on_mode_changed)
        config_layout.addWidget(lbl_mode, 0, 0)
        config_layout.addWidget(self.combo_mode, 0, 1, 1, 3)

        self.lbl_bot = QLabel("Link / ID Char:")
        bot_input_row = QHBoxLayout()
        bot_input_row.setSpacing(6)
        self.txt_bot_id = QLineEdit()
        self.txt_bot_id.setPlaceholderText("Dán Link hoặc ID Char (VD: C19877568)")
        self.txt_bot_id.setText(DEFAULT_TARGET_BOT_URL)
        self.txt_bot_id.textChanged.connect(self._on_bot_link_changed)
        self.txt_bot_id.editingFinished.connect(lambda: self._trigger_link_probe(force=False))
        self.btn_probe_link = QPushButton("🔍 Bóc Link")
        self.btn_probe_link.setObjectName("btnCheckProxy")
        self.btn_probe_link.clicked.connect(lambda: self._trigger_link_probe(force=True))
        bot_input_row.addWidget(self.txt_bot_id, stretch=1)
        bot_input_row.addWidget(self.btn_probe_link)
        config_layout.addWidget(self.lbl_bot, 1, 0)
        config_layout.addLayout(bot_input_row, 1, 1, 1, 3)

        self.lbl_link_probe = QLabel("ℹ️ Dán Link Char để bóc ID & xem giá gợi ý (không ép ô Số Kon).")
        self.lbl_link_probe.setStyleSheet("color: #94a3b8; font-size: 11px;")
        self.lbl_link_probe.setWordWrap(True)
        config_layout.addWidget(self.lbl_link_probe, 2, 0, 1, 4)

        self.lbl_acc_count = QLabel("Số Acc:")
        self.spin_acc_count = QSpinBox()
        self.spin_acc_count.setRange(1, 100000)
        self.spin_acc_count.setValue(5)
        config_layout.addWidget(self.lbl_acc_count, 3, 0)
        config_layout.addWidget(self.spin_acc_count, 3, 1)

        self.lbl_concurrency = QLabel("Luồng:")
        self.spin_concurrency = QSpinBox()
        self.spin_concurrency.setRange(1, 15)
        self.spin_concurrency.setValue(3)
        self.spin_concurrency.setToolTip("Số lượng tài khoản xử lý cùng một lúc")
        config_layout.addWidget(self.lbl_concurrency, 3, 2)
        config_layout.addWidget(self.spin_concurrency, 3, 3)

        # --- STEP 1 WIDGETS ---
        self.step1_frame = QFrame()
        step1_grid = QGridLayout(self.step1_frame)
        step1_grid.setContentsMargins(0, 2, 0, 2)
        step1_grid.setSpacing(7)

        lbl_mail_prov = QLabel("Mail (*):")
        self.combo_mail_provider = QComboBox()
        saved_prov = str(self.mail_settings.get("selected_provider") or "otpgmail_net")
        selected_prov_idx = 0
        for idx_p, (code_p, label_p) in enumerate(MAIL_PROVIDER_OPTIONS):
            self.combo_mail_provider.addItem(label_p, code_p)
            if code_p == saved_prov:
                selected_prov_idx = idx_p
        self.combo_mail_provider.setCurrentIndex(selected_prov_idx)
        self.combo_mail_provider.currentIndexChanged.connect(self._on_mail_provider_changed)

        lbl_ld = QLabel("Số LD:")
        self.spin_ld_limit = QSpinBox()
        self.spin_ld_limit.setRange(1, 10)
        self.spin_ld_limit.setValue(1)
        self.spin_ld_limit.setToolTip("Số lượng giả lập LDPlayer chạy cày quảng cáo song song")

        step1_grid.addWidget(lbl_mail_prov, 0, 0)
        step1_grid.addWidget(self.combo_mail_provider, 0, 1)
        step1_grid.addWidget(lbl_ld, 0, 2)
        step1_grid.addWidget(self.spin_ld_limit, 0, 3)

        lbl_mail_key = QLabel("Key Mail (*):")
        key_row_layout = QHBoxLayout()
        key_row_layout.setSpacing(6)
        self.txt_mail_api_key = QLineEdit()
        self.txt_mail_api_key.setPlaceholderText("Nhập API Key Mail...")
        init_key = str((self.mail_settings.get("keys") or {}).get(saved_prov) or "")
        self.txt_mail_api_key.setText(init_key)
        self.txt_mail_api_key.editingFinished.connect(self._persist_mail_settings)

        self.btn_check_mail = QPushButton("🔍 Check Key")
        self.btn_check_mail.setObjectName("btnCheckProxy")
        self.btn_check_mail.clicked.connect(self._on_check_mail_clicked)
        key_row_layout.addWidget(self.txt_mail_api_key, stretch=1)
        key_row_layout.addWidget(self.btn_check_mail)

        step1_grid.addWidget(lbl_mail_key, 1, 0)
        step1_grid.addLayout(key_row_layout, 1, 1, 1, 3)

        self.chk_drain_ready_pool = QCheckBox(
            "♻️ Vét hết lượt QC còn dư trong Kho trước khi tạo Gmail mới"
        )
        self.chk_drain_ready_pool.setChecked(False)
        self.chk_drain_ready_pool.setStyleSheet("color: #facc15; font-weight: bold;")
        step1_grid.addWidget(self.chk_drain_ready_pool, 2, 0, 1, 4)

        config_layout.addWidget(self.step1_frame, 4, 0, 1, 4)

        # --- STEP 2 WIDGETS ---
        self.step2_frame = QFrame()
        step2_grid = QGridLayout(self.step2_frame)
        step2_grid.setContentsMargins(0, 2, 0, 2)
        step2_grid.setSpacing(7)

        lbl_msgs = QLabel("Số câu:")
        msgs_range_layout = QHBoxLayout()
        self.spin_min_msgs = QSpinBox()
        self.spin_min_msgs.setRange(1, 100)
        self.spin_min_msgs.setValue(10)
        self.spin_min_msgs.setPrefix("Từ ")
        self.spin_max_msgs = QSpinBox()
        self.spin_max_msgs.setRange(1, 100)
        self.spin_max_msgs.setValue(15)
        self.spin_max_msgs.setPrefix("đến ")
        self.spin_max_msgs.setSuffix(" câu")
        self.spin_msgs = self.spin_max_msgs
        msgs_range_layout.addWidget(self.spin_min_msgs)
        msgs_range_layout.addWidget(self.spin_max_msgs)
        step2_grid.addWidget(lbl_msgs, 0, 0)
        step2_grid.addLayout(msgs_range_layout, 0, 1)

        loop_sub_layout = QHBoxLayout()
        self.chk_auto_loop = QCheckBox("Lặp mỗi:")
        self.chk_auto_loop.setChecked(False)
        self.spin_loop_mins = QSpinBox()
        self.spin_loop_mins.setRange(1, 1440)
        self.spin_loop_mins.setValue(30)
        self.spin_loop_mins.setSuffix("p")
        loop_sub_layout.addWidget(self.chk_auto_loop)
        loop_sub_layout.addWidget(self.spin_loop_mins)
        step2_grid.addLayout(loop_sub_layout, 0, 2, 1, 2)

        self.chk_wait_reply = QCheckBox(
            "⏳ Đợi Bot trả lời xong từng câu mới nhắn tiếp"
        )
        self.chk_wait_reply.setChecked(True)
        self.chk_wait_reply.setStyleSheet("color: #38bdf8; font-weight: bold;")
        step2_grid.addWidget(self.chk_wait_reply, 1, 0, 1, 4)

        config_layout.addWidget(self.step2_frame, 5, 0, 1, 4)

        # --- STEP 3 WIDGETS ---
        self.step3_frame = QFrame()
        step3_grid = QGridLayout(self.step3_frame)
        step3_grid.setContentsMargins(0, 2, 0, 2)
        step3_grid.setSpacing(7)

        lbl_buy_opt = QLabel("Gói mua:")
        self.combo_buy_option = QComboBox()
        self.combo_buy_option.addItem("📸 Option 1: Mua Album", "album")
        self.combo_buy_option.addItem("🔓 Option 2: Mở Khóa Char", "bot_unlock")
        self.combo_buy_option.currentIndexChanged.connect(self._on_buy_option_changed)
        step3_grid.addWidget(lbl_buy_opt, 0, 0)
        step3_grid.addWidget(self.combo_buy_option, 0, 1)

        lbl_album_price = QLabel("Số Kon:")
        self.spin_album_price = QSpinBox()
        self.spin_album_price.setRange(1, 5000)
        self.spin_album_price.setSingleStep(5)
        self.spin_album_price.setValue(180)
        self.spin_album_price.setSuffix(" kon")
        self.spin_album_price.valueChanged.connect(lambda _v: self._refresh_account_table_view())
        step3_grid.addWidget(lbl_album_price, 0, 2)
        step3_grid.addWidget(self.spin_album_price, 0, 3)

        self.chk_only_warmed = QCheckBox("✅ Chỉ Mua / Mở khóa sau khi Acc đã chat nuôi xong")
        self.chk_only_warmed.setChecked(True)
        self.chk_only_warmed.setStyleSheet("color: #4ade80; font-weight: bold;")
        step3_grid.addWidget(self.chk_only_warmed, 1, 0, 1, 4)

        self.chk_auto_warmup_before_buy = QCheckBox(
            "💬 Chưa nuôi -> tự chat 10-15 câu cơ bản trước khi Mua"
        )
        self.chk_auto_warmup_before_buy.setChecked(True)
        self.chk_auto_warmup_before_buy.setStyleSheet("color: #38bdf8; font-weight: bold;")
        step3_grid.addWidget(self.chk_auto_warmup_before_buy, 2, 0, 1, 4)

        self.chk_reuse_vault_first = QCheckBox(
            "♻️ Rà Kho Acc đủ kẹo & chưa mua hết -> Mua trước rồi mới tạo Acc mới"
        )
        self.chk_reuse_vault_first.setChecked(True)
        self.chk_reuse_vault_first.setStyleSheet("color: #facc15; font-weight: bold;")
        step3_grid.addWidget(self.chk_reuse_vault_first, 3, 0, 1, 4)

        config_layout.addWidget(self.step3_frame, 6, 0, 1, 4)
        left_layout.addWidget(config_group)

        # 2B. Compact Tabbed Panel: Proxy & Custom Messages
        aux_tabs = QTabWidget()
        aux_tabs.setObjectName("auxTabs")

        proxy_tab = QWidget()
        proxy_layout = QVBoxLayout(proxy_tab)
        proxy_layout.setContentsMargins(10, 10, 10, 10)
        proxy_layout.setSpacing(6)

        proxy_header = QHBoxLayout()
        self.chk_use_proxy = QCheckBox("Bật Proxy (tự xoay)")
        self.chk_use_proxy.setChecked(False)
        self.chk_use_proxy.toggled.connect(self._on_proxy_toggled)
        proxy_header.addWidget(self.chk_use_proxy)
        proxy_header.addStretch()

        self.btn_load_tool_proxies = QPushButton("📥 Nạp Proxy")
        self.btn_load_tool_proxies.setObjectName("btnLoadProxy")
        self.btn_load_tool_proxies.clicked.connect(self._on_load_tool_proxies)
        proxy_header.addWidget(self.btn_load_tool_proxies)

        self.btn_check_proxies = QPushButton("⚡ Check Sống")
        self.btn_check_proxies.setObjectName("btnCheckProxy")
        self.btn_check_proxies.clicked.connect(self._on_check_proxies_clicked)
        proxy_header.addWidget(self.btn_check_proxies)
        proxy_layout.addLayout(proxy_header)

        self.txt_proxy_list = QPlainTextEdit()
        self.txt_proxy_list.setObjectName("proxyInput")
        self.txt_proxy_list.setFixedHeight(74)
        self.txt_proxy_list.setPlaceholderText(
            "Mỗi dòng 1 proxy: ip:port hoặc ip:port:user:pass\n"
            "(Để tắt nếu chạy Direct IP)"
        )
        self.txt_proxy_list.setEnabled(False)
        proxy_layout.addWidget(self.txt_proxy_list)

        self.lbl_proxy_count = QLabel("Proxy: Đang tắt (Chạy Direct IP)")
        self.lbl_proxy_count.setStyleSheet("color: #94a3b8; font-size: 11px;")
        proxy_layout.addWidget(self.lbl_proxy_count)
        aux_tabs.addTab(proxy_tab, "🌐 Proxy")

        self.msg_group = QWidget()
        msg_layout = QVBoxLayout(self.msg_group)
        msg_layout.setContentsMargins(10, 10, 10, 10)
        msg_layout.setSpacing(6)
        self.txt_custom_msgs = QPlainTextEdit()
        self.txt_custom_msgs.setObjectName("msgInput")
        self.txt_custom_msgs.setFixedHeight(102)
        self.txt_custom_msgs.setPlaceholderText("Mỗi dòng 1 câu thoại (tự random không trùng).")
        self.txt_custom_msgs.setPlainText("\n".join(REAL_CHAT_MESSAGES))
        msg_layout.addWidget(self.txt_custom_msgs)
        aux_tabs.addTab(self.msg_group, "💬 Tin Nhắn Nuôi")

        left_layout.addWidget(aux_tabs)

        # 2C. Action Buttons & Progress
        action_group = QGroupBox("🚀 Điều Khiển & Tiến Độ")
        action_layout = QVBoxLayout(action_group)
        action_layout.setContentsMargins(12, 10, 12, 10)
        action_layout.setSpacing(8)

        self.btn_start = QPushButton("🚀 BẮT ĐẦU TĂNG NGƯỜI NHẮN")
        self.btn_start.setObjectName("btnStart")
        self.btn_start.setFixedHeight(42)
        self.btn_start.clicked.connect(self._on_start_clicked)
        action_layout.addWidget(self.btn_start)

        sub_btn_layout = QHBoxLayout()
        sub_btn_layout.setSpacing(6)
        self.btn_stop = QPushButton("⏹ DỪNG")
        self.btn_stop.setObjectName("btnStop")
        self.btn_stop.setFixedHeight(34)
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._on_stop_clicked)

        self.btn_refresh = QPushButton("🔄 Làm Mới Kho")
        self.btn_refresh.setObjectName("btnRefresh")
        self.btn_refresh.setFixedHeight(34)
        self.btn_refresh.clicked.connect(lambda: self._load_pool_stats_async(release_leases=False))

        self.btn_clear_log = QPushButton("🧹 Xóa Log")
        self.btn_clear_log.setObjectName("btnClearLog")
        self.btn_clear_log.setFixedHeight(34)
        self.btn_clear_log.clicked.connect(lambda: self.txt_log.clear())

        sub_btn_layout.addWidget(self.btn_stop, stretch=1)
        sub_btn_layout.addWidget(self.btn_refresh, stretch=1)
        sub_btn_layout.addWidget(self.btn_clear_log, stretch=1)
        action_layout.addLayout(sub_btn_layout)

        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFixedHeight(22)
        action_layout.addWidget(self.progress_bar)

        self.lbl_run_stats = QLabel("Mục tiêu: 0 | Thành công: 0 | Đã bù lỗi: 0")
        self.lbl_run_stats.setStyleSheet("color: #4ade80; font-weight: bold; font-size: 12px;")
        action_layout.addWidget(self.lbl_run_stats)

        left_layout.addWidget(action_group)
        left_layout.addStretch()

        left_scroll.setWidget(left_panel)
        workspace_splitter.addWidget(left_scroll)

        # 3. Right Column: Account List Table (Top) + Real-time Log Console (Bottom)
        bottom_splitter = QSplitter(Qt.Vertical)
        bottom_splitter.setChildrenCollapsible(False)

        acc_group = QGroupBox("📋 Kho Gmail Riêng (onyx_pool_vault.json • Độc lập 100% offline)")
        acc_layout = QVBoxLayout(acc_group)
        acc_layout.setContentsMargins(10, 10, 10, 8)
        acc_layout.setSpacing(6)

        acc_toolbar = QHBoxLayout()
        acc_toolbar.setSpacing(6)
        self.txt_acc_search = QLineEdit()
        self.txt_acc_search.setPlaceholderText("🔎 Tìm Email hoặc UID...")
        self.txt_acc_search.setFixedWidth(190)
        self.txt_acc_search.textChanged.connect(self._refresh_account_table_view)
        acc_toolbar.addWidget(self.txt_acc_search)

        self.combo_acc_filter = QComboBox()
        self.combo_acc_filter.addItem("Tất cả tài khoản", "all")
        self.combo_acc_filter.addItem("🍬 Đủ kẹo mua Album", "enough_candies")
        self.combo_acc_filter.addItem("✅ Đã nuôi chat xong", "warmed")
        self.combo_acc_filter.addItem("⏳ Chưa nuôi chat", "unwarmed")
        self.combo_acc_filter.addItem("🎬 Còn lượt QC hôm nay", "has_ads")
        self.combo_acc_filter.addItem("🎯 Còn mở được cho Char hiện tại", "eligible_target")
        self.combo_acc_filter.currentIndexChanged.connect(self._refresh_account_table_view)
        acc_toolbar.addWidget(self.combo_acc_filter)

        self.btn_sel_all = QPushButton("☑️ Hết")
        self.btn_sel_all.setObjectName("btnLoadProxy")
        self.btn_sel_all.clicked.connect(lambda: self._set_all_visible_checked(True))
        acc_toolbar.addWidget(self.btn_sel_all)

        self.btn_sel_none = QPushButton("⬜ Bỏ")
        self.btn_sel_none.setObjectName("btnLoadProxy")
        self.btn_sel_none.clicked.connect(lambda: self._set_all_visible_checked(False))
        acc_toolbar.addWidget(self.btn_sel_none)

        self.btn_reload_accs = QPushButton("🔄 Tải lại")
        self.btn_reload_accs.setObjectName("btnCheckProxy")
        self.btn_reload_accs.clicked.connect(lambda: self._load_pool_stats_async(release_leases=False))
        acc_toolbar.addWidget(self.btn_reload_accs)

        self.btn_import_ttm = QPushButton("📥 Nhập TTM")
        self.btn_import_ttm.setObjectName("btnLoadProxy")
        self.btn_import_ttm.setToolTip("Copy các acc đang có bên Kho TTMTool sang Kho Riêng (tùy chọn)")
        self.btn_import_ttm.clicked.connect(self._on_import_ttm_clicked)
        acc_toolbar.addWidget(self.btn_import_ttm)

        self.btn_delete_accs = QPushButton("🗑️ Xóa")
        self.btn_delete_accs.setObjectName("btnLoadProxy")
        self.btn_delete_accs.clicked.connect(self._on_delete_selected_accs_clicked)
        acc_toolbar.addWidget(self.btn_delete_accs)

        acc_toolbar.addStretch()

        self.chk_only_selected_accs = QCheckBox("🎯 Chỉ acc đã tích (0)")
        self.chk_only_selected_accs.setChecked(False)
        self.chk_only_selected_accs.setStyleSheet("color: #c084fc; font-weight: bold;")
        acc_toolbar.addWidget(self.chk_only_selected_accs)

        acc_layout.addLayout(acc_toolbar)

        self.table_accounts = QTableWidget(0, 10)
        self.table_accounts.setObjectName("accTable")
        self.table_accounts.setHorizontalHeaderLabels([
            "Chọn", "Email Gmail", "UID", "Nước / Reset 00h", "Thưởng / 1 QC", "Ví (Kon)", "QC Hôm Nay", "Nuôi Chat", "Album / Char", "Trạng Thái Hiện Tại"
        ])
        self.table_accounts.verticalHeader().setVisible(False)
        self.table_accounts.verticalHeader().setDefaultSectionSize(28)
        self.table_accounts.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table_accounts.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table_accounts.setAlternatingRowColors(True)
        hdr = self.table_accounts.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(8, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(9, QHeaderView.Stretch)
        self.table_accounts.itemChanged.connect(self._on_account_item_changed)
        acc_layout.addWidget(self.table_accounts)

        bottom_splitter.addWidget(acc_group)

        bottom_tabs = QTabWidget()
        bottom_tabs.setObjectName("bottomTabs")

        log_tab = QWidget()
        log_layout = QVBoxLayout(log_tab)
        log_layout.setContentsMargins(8, 8, 8, 8)
        self.txt_log = QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setMaximumBlockCount(800)
        self.txt_log.setObjectName("logConsole")
        log_layout.addWidget(self.txt_log)
        bottom_tabs.addTab(log_tab, "📜 Nhật Ký Hoạt Động")

        job_tab = QWidget()
        job_layout = QVBoxLayout(job_tab)
        job_layout.setContentsMargins(8, 8, 8, 8)
        job_layout.setSpacing(6)

        job_tb = QHBoxLayout()
        lbl_job_hint = QLabel("Tổng hợp các job đã chạy & lượt đã mua theo từng Char ID:")
        lbl_job_hint.setStyleSheet("color: #94a3b8; font-size: 11.5px;")
        job_tb.addWidget(lbl_job_hint)
        job_tb.addStretch()

        btn_job_refresh = QPushButton("🔄 Làm mới")
        btn_job_refresh.setObjectName("btnCheckProxy")
        btn_job_refresh.clicked.connect(self._refresh_job_history_table)
        job_tb.addWidget(btn_job_refresh)

        btn_job_clear = QPushButton("🗑️ Xóa lịch sử")
        btn_job_clear.setObjectName("btnLoadProxy")
        btn_job_clear.clicked.connect(self._on_clear_job_history_clicked)
        job_tb.addWidget(btn_job_clear)
        job_layout.addLayout(job_tb)

        self.table_job_history = QTableWidget(0, 8)
        self.table_job_history.setObjectName("accTable")
        self.table_job_history.setHorizontalHeaderLabels([
            "Char ID", "Tên Char", "Chế Độ", "Loại", "Đơn Giá", "Đã Mua", "Thực Nhận (Kon)", "Thời Gian"
        ])
        self.table_job_history.verticalHeader().setVisible(False)
        self.table_job_history.verticalHeader().setDefaultSectionSize(26)
        self.table_job_history.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table_job_history.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table_job_history.setAlternatingRowColors(True)
        jhdr = self.table_job_history.horizontalHeader()
        jhdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        jhdr.setSectionResizeMode(1, QHeaderView.Stretch)
        jhdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        jhdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        jhdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        jhdr.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        jhdr.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        jhdr.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        job_layout.addWidget(self.table_job_history)
        bottom_tabs.addTab(job_tab, "📊 Job Đã Làm Theo Char ID")

        bottom_splitter.addWidget(bottom_tabs)
        bottom_splitter.setStretchFactor(0, 3)
        bottom_splitter.setStretchFactor(1, 2)

        workspace_splitter.addWidget(bottom_splitter)
        workspace_splitter.setStretchFactor(0, 0)
        workspace_splitter.setStretchFactor(1, 1)
        workspace_splitter.setSizes([500, 900])

        main_layout.addWidget(workspace_splitter, stretch=1)

    def _apply_dark_theme(self):
        style = """
        QMainWindow, QWidget {
            background-color: #0b0f17;
            color: #e2e8f0;
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            font-size: 12.5px;
        }
        #leftScroll {
            background-color: transparent;
        }
        #headerFrame {
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #141a29, stop:1 #1b1630);
            border-radius: 10px;
            border: 1px solid #263147;
        }
        #appTitle {
            font-size: 18px;
            font-weight: bold;
            color: #c4b5fd;
            letter-spacing: 0.4px;
        }
        #appSubtitle {
            font-size: 11.5px;
            color: #94a3b8;
        }
        #poolStatBadge {
            background-color: #1f1638;
            color: #d8b4fe;
            font-weight: bold;
            padding: 7px 14px;
            border-radius: 8px;
            border: 1px solid #7c3aed;
        }
        QGroupBox {
            background-color: #111827;
            font-weight: bold;
            color: #cbd5e1;
            border: 1px solid #1f2937;
            border-radius: 10px;
            margin-top: 10px;
            padding-top: 10px;
        }
        QGroupBox::title {
            subcontrol-origin: margin;
            subcontrol-position: top left;
            left: 12px;
            padding: 0 6px;
            color: #a5b4fc;
        }
        QTabWidget::pane {
            background-color: #111827;
            border: 1px solid #1f2937;
            border-radius: 8px;
            top: -1px;
        }
        QTabBar::tab {
            background-color: #0f172a;
            color: #94a3b8;
            border: 1px solid #1f2937;
            padding: 6px 14px;
            border-top-left-radius: 6px;
            border-top-right-radius: 6px;
            margin-right: 4px;
            font-weight: bold;
        }
        QTabBar::tab:selected {
            background-color: #1e1b4b;
            color: #e0e7ff;
            border-bottom: 2px solid #8b5cf6;
        }
        QLineEdit, QSpinBox, QComboBox, QPlainTextEdit {
            background-color: #0b1120;
            border: 1px solid #293548;
            border-radius: 6px;
            padding: 5px 9px;
            color: #f1f5f9;
        }
        QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {
            border: 1px solid #8b5cf6;
        }
        QSplitter::handle {
            background-color: #1e293b;
            border-radius: 2px;
        }
        QSplitter::handle:hover {
            background-color: #6366f1;
        }
        #btnStart {
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7c3aed, stop:1 #4f46e5);
            color: white;
            font-weight: bold;
            font-size: 13.5px;
            border: none;
            border-radius: 7px;
        }
        #btnStart:hover {
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6d28d9, stop:1 #4338ca);
        }
        #btnStart:disabled {
            background-color: #334155;
            color: #94a3b8;
        }
        #btnStop {
            background-color: #dc2626;
            color: white;
            font-weight: bold;
            font-size: 12px;
            border: none;
            border-radius: 6px;
        }
        #btnStop:hover {
            background-color: #b91c1c;
        }
        #btnStop:disabled {
            background-color: #334155;
            color: #94a3b8;
        }
        #btnRefresh {
            background-color: #0f172a;
            color: #38bdf8;
            font-weight: bold;
            font-size: 12px;
            border: 1px solid #0284c7;
            border-radius: 6px;
        }
        #btnRefresh:hover {
            background-color: #1e293b;
        }
        #btnClearLog {
            background-color: #0f172a;
            color: #94a3b8;
            font-weight: bold;
            font-size: 12px;
            border: 1px solid #334155;
            border-radius: 6px;
        }
        #btnClearLog:hover {
            background-color: #1e293b;
            color: #e2e8f0;
        }
        #btnLoadProxy, #btnCheckProxy {
            background-color: #1e1b4b;
            color: #c4b5fd;
            border: 1px solid #4f46e5;
            font-weight: bold;
            font-size: 11px;
            padding: 5px 10px;
            border-radius: 5px;
        }
        #btnLoadProxy:hover, #btnCheckProxy:hover {
            background-color: #312e81;
        }
        QProgressBar {
            background-color: #0b1120;
            border: 1px solid #263147;
            border-radius: 6px;
            text-align: center;
            color: white;
            font-weight: bold;
        }
        QProgressBar::chunk {
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8b5cf6, stop:1 #06b6d4);
            border-radius: 5px;
        }
        #logConsole {
            background-color: #070a10;
            border: 1px solid #1f2937;
            border-radius: 7px;
            font-family: 'Consolas', 'Courier New', monospace;
            font-size: 12px;
            color: #d1d5db;
        }
        #accTable {
            background-color: #0b1120;
            alternate-background-color: #111827;
            border: 1px solid #1f2937;
            border-radius: 7px;
            gridline-color: #1e293b;
            color: #e2e8f0;
            font-size: 12px;
        }
        #accTable::item:selected {
            background-color: #1e1b4b;
            color: #f8fafc;
        }
        QHeaderView::section {
            background-color: #161e31;
            color: #c4b5fd;
            font-weight: bold;
            padding: 5px 8px;
            border: none;
            border-bottom: 1px solid #33334d;
        }
        """
        self.setStyleSheet(style)

    def _on_proxy_toggled(self, checked: bool):
        self.txt_proxy_list.setEnabled(checked)
        if checked:
            lines = [l.strip() for l in self.txt_proxy_list.toPlainText().splitlines() if l.strip()]
            self.lbl_proxy_count.setText(f"Proxy: Đang bật ({len(lines)} proxy đã nạp)")
            self.lbl_proxy_count.setStyleSheet("color: #4ade80; font-size: 11px;")
        else:
            self.lbl_proxy_count.setText("Proxy: Đang tắt (Chạy Direct IP - Ổn định và nhanh nhất)")
            self.lbl_proxy_count.setStyleSheet("color: #94a3b8; font-size: 11px;")

    def _on_load_tool_proxies(self):
        proxies = get_proxies_from_registry()
        if proxies:
            self.txt_proxy_list.setPlainText("\n".join(proxies))
            self.chk_use_proxy.setChecked(True)
            self.lbl_proxy_count.setText(f"Proxy: Đã nạp {len(proxies)} proxy từ Tool!")
            self.lbl_proxy_count.setStyleSheet("color: #4ade80; font-size: 11px;")
            self._append_log(f"✅ Đã nạp thành công {len(proxies)} proxy từ cấu hình Tool!", "SUCCESS")
        else:
            self._append_log("⚠️ Không tìm thấy proxy nào trong cấu hình Tool.", "WARNING")

    def _on_check_proxies_clicked(self):
        raw_p = [l.strip() for l in self.txt_proxy_list.toPlainText().splitlines() if l.strip()]
        if not raw_p:
            QMessageBox.information(self, "Chưa có Proxy", "Vui lòng dán danh sách proxy hoặc bấm 'Nạp Proxy Từ Tool' trước khi kiểm tra.")
            return

        self.btn_check_proxies.setEnabled(False)
        self._append_log("🔍 Đang tiến hành kiểm tra kết nối danh sách Proxy...", "INFO")
        self.proxy_checker = ProxyCheckerWorker(raw_p)
        self.proxy_checker.sig_log.connect(self._append_log)
        self.proxy_checker.sig_finished.connect(self._on_proxy_check_finished)
        self.proxy_checker.start()

    def _on_proxy_check_finished(self, live_proxies: list):
        self.btn_check_proxies.setEnabled(True)
        if live_proxies:
            self.txt_proxy_list.setPlainText("\n".join(live_proxies))
            self.chk_use_proxy.setChecked(True)
            self.lbl_proxy_count.setText(f"Proxy: Đã lọc {len(live_proxies)} proxy SỐNG!")
            self.lbl_proxy_count.setStyleSheet("color: #4ade80; font-size: 11px;")
            self._append_log(f"🎉 Đã tự động cập nhật danh sách với {len(live_proxies)} proxy SỐNG!", "SUCCESS")
        else:
            self.lbl_proxy_count.setText("Proxy: Toàn bộ proxy bị đứt kết nối! Khuyên dùng Direct IP.")
            self.lbl_proxy_count.setStyleSheet("color: #f87171; font-size: 11px;")
            self._append_log("⚠️ Toàn bộ proxy trong danh sách đã chết. Vui lòng tắt Proxy để dùng Direct IP.", "WARNING")

    def _append_log(self, message: str, level: str = "INFO"):
        now_str = datetime.now().strftime("%H:%M:%S")
        color = "#e2e8f0"
        if level == "SUCCESS":
            color = "#4ade80"
        elif level == "WARNING":
            color = "#facc15"
        elif level == "ERROR":
            color = "#f87171"

        html_line = f"<span style='color: #64748b;'>[{now_str}]</span> <span style='color: {color};'>{message}</span>"
        self.txt_log.appendHtml(html_line)
        sb = self.txt_log.verticalScrollBar()
        if sb is not None:
            sb.setValue(sb.maximum())

    def _on_mail_provider_changed(self, _idx: int):
        prov_code = str(self.combo_mail_provider.currentData() or "otpgmail_net")
        saved_keys = self.mail_settings.get("keys") or {}
        self.txt_mail_api_key.setText(str(saved_keys.get(prov_code) or ""))
        self.mail_settings["selected_provider"] = prov_code
        save_mail_settings(prov_code, saved_keys)

    def _persist_mail_settings(self):
        prov_code = str(self.combo_mail_provider.currentData() or "otpgmail_net")
        api_key = self.txt_mail_api_key.text().strip()
        if "keys" not in self.mail_settings or not isinstance(self.mail_settings["keys"], dict):
            self.mail_settings["keys"] = {}
        if api_key:
            self.mail_settings["keys"][prov_code] = api_key
        self.mail_settings["selected_provider"] = prov_code
        save_mail_settings(prov_code, self.mail_settings["keys"])

    def _on_check_mail_clicked(self):
        prov_code = str(self.combo_mail_provider.currentData() or "otpgmail_net")
        api_key = self.txt_mail_api_key.text().strip()
        if not api_key:
            QMessageBox.warning(self, "Thiếu API Key Mail", "Vui lòng nhập API Key Mail trước khi kiểm tra!")
            return
        self._persist_mail_settings()
        self.btn_check_mail.setEnabled(False)
        self._append_log(f"🔍 Đang kiểm tra API Key trên {prov_code}...", "INFO")
        self.mail_checker = MailBalanceWorker(prov_code, api_key)
        self.mail_checker.sig_result.connect(self._on_mail_check_result)
        self.mail_checker.start()

    def _on_mail_check_result(self, ok: bool, msg: str):
        self.btn_check_mail.setEnabled(True)
        self._append_log(msg, "SUCCESS" if ok else "ERROR")

    def _on_mode_changed(self, _idx: int):
        mode_text = self.combo_mode.currentText()
        is_aio = "AUTO TRỌN GÓI" in mode_text
        is_step1 = "BƯỚC 1" in mode_text
        is_step3 = "BƯỚC 3" in mode_text
        is_chat = not is_step1 and not is_step3 and not is_aio

        self.step1_frame.setVisible(is_step1 or is_aio)
        self.step2_frame.setVisible(is_chat)
        self.msg_group.setVisible(is_chat)
        self.step3_frame.setVisible(is_step3 or is_aio)

        self.chk_drain_ready_pool.setVisible(is_step1)
        self.chk_only_warmed.setVisible(is_step3)
        self.chk_auto_warmup_before_buy.setVisible(is_step3)
        self.chk_reuse_vault_first.setVisible(is_aio)

        self.lbl_concurrency.setVisible(not is_step1 and not is_aio)
        self.spin_concurrency.setVisible(not is_step1 and not is_aio)

        if is_aio:
            self.lbl_bot.setText("Link / ID Char mục tiêu (*):")
            self.lbl_acc_count.setText("🎯 Tổng Kon Mục Tiêu:")
            self.spin_acc_count.setRange(10, 50000)
            if self.spin_acc_count.value() < 45:
                self.spin_acc_count.setValue(360)
            self.spin_acc_count.setSuffix(" kon")
            self._update_step3_button_text()
        elif is_step1:
            self.lbl_bot.setText("Char mồi mở cổng QC:")
            self.lbl_acc_count.setText("Số Acc Gmail tạo mới:")
            self.spin_acc_count.setSuffix("")
            self.spin_acc_count.setRange(1, 1000)
            if self.spin_acc_count.value() > 50:
                self.spin_acc_count.setValue(5)
            self.btn_start.setText("🎬 BẮT ĐẦU BƯỚC 1: TẠO GMAIL + CÀY FULL QC LƯU KHO (CHƯA MUA)")
        elif is_step3:
            self.lbl_bot.setText("Link / ID Char cần mua (*):")
            self.lbl_acc_count.setText("Số lượng lượt cần mua:")
            self.spin_acc_count.setSuffix("")
            self.spin_acc_count.setRange(1, 1000)
            if self.spin_acc_count.value() > 50:
                self.spin_acc_count.setValue(1)
            self._update_step3_button_text()
        elif "BƠM KHÁCH" in mode_text:
            self.lbl_bot.setText("Link / ID Bot cần bơm:")
            self.lbl_acc_count.setText("Số lượng Guest mới:")
            self.spin_acc_count.setSuffix("")
            self.spin_acc_count.setRange(1, 1000)
            self.btn_start.setText("🔥 BẮT ĐẦU BƠM KHÁCH MỚI")
        else:
            self.lbl_bot.setText("Link / ID Bot nuôi chat:")
            self.lbl_acc_count.setText("Số lượng Acc lấy từ Kho:")
            self.spin_acc_count.setSuffix("")
            self.spin_acc_count.setRange(1, 1000)
            self.btn_start.setText("💬 BẮT ĐẦU BƯỚC 2: LẤY ACC KHO GMAIL & NUÔI CHAT 10-15 CÂU")

    def _update_step3_button_text(self):
        if not hasattr(self, "combo_buy_option"):
            return
        mode_text = self.combo_mode.currentText()
        opt = str(self.combo_buy_option.currentData() or "album")
        price_val = self.spin_album_price.value()
        if "AUTO TRỌN GÓI" in mode_text:
            goal_kon = self.spin_acc_count.value()
            act_lbl = "Mở Khóa Char" if opt == "bot_unlock" else "Mua Album"
            self.btn_start.setText(f"⚡ AUTO TRỌN GÓI: TẠO ACC -> CÀY -> CHAT -> {act_lbl} ({price_val} kon) TỚI ĐỦ {goal_kon} KON")
        elif "BƯỚC 3" in mode_text:
            if opt == "bot_unlock":
                self.btn_start.setText(f"🔓 BẮT ĐẦU BƯỚC 3 (OPTION 2): MỞ KHÓA CHAR ({price_val} KON)")
            else:
                self.btn_start.setText(f"📸 BẮT ĐẦU BƯỚC 3 (OPTION 1): MUA ALBUM ({price_val} KON)")

    def _on_bot_link_changed(self, _txt: str):
        raw = self.txt_bot_id.text().strip()
        if re.search(r"/bot/[Cc]\d{6,12}|\b[Cc]\d{6,12}\b", raw):
            self.link_probe_timer.start(550)

    def _trigger_link_probe(self, force: bool = False):
        bot_ids = extract_bot_ids(self.txt_bot_id.text().strip())
        if not bot_ids:
            return
        target_id = bot_ids[0].upper()
        if not force and target_id == self._last_probed_bot_id and self.last_bot_pricing:
            return
        if self.link_probe_worker is not None and self.link_probe_worker.isRunning():
            return
        self._last_probed_bot_id = target_id
        self.btn_probe_link.setEnabled(False)
        self.lbl_link_probe.setText(f"⏳ Đang bóc tách Link & kiểm tra số kon của char {target_id}...")
        self.lbl_link_probe.setStyleSheet("color: #facc15; font-size: 11px;")
        self.link_probe_worker = LinkBotProbeWorker(target_id)
        self.link_probe_worker.sig_probed.connect(self._on_link_probed)
        self.link_probe_worker.start()

    def _on_link_probed(self, info: dict):
        self.btn_probe_link.setEnabled(True)
        if not isinstance(info, dict) or not info.get("ok"):
            err = info.get("error", "Không đọc được thông tin char") if isinstance(info, dict) else "Lỗi không xác định"
            self.lbl_link_probe.setText(f"⚠️ Bóc tách {info.get('bot_id', '')}: {err}")
            self.lbl_link_probe.setStyleSheet("color: #f87171; font-size: 11px;")
            return

        self.last_bot_pricing = info
        bot_id = info.get("bot_id", "")
        bot_name = info.get("bot_name", bot_id)
        album_cnt = int(info.get("album_count") or 0)
        album_prices = info.get("album_prices") or []
        chat_paid = bool(info.get("chat_paid"))
        chat_price = int(info.get("chat_unlock_price") or 0)
        rec_opt = info.get("recommended_option", "album")
        rec_price = int(info.get("recommended_price") or 180)

        alb_desc = f"📸 {album_cnt} Album ({'/'.join(str(p) for p in album_prices)} kon)" if album_cnt > 0 else "📸 0 Album trả phí"
        chat_desc = f"🔓 Khóa Chat: {chat_price} kon" if (chat_paid and chat_price > 0) else "🔓 Chat: Miễn phí"
        self.lbl_link_probe.setText(
            f"✅ Đã bóc [{bot_id} - {bot_name}] | {alb_desc} | {chat_desc}  ➜  Giá gợi ý link: {rec_price} kon (không ép ô Số Kon)"
        )
        self.lbl_link_probe.setStyleSheet("color: #4ade80; font-size: 11px; font-weight: bold;")

        # Tự chọn đúng Option tương ứng; giữ nguyên Số Kon cần do người dùng nhập (không cố định theo link)
        idx_opt = self.combo_buy_option.findData(rec_opt)
        if idx_opt >= 0:
            self.combo_buy_option.blockSignals(True)
            self.combo_buy_option.setCurrentIndex(idx_opt)
            self.combo_buy_option.blockSignals(False)
        self._update_step3_button_text()
        self._refresh_account_table_view()

    def _on_buy_option_changed(self, _idx: int):
        self._update_step3_button_text()
        self._refresh_account_table_view()

    def _load_pool_stats_async(self, release_leases: bool = False):
        self.lbl_pool_stat.setText("⏳ Đang tải Kho Gmail...")
        self.stats_worker = PoolStatsWorker(release_leases=bool(release_leases))
        self.stats_worker.sig_accounts.connect(self._on_pool_accounts_loaded)
        self.stats_worker.sig_stats.connect(self._on_pool_stats_received)
        self.stats_worker.start()

    def _on_pool_stats_received(self, badge: str, log: str):
        self.lbl_pool_stat.setText(badge)
        self._append_log(log, "INFO" if not badge.startswith("⚠️") else "WARNING")

    def _on_pool_accounts_loaded(self, rows: list):
        self.account_rows = list(rows or [])
        self._refresh_account_table_view()

    def _on_live_account_update(self, patch: dict):
        if not isinstance(patch, dict):
            return
        em = str(patch.get("email") or "").strip()
        if not em:
            return
        low = em.lower()
        found = False
        for row in self.account_rows:
            if str(row.get("email") or "").strip().lower() == low:
                for k, v in patch.items():
                    if v is not None and k != "session_state":
                        row[k] = v
                if "purchased_album_ids" in patch and isinstance(patch["purchased_album_ids"], list):
                    row["purchased_count"] = len(patch["purchased_album_ids"])
                if "live_status" in patch and patch["live_status"]:
                    row["status"] = patch["live_status"]
                max_a = int(row.get("max_daily_ads") or 15)
                watched_a = int(row.get("daily_ads_watched") or 0)
                row["remaining_ads_today"] = max(0, max_a - watched_a)
                found = True
                break

        if not found:
            pids = list(patch.get("purchased_album_ids") or [])
            max_a = int(patch.get("max_daily_ads") or 15)
            watched_a = int(patch.get("daily_ads_watched") or 0)
            new_row = {
                "email": em,
                "uid": str(patch.get("uid") or patch.get("chat_user_id") or "..."),
                "country": str(patch.get("country") or "VN"),
                "timezone": str(patch.get("timezone") or "Asia/Ho_Chi_Minh"),
                "reset_countdown": str(patch.get("reset_countdown") or ""),
                "reward_per_ad": int(patch.get("reward_per_ad") or 3),
                "wallet_candies": int(patch.get("wallet_candies") or 0),
                "daily_ads_watched": watched_a,
                "max_daily_ads": max_a,
                "remaining_ads_today": max(0, max_a - watched_a),
                "warmed_up": bool(patch.get("warmed_up", False)),
                "warmed_msgs_count": int(patch.get("warmed_msgs_count") or 0),
                "purchased_album_ids": pids,
                "purchased_count": int(patch.get("purchased_count") if patch.get("purchased_count") is not None else len(pids)),
                "status": str(patch.get("live_status") or patch.get("status") or "Mới tạo"),
            }
            self.account_rows.insert(0, new_row)

        if hasattr(self, "_table_refresh_timer"):
            if not self._table_refresh_timer.isActive():
                self._table_refresh_timer.start(90)
        else:
            self._refresh_account_table_view()

    def _refresh_account_table_view(self):
        search_kw = self.txt_acc_search.text().strip().lower() if hasattr(self, "txt_acc_search") else ""
        flt = str(self.combo_acc_filter.currentData() or "all") if hasattr(self, "combo_acc_filter") else "all"
        min_album_price = self.spin_album_price.value() if hasattr(self, "spin_album_price") else 180
        buy_opt = str(self.combo_buy_option.currentData() or "album") if hasattr(self, "combo_buy_option") else "album"

        cur_bot_id = ""
        if hasattr(self, "txt_bot_id"):
            b_ids = extract_bot_ids(self.txt_bot_id.text().strip())
            if b_ids:
                cur_bot_id = b_ids[0].upper()

        known_bot_pids: list[str] | None = None
        if cur_bot_id and getattr(self, "last_bot_pricing", None) and self.last_bot_pricing.get("ok"):
            if str(self.last_bot_pricing.get("bot_id") or "").upper() == cur_bot_id:
                alb_nodes = list(self.last_bot_pricing.get("albums") or [])
                matched_p = [str(a["albumPid"]).strip() for a in alb_nodes if int(a.get("price") or 0) == int(min_album_price) and str(a.get("albumPid") or "").strip()]
                if not matched_p and alb_nodes:
                    matched_p = [str(a["albumPid"]).strip() for a in alb_nodes if str(a.get("albumPid") or "").strip()]
                known_bot_pids = matched_p

        filtered = []
        for r in self.account_rows:
            em = str(r.get("email") or "")
            uid = str(r.get("uid") or "")
            if search_kw and search_kw not in em.lower() and search_kw not in uid.lower():
                continue
            candies = int(r.get("wallet_candies") or 0)
            warmed = bool(r.get("warmed_up", False))
            rem_ads = int(r.get("remaining_ads_today") if r.get("remaining_ads_today") is not None else 15)
            p_sum_chk = summarize_account_purchases_for_bot(r.get("purchased_album_ids"), cur_bot_id, known_bot_pids)
            if flt == "enough_candies" and candies < min_album_price:
                continue
            if flt == "warmed" and not warmed:
                continue
            if flt == "unwarmed" and warmed:
                continue
            if flt == "has_ads" and rem_ads <= 0:
                continue
            if flt == "eligible_target" and cur_bot_id:
                if buy_opt == "bot_unlock" and p_sum_chk["bot_unlocked"]:
                    continue
                if buy_opt == "album" and p_sum_chk["bot_albums_remaining"] is not None and p_sum_chk["bot_albums_remaining"] <= 0:
                    continue
            filtered.append((r, p_sum_chk))

        self._updating_table = True
        self.table_accounts.setUpdatesEnabled(False)
        try:
            self.table_accounts.setRowCount(len(filtered))
            for r_idx, (r, p_sum) in enumerate(filtered):
                em = str(r.get("email") or "")
                low = em.lower()
                uid = str(r.get("uid") or "")
                cc, tz_name = resolve_country_timezone(r.get("country"), r.get("timezone"))
                reset_cd = str(r.get("reset_countdown") or "")
                if not reset_cd:
                    _, reset_cd = get_local_date_and_countdown(tz_name, cc)
                reward_per_ad = int(r.get("reward_per_ad") or 3)
                candies = int(r.get("wallet_candies") or 0)
                watched = int(r.get("daily_ads_watched") or 0)
                max_ads = int(r.get("max_daily_ads") or 15)
                warmed = bool(r.get("warmed_up", False))
                w_msgs = int(r.get("warmed_msgs_count") or 0)
                bought_cnt = int(p_sum.get("total_count") or r.get("purchased_count") or 0)
                st_raw = str(r.get("status") or "ready")

                st_map = {
                    "ready": "🟢 Sẵn sàng",
                    "leased": "🟡 Đang bận (Leased)",
                    "cooldown": "🔵 Chờ reset 00h",
                    "banned": "🔴 Banned",
                }
                st_key = st_raw.split(".")[-1].strip().lower()
                st_disp = st_map.get(st_key, st_raw)

                chk_item = QTableWidgetItem("")
                chk_item.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                chk_item.setCheckState(Qt.Checked if low in self._checked_emails else Qt.Unchecked)
                chk_item.setData(Qt.UserRole, em)
                self.table_accounts.setItem(r_idx, 0, chk_item)

                em_item = QTableWidgetItem(em)
                self.table_accounts.setItem(r_idx, 1, em_item)

                uid_item = QTableWidgetItem(uid)
                uid_item.setTextAlignment(Qt.AlignCenter)
                self.table_accounts.setItem(r_idx, 2, uid_item)

                geo_item = QTableWidgetItem(f"{cc} (00h: {reset_cd})")
                geo_item.setTextAlignment(Qt.AlignCenter)
                geo_item.setToolTip(f"Quốc gia: {cc} | Múi giờ: {tz_name} | Tự reset 00:00 tại {cc} sau {reset_cd}")
                self.table_accounts.setItem(r_idx, 3, geo_item)

                rew_item = QTableWidgetItem(f"+{reward_per_ad} kon/QC")
                rew_item.setTextAlignment(Qt.AlignCenter)
                rew_item.setForeground(QColor("#38bdf8") if reward_per_ad >= 10 else QColor("#cbd5e1"))
                self.table_accounts.setItem(r_idx, 4, rew_item)

                coin_item = QTableWidgetItem(f"{candies} 🍬")
                coin_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if candies >= min_album_price:
                    coin_item.setForeground(QColor("#4ade80"))
                elif candies > 0:
                    coin_item.setForeground(QColor("#facc15"))
                self.table_accounts.setItem(r_idx, 5, coin_item)

                ads_item = QTableWidgetItem(f"{watched}/{max_ads}")
                ads_item.setTextAlignment(Qt.AlignCenter)
                self.table_accounts.setItem(r_idx, 6, ads_item)

                warm_txt = f"✅ Đã nuôi ({w_msgs} câu)" if (warmed and w_msgs > 0) else ("✅ Đã nuôi" if warmed else "⏳ Chưa nuôi")
                warm_item = QTableWidgetItem(warm_txt)
                warm_item.setTextAlignment(Qt.AlignCenter)
                warm_item.setForeground(QColor("#38bdf8") if warmed else QColor("#94a3b8"))
                self.table_accounts.setItem(r_idx, 7, warm_item)

                if cur_bot_id and buy_opt == "bot_unlock":
                    if p_sum["bot_unlocked"]:
                        bought_txt = f"🔒 Đã mở {cur_bot_id} (1/1)"
                        bought_col = "#fb923c"
                    elif bought_cnt > 0:
                        bought_txt = f"🟢 Chưa mở ({bought_cnt} khác)"
                        bought_col = "#4ade80"
                    else:
                        bought_txt = "0 lượt"
                        bought_col = "#94a3b8"
                elif cur_bot_id and buy_opt == "album" and p_sum["bot_albums_total"] is not None:
                    b_tot = int(p_sum["bot_albums_total"])
                    b_done = int(p_sum["bot_albums_bought"])
                    b_rem = int(p_sum["bot_albums_remaining"] or 0)
                    if b_tot > 0 and b_rem == 0:
                        bought_txt = f"🔒 Hết ({b_done}/{b_tot} Alb)"
                        bought_col = "#fb923c"
                    elif b_done > 0:
                        bought_txt = f"📸 {b_done}/{b_tot} Alb (còn {b_rem})"
                        bought_col = "#c084fc"
                    elif bought_cnt > 0:
                        bought_txt = f"0/{b_tot} Alb ({bought_cnt} khác)"
                        bought_col = "#38bdf8"
                    else:
                        bought_txt = f"0/{b_tot} Alb"
                        bought_col = "#94a3b8"
                else:
                    bought_txt = f"{bought_cnt} lượt"
                    bought_col = "#c084fc" if bought_cnt > 0 else "#94a3b8"

                bought_item = QTableWidgetItem(bought_txt)
                bought_item.setTextAlignment(Qt.AlignCenter)
                bought_item.setForeground(QColor(bought_col))
                bought_item.setToolTip("\n".join(p_sum.get("tooltip_lines") or []))
                self.table_accounts.setItem(r_idx, 8, bought_item)

                st_item = QTableWidgetItem(st_disp)
                self.table_accounts.setItem(r_idx, 9, st_item)
        finally:
            self.table_accounts.setUpdatesEnabled(True)
            self._updating_table = False
        self._update_selected_count_label()

    def _on_account_item_changed(self, item: QTableWidgetItem):
        if self._updating_table or item.column() != 0:
            return
        em = str(item.data(Qt.UserRole) or "").strip().lower()
        if not em:
            return
        if item.checkState() == Qt.Checked:
            self._checked_emails.add(em)
        else:
            self._checked_emails.discard(em)
        self._update_selected_count_label()

    def _set_all_visible_checked(self, checked: bool):
        self._updating_table = True
        try:
            for r_idx in range(self.table_accounts.rowCount()):
                it = self.table_accounts.item(r_idx, 0)
                if it is not None:
                    em = str(it.data(Qt.UserRole) or "").strip().lower()
                    it.setCheckState(Qt.Checked if checked else Qt.Unchecked)
                    if em:
                        if checked:
                            self._checked_emails.add(em)
                        else:
                            self._checked_emails.discard(em)
        finally:
            self._updating_table = False
        if checked and self._checked_emails:
            self.chk_only_selected_accs.setChecked(True)
        elif not self._checked_emails:
            self.chk_only_selected_accs.setChecked(False)
        self._update_selected_count_label()

    def _update_selected_count_label(self):
        cnt = len(self._checked_emails)
        if hasattr(self, "chk_only_selected_accs"):
            self.chk_only_selected_accs.setText(f"🎯 Chỉ chạy trên các Acc đang tích chọn ({cnt} acc)")

    def _on_import_ttm_clicked(self):
        self.btn_import_ttm.setEnabled(False)
        self._append_log("📥 Đang copy tài khoản từ Kho TTMTool sang Kho Riêng của OnyxBotChat...", "INFO")
        self.import_worker = ImportTTMToolPoolWorker()
        self.import_worker.sig_done.connect(self._on_import_ttm_done)
        self.import_worker.start()

    def _on_import_ttm_done(self, ok: bool, msg: str):
        self.btn_import_ttm.setEnabled(True)
        self._append_log(msg, "SUCCESS" if ok else "ERROR")
        self._load_pool_stats_async(release_leases=False)

    def _on_delete_selected_accs_clicked(self):
        targets = sorted(self._checked_emails)
        if not targets:
            QMessageBox.information(self, "Chưa chọn Acc", "Hãy tích chọn ít nhất 1 tài khoản trong bảng để xóa khỏi Kho Riêng.")
            return
        reply = QMessageBox.question(
            self,
            "Xác nhận xóa khỏi Kho Riêng",
            f"Bạn có chắc muốn xóa {len(targets)} tài khoản đã chọn khỏi Kho Riêng (onyx_pool_vault.json)?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        removed = delete_vault_records(targets)
        self._checked_emails.clear()
        self._append_log(f"🗑️ Đã xóa {removed} tài khoản khỏi Kho Riêng.", "WARNING")
        self._load_pool_stats_async(release_leases=False)

    def _get_selected_emails_for_run(self) -> list[str]:
        if hasattr(self, "chk_only_selected_accs") and self.chk_only_selected_accs.isChecked():
            return sorted(self._checked_emails)
        return []

    def _on_start_clicked(self):
        mode = self.combo_mode.currentText()
        is_aio = "AUTO TRỌN GÓI" in mode
        is_step1 = "BƯỚC 1" in mode
        is_step3 = "BƯỚC 3" in mode

        raw_bot = self.txt_bot_id.text().strip()
        bot_ids = extract_bot_ids(raw_bot)
        if not bot_ids:
            QMessageBox.warning(self, "Thiếu thông tin", "Vui lòng nhập ít nhất 1 Link hoặc ID của Bot/Char!")
            return

        selected_emails = self._get_selected_emails_for_run()
        if self.chk_only_selected_accs.isChecked() and not selected_emails and not is_step1 and not is_aio:
            QMessageBox.warning(
                self,
                "Chưa tích chọn Acc",
                "Bạn đang bật 'Chỉ chạy trên các Acc đang tích chọn' nhưng chưa tích Acc nào trong Bảng Danh Sách!",
            )
            return

        extra_options = {"selected_emails": selected_emails}
        if is_aio or is_step1:
            prov_code = str(self.combo_mail_provider.currentData() or "bamboommo_com")
            mail_key = self.txt_mail_api_key.text().strip()
            drain_only = self.chk_drain_ready_pool.isChecked() if is_step1 else False
            if not mail_key and prov_code != "tempmail_sdk" and not drain_only:
                QMessageBox.warning(
                    self,
                    "Thiếu API Key Mail",
                    "Vui lòng nhập API Key Mail để tự động tạo tài khoản Gmail mới!",
                )
                return
            self._persist_mail_settings()
            extra_options.update(
                {
                    "mail_provider": prov_code,
                    "mail_api_key": mail_key,
                    "ld_limit": self.spin_ld_limit.value(),
                    "drain_existing_ready_pool": drain_only,
                }
            )
        if is_aio or is_step3:
            extra_options.update(
                {
                    "album_price": self.spin_album_price.value(),
                    "purchase_option": str(self.combo_buy_option.currentData() or "album"),
                    "only_warmed_up": self.chk_only_warmed.isChecked(),
                    "auto_warmup_if_needed": self.chk_auto_warmup_before_buy.isChecked(),
                    "reuse_vault_first": self.chk_reuse_vault_first.isChecked() if is_aio else False,
                    "target_total_kon": self.spin_acc_count.value() if is_aio else 0,
                }
            )

        acc_count = len(selected_emails) if (selected_emails and not is_step1 and not is_step3 and not is_aio) else self.spin_acc_count.value()
        min_msgs = self.spin_min_msgs.value()
        max_msgs = self.spin_max_msgs.value()
        if min_msgs > max_msgs:
            min_msgs, max_msgs = max_msgs, min_msgs
        msgs_range = (min_msgs, max_msgs)
        concurrency = self.spin_ld_limit.value() if (is_step1 or is_aio) else self.spin_concurrency.value()

        # Parse custom messages
        custom_msgs = [line.strip() for line in self.txt_custom_msgs.toPlainText().splitlines() if line.strip()]
        if not custom_msgs:
            custom_msgs = REAL_CHAT_MESSAGES

        # Parse proxy list if enabled
        proxy_list = []
        if self.chk_use_proxy.isChecked():
            raw_p = self.txt_proxy_list.toPlainText()
            proxy_list = [l.strip() for l in raw_p.splitlines() if l.strip()]
            if not proxy_list:
                QMessageBox.warning(self, "Thiếu Proxy", "Bạn đã tích chọn 'Bật Proxy' nhưng chưa nhập Proxy nào! Hãy tắt Proxy để dùng Direct IP.")
                return

        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.progress_bar.setValue(0)
        self.progress_bar.setMaximum(acc_count)
        self.lbl_run_stats.setText(f"Mục tiêu: {acc_count} | Thành công: 0 | Lỗi: 0")

        self._append_log(f"=== {mode} | Target: {', '.join(bot_ids)} ===", "INFO")

        wait_reply = self.chk_wait_reply.isChecked()
        self.worker_thread = ChatWorkerThread(
            bot_ids,
            acc_count,
            msgs_range,
            mode,
            proxy_list,
            concurrency,
            custom_msgs,
            wait_for_bot_reply=wait_reply,
            extra_options=extra_options,
        )
        self.worker_thread.sig_log.connect(self._append_log)
        self.worker_thread.sig_progress.connect(self._on_progress)
        self.worker_thread.sig_stat_update.connect(self._on_stat_update)
        self.worker_thread.sig_account_update.connect(self._on_live_account_update)
        self.worker_thread.sig_finished.connect(self._on_finished)
        self.worker_thread.start()

    def _on_progress(self, current: int, total: int):
        self.progress_bar.setMaximum(max(1, total))
        self.progress_bar.setValue(current)

    def _on_stat_update(self, success: int, fail: int):
        target = self.spin_acc_count.value()
        self.lbl_run_stats.setText(f"Mục tiêu: {target} | Thành công: {success} | Lỗi: {fail}")

    def _on_stop_clicked(self):
        if self.worker_thread:
            self.worker_thread.stop()
            self._append_log("Đang gửi tín hiệu dừng quá trình...", "WARNING")
        self.btn_stop.setEnabled(False)
        self.loop_timer.stop()

    def _on_finished(self, success: int, fail: int):
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        target = self.spin_acc_count.value()
        self.lbl_run_stats.setText(f"Mục tiêu: {target} | Thành công: {success} | Lỗi: {fail}")
        self._load_pool_stats_async(release_leases=False)
        self._refresh_job_history_table()

    def _refresh_job_history_table(self):
        if not hasattr(self, "table_job_history"):
            return
        rows = load_job_history()
        self.table_job_history.setUpdatesEnabled(False)
        try:
            self.table_job_history.setRowCount(len(rows))
            for r_i, item in enumerate(rows):
                vals = [
                    str(item.get("bot_id") or ""),
                    str(item.get("bot_name") or ""),
                    str(item.get("mode") or ""),
                    str(item.get("buy_mode") or ""),
                    f"{int(item.get('unit_price') or 0)} kon",
                    f"{int(item.get('purchased_count') or 0)} lượt",
                    f"{int(item.get('achieved_kon') or 0)}/{int(item.get('target_kon') or 0)} kon",
                    str(item.get("finished_at") or ""),
                ]
                for c_i, txt in enumerate(vals):
                    cell = QTableWidgetItem(txt)
                    if c_i in (0, 3, 4, 5, 6, 7):
                        cell.setTextAlignment(Qt.AlignCenter)
                    if c_i == 0:
                        cell.setForeground(QColor("#a78bfa"))
                    elif c_i == 6:
                        cell.setForeground(QColor("#4ade80"))
                    self.table_job_history.setItem(r_i, c_i, cell)
        finally:
            self.table_job_history.setUpdatesEnabled(True)

    def _on_clear_job_history_clicked(self):
        clear_job_history()
        self._refresh_job_history_table()
        self._append_log("🧹 Đã xóa lịch sử Job theo Char ID.", "INFO")

        # Check if auto loop is active
        if self.chk_auto_loop.isChecked():
            mins = self.spin_loop_mins.value()
            self._append_log(f"🔁 Chế độ tự động lặp đang bật. Chiến dịch kế tiếp sẽ chạy sau {mins} phút...", "INFO")
            self.loop_timer.start(mins * 60 * 1000)

    def _on_loop_trigger(self):
        self.loop_timer.stop()
        if self.btn_start.isEnabled():
            self._append_log("🔁 Kích hoạt chiến dịch lặp tự động theo lịch hẹn!", "INFO")
            self._on_start_clicked()

    def closeEvent(self, event):
        for t in (self.loop_timer, self.link_probe_timer, self._table_refresh_timer):
            try:
                t.stop()
            except Exception:
                pass
        try:
            self._persist_mail_settings()
        except Exception:
            pass
        if getattr(self, "worker_thread", None) is not None and self.worker_thread.isRunning():
            try:
                self.worker_thread.stop()
                self.worker_thread.wait(2500)
            except Exception:
                pass
        try:
            for row in list(getattr(self, "account_rows", []) or []):
                em = str(row.get("email") or "").strip()
                if not em:
                    continue
                upsert_vault_record(
                    em,
                    {
                        "uid": row.get("uid") or "",
                        "wallet_candies": int(row.get("wallet_candies") or 0),
                        "daily_ads_watched": int(row.get("daily_ads_watched") or 0),
                        "max_daily_ads": int(row.get("max_daily_ads") or 15),
                        "reward_per_ad": int(row.get("reward_per_ad") or 3),
                        "warmed_up": bool(row.get("warmed_up", False)),
                        "warmed_msgs_count": int(row.get("warmed_msgs_count") or 0),
                        "purchased_album_ids": list(row.get("purchased_album_ids") or []),
                        "country": row.get("country") or "VN",
                        "timezone": row.get("timezone") or "Asia/Ho_Chi_Minh",
                        "reset_countdown": row.get("reset_countdown") or "",
                        "live_status": row.get("status") or "",
                    },
                )
        except Exception:
            pass
        event.accept()


def run_standalone():
    custom_script = os.environ.get("ONYX_DIAG_SCRIPT", "").strip()
    if custom_script and os.path.isfile(custom_script):
        import runpy
        if not QApplication.instance():
            _diag_app = QApplication(sys.argv)
        runpy.run_path(custom_script, run_name="onyx_diag_runner")
        return
    try:
        app = QApplication.instance()
        if not app:
            app = QApplication(sys.argv)
        window = OnyxBotChatWindow()
        window.show()
        app.exec()
    except Exception as e:
        import traceback
        with open(r"C:\Users\DangPC\Desktop\onyx_ui_debug.log", "a", encoding="utf-8") as f:
            f.write(f"Exception in run_standalone: {e}\n{traceback.format_exc()}\n")


if __name__ == "__main__":
    run_standalone()
