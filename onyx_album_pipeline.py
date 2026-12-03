"""
Pipeline 3 Giai Đoạn Độc Lập cho OnyxBotChat (Tích hợp trực tiếp Kho Pool Gmail D1 & Kho Đệm Local):
  - GIAI ĐOẠN 1: Tạo Gmail mới -> Lưu Kho -> Cày FULL toàn bộ lượt quảng cáo AdMob trong ngày -> Lưu Kho (KHÔNG mua Album).
  - GIAI ĐOẠN 2: Lấy Acc từ Kho (kể cả Acc vừa cày kịch trần quảng cáo đang cooldown hoặc Acc tích chọn trên bảng) -> Nuôi Chat 10-15 câu chờ phản hồi.
  - GIAI ĐOẠN 3: Khi người dùng chủ động chọn "Mua Album Từ Kho" -> Xả kẹo có sẵn trong ví các Acc đã nuôi để mua Album.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import queue
import random
import threading
import time
import uuid
import winreg
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

try:
    from local_miraimind_rpc import install_offline_patch as _install_offline_patch
    _install_offline_patch()
except Exception:
    pass

BASE_DIR = Path(__file__).resolve().parent
VAULT_FILE = BASE_DIR / "onyx_pool_vault.json"
MAIL_SETTINGS_FILE = BASE_DIR / "onyx_mail_settings.json"
_VAULT_LOCK = threading.Lock()
SYNC_TTMTOOL_CLOUD_POOL = False  # Mặc định tách riêng 100% thành Kho Gmail Riêng của OnyxBotChat

COUNTRY_TZ_DEFAULTS: dict[str, str] = {
    "VN": "Asia/Ho_Chi_Minh",
    "TW": "Asia/Taipei",
    "HK": "Asia/Hong_Kong",
    "JP": "Asia/Tokyo",
    "KR": "Asia/Seoul",
    "SG": "Asia/Singapore",
    "TH": "Asia/Bangkok",
    "ID": "Asia/Jakarta",
    "MY": "Asia/Kuala_Lumpur",
    "PH": "Asia/Manila",
    "US": "America/New_York",
    "CA": "America/Toronto",
    "GB": "Europe/London",
    "DE": "Europe/Berlin",
    "FR": "Europe/Paris",
    "AU": "Australia/Sydney",
}

COUNTRY_UTC_OFFSETS: dict[str, float] = {
    "VN": 7.0, "TH": 7.0, "ID": 7.0,
    "TW": 8.0, "HK": 8.0, "SG": 8.0, "MY": 8.0, "PH": 8.0,
    "JP": 9.0, "KR": 9.0,
    "US": -5.0, "CA": -5.0,
    "GB": 0.0, "DE": 1.0, "FR": 1.0,
    "AU": 10.0,
}


def resolve_country_timezone(country: str | None, tz_name: str | None) -> tuple[str, str]:
    c = str(country or "VN").strip().upper() or "VN"
    if c == "XS":
        c = "TW" if "Taipei" in str(tz_name or "") else "VN"
    tz = str(tz_name or "").strip() or COUNTRY_TZ_DEFAULTS.get(c, "Asia/Ho_Chi_Minh")
    return c, tz


def get_local_date_and_countdown(tz_name: str, country_code: str = "VN") -> tuple[str, str]:
    """Trả về (ngày YYYY-MM-DD tại nước đó, đếm ngược tới 00:00 tiếp theo tại nước đó)."""
    cc, tz_eff = resolve_country_timezone(country_code, tz_name)
    now_utc = datetime.now(timezone.utc)
    try:
        z = ZoneInfo(tz_eff)
        now_local = now_utc.astimezone(z)
    except Exception:
        off_h = COUNTRY_UTC_OFFSETS.get(cc, 7.0)
        now_local = now_utc.astimezone(timezone(timedelta(hours=off_h)))
    next_midnight = (now_local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    rem_sec = max(0, int((next_midnight - now_local).total_seconds()))
    hh, mm = divmod(rem_sec // 60, 60)
    return now_local.strftime("%Y-%m-%d"), f"{hh:02d}h{mm:02d}p"


async def detect_geo_for_proxy(proxy_model: Any = None, timeout: float = 6.0) -> tuple[str, str, str]:
    """Nhận diện quốc gia, timezone, IP của đường mạng/proxy hiện tại (trả về country, timezone, ip)."""
    from curl_cffi.requests import AsyncSession

    proxy_url = None
    if proxy_model is not None:
        to_url = getattr(proxy_model, "as_url", None) or getattr(proxy_model, "to_url", None)
        if callable(to_url):
            proxy_url = to_url()
        elif hasattr(proxy_model, "host") and hasattr(proxy_model, "port"):
            user = getattr(proxy_model, "username", None)
            pwd = getattr(proxy_model, "password", None)
            scheme = getattr(proxy_model, "scheme", "http") or "http"
            if user and pwd:
                proxy_url = f"{scheme}://{user}:{pwd}@{proxy_model.host}:{proxy_model.port}"
            else:
                proxy_url = f"{scheme}://{proxy_model.host}:{proxy_model.port}"

    with contextlib.suppress(Exception):
        async with AsyncSession(proxy=proxy_url, timeout=timeout) as s:
            r = await s.get("http://ip-api.com/json/?fields=status,countryCode,timezone,query", timeout=timeout)
            if r.status_code == 200:
                j = r.json()
                if j.get("status") == "success" and j.get("countryCode"):
                    cc = str(j["countryCode"]).upper()
                    tz = str(j.get("timezone") or COUNTRY_TZ_DEFAULTS.get(cc, "Asia/Ho_Chi_Minh"))
                    return cc, tz, str(j.get("query") or "")
    return "", "", ""

MAIL_PROVIDER_OPTIONS: list[tuple[str, str]] = [
    ("bamboommo_com", "BambooMMO.com"),
    ("otpgmail_net", "OTPGmail.net"),
    ("gmailvip_vn", "GmailVip.vn"),
    ("1trieumail_com", "1TrieuMail.com"),
    ("tempmail_sdk", "TempMail SDK (Test/Free)"),
]

JOB_HISTORY_PATH = Path(__file__).resolve().parent / "onyx_job_history.json"


def load_job_history() -> list[dict[str, Any]]:
    """Đọc danh sách lịch sử job đã chạy theo từng Char ID."""
    with contextlib.suppress(Exception):
        if JOB_HISTORY_PATH.is_file():
            raw = json.loads(JOB_HISTORY_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                return [x for x in raw if isinstance(x, dict)]
    return []


def record_job_history_entry(
    bot_id: str,
    *,
    bot_name: str = "",
    mode: str = "",
    buy_mode: str = "",
    unit_price: int = 0,
    target_kon: int = 0,
    achieved_kon: int = 0,
    purchased_count: int = 0,
    fail_count: int = 0,
) -> None:
    """Lưu kết quả job vào onyx_job_history.json (mới nhất lên đầu)."""
    clean_id = str(bot_id or "").strip().upper()
    if not clean_id:
        return
    rows = load_job_history()
    entry = {
        "bot_id": clean_id,
        "bot_name": str(bot_name or clean_id),
        "mode": str(mode or ""),
        "buy_mode": str(buy_mode or ""),
        "unit_price": int(unit_price or 0),
        "target_kon": int(target_kon or 0),
        "achieved_kon": int(achieved_kon or 0),
        "purchased_count": int(purchased_count or 0),
        "fail_count": int(fail_count or 0),
        "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    rows.insert(0, entry)
    with contextlib.suppress(Exception):
        JOB_HISTORY_PATH.write_text(json.dumps(rows[:300], ensure_ascii=False, indent=2), encoding="utf-8")


def clear_job_history() -> None:
    """Xóa toàn bộ lịch sử job đã làm."""
    with contextlib.suppress(Exception):
        JOB_HISTORY_PATH.write_text("[]", encoding="utf-8")


# ==============================================================================
# 1. QUẢN LÝ KHO ĐỆM LOCAL + HỢP NHẤT DANH SÁCH ACC VỚI CLOUD POOL D1
# ==============================================================================
def load_vault_records() -> dict[str, dict[str, Any]]:
    """Đọc kho đệm local (key = email viết thường) để giữ session_state kể cả khi acc hết lượt ads hôm nay (cooldown)."""
    with _VAULT_LOCK:
        if not VAULT_FILE.is_file():
            return {}
        with contextlib.suppress(Exception):
            raw = json.loads(VAULT_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return raw
        return {}


def upsert_vault_record(email: str, updates: dict[str, Any]) -> dict[str, Any]:
    clean_email = str(email or "").strip().lower()
    if not clean_email:
        return updates
    with _VAULT_LOCK:
        data: dict[str, dict[str, Any]] = {}
        if VAULT_FILE.is_file():
            with contextlib.suppress(Exception):
                loaded = json.loads(VAULT_FILE.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data = loaded
        cur = dict(data.get(clean_email) or {})
        for k, v in updates.items():
            if v is not None:
                cur[k] = v
        cur["email"] = email.strip()
        cur["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        data[clean_email] = cur
        with contextlib.suppress(Exception):
            VAULT_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return cur


def get_vault_summary() -> tuple[int, int, int]:
    """Trả về (tổng_acc_local, số_acc_đã_nuôi, tổng_kẹo_ước_tính)."""
    records = load_vault_records()
    total = len(records)
    warmed = sum(1 for r in records.values() if r.get("warmed_up"))
    candies = sum(int(r.get("wallet_candies") or 0) for r in records.values())
    return total, warmed, candies


def delete_vault_records(emails: list[str]) -> int:
    """Xóa các tài khoản được chọn khỏi Kho Riêng onyx_pool_vault.json."""
    targets = {str(e or "").strip().lower() for e in (emails or []) if str(e or "").strip()}
    if not targets:
        return 0
    removed = 0
    with _VAULT_LOCK:
        if not VAULT_FILE.is_file():
            return 0
        data: dict[str, dict[str, Any]] = {}
        with contextlib.suppress(Exception):
            loaded = json.loads(VAULT_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        for k in list(data.keys()):
            if k.lower() in targets:
                data.pop(k, None)
                removed += 1
        if removed:
            with contextlib.suppress(Exception):
                VAULT_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return removed


def make_bot_unlock_key(bot_id: str) -> str:
    clean_bot = str(bot_id or "").strip().upper()
    return f"bot_unlock:{clean_bot}"


def make_album_unlock_key(bot_id: str, album_pid: str) -> str:
    clean_bot = str(bot_id or "").strip().upper()
    clean_pid = str(album_pid or "").strip()
    if clean_pid.lower().startswith("album:"):
        parts = clean_pid.split(":", 2)
        if len(parts) == 3:
            clean_pid = parts[2].strip()
    return f"album:{clean_bot}:{clean_pid}" if clean_bot else clean_pid


def _extract_raw_album_pid(entry: str) -> tuple[str, str]:
    """Trả về (bot_id_nếu_có, raw_album_pid) hoặc ('', '') nếu là bot_unlock."""
    s = str(entry or "").strip()
    if not s or s.lower().startswith("bot_unlock:"):
        return "", ""
    if s.lower().startswith("album:"):
        parts = s.split(":", 2)
        if len(parts) == 3:
            return parts[1].strip().upper(), parts[2].strip()
    return "", s


def has_unlocked_bot(purchased_ids: list[str] | set[str] | None, bot_id: str) -> bool:
    """Quy tắc 1: 1 acc chỉ được mở khóa 1 Char tối đa 1 lần duy nhất."""
    clean_bot = str(bot_id or "").strip().upper()
    if not clean_bot or not purchased_ids:
        return False
    target_low = f"bot_unlock:{clean_bot}".lower()
    return any(str(x or "").strip().lower() == target_low for x in purchased_ids)


def has_unlocked_album(purchased_ids: list[str] | set[str] | None, bot_id: str, album_pid: str) -> bool:
    """
    Quy tắc 2: Mỗi Album cụ thể (albumPid) chỉ được mở 1 lần duy nhất trên 1 acc.
    Các Album khác chưa mở của cùng Char đó trả về False để acc vẫn mua tiếp được.
    """
    clean_bot = str(bot_id or "").strip().upper()
    _, target_pid = _extract_raw_album_pid(album_pid)
    if not target_pid:
        target_pid = str(album_pid or "").strip()
    if not target_pid or not purchased_ids:
        return False
    for entry in purchased_ids:
        ebot, epid = _extract_raw_album_pid(entry)
        if not epid:
            continue
        if epid == target_pid and (not ebot or not clean_bot or ebot == clean_bot):
            return True
    return False


def get_unpurchased_albums_for_account(
    purchased_ids: list[str] | set[str] | None,
    bot_id: str,
    album_pids: list[str],
) -> list[str]:
    """Lấy danh sách các albumPid của Char mà acc này CHƯA mở (giữ nguyên thứ tự, loại trùng)."""
    seen: set[str] = set()
    avail: list[str] = []
    for raw_p in album_pids or []:
        _, clean_pid = _extract_raw_album_pid(raw_p)
        pid = clean_pid or str(raw_p or "").strip()
        if not pid or pid in seen:
            continue
        seen.add(pid)
        if not has_unlocked_album(purchased_ids, bot_id, pid):
            avail.append(pid)
    return avail


def record_purchased_item(
    purchased_ids: list[str] | None,
    item_key: str,
    *,
    bot_id: str = "",
    is_bot_unlock: bool = False,
) -> list[str]:
    """Ghi nhận chuẩn hóa lượt mở Char / Album vào danh sách lịch sử của acc, chống ghi trùng 100%."""
    out = [str(x).strip() for x in (purchased_ids or []) if str(x or "").strip()]
    raw_item = str(item_key or "").strip()
    if not raw_item and not (is_bot_unlock and bot_id):
        return out

    if is_bot_unlock or raw_item.lower().startswith("bot_unlock:"):
        b_id = str(bot_id or (raw_item.split(":", 1)[1] if ":" in raw_item else raw_item)).strip().upper()
        if not b_id:
            return out
        canon = make_bot_unlock_key(b_id)
        if not has_unlocked_bot(out, b_id):
            out.append(canon)
        return out

    ebot, epid = _extract_raw_album_pid(raw_item)
    eff_bot = str(bot_id or ebot or "").strip().upper()
    eff_pid = epid or raw_item
    if not eff_pid:
        return out
    canon = make_album_unlock_key(eff_bot, eff_pid) if eff_bot else eff_pid

    replaced = False
    for idx, existing in enumerate(out):
        ex_bot, ex_pid = _extract_raw_album_pid(existing)
        if ex_pid == eff_pid and (not ex_bot or not eff_bot or ex_bot == eff_bot):
            out[idx] = canon
            replaced = True
            break
    if not replaced:
        out.append(canon)
    return out


async def sync_account_unlocked_albums_from_server(
    fetcher: Any,
    bot_id: str,
    purchased_ids: list[str] | None,
) -> list[str]:
    """Đồng bộ các Album mà tài khoản này đã mở sẵn trên server MiraiMind (unlocked == 1) để tuyệt đối không mua trùng."""
    from core.platforms.miraimind.album_topup import iter_dicts
    from core.platforms.miraimind.runners.album_topup_job_runner import AlbumPidResolver

    clean_bot = str(bot_id or "").strip().upper()
    merged = list(purchased_ids or [])
    if not fetcher or not clean_bot:
        return merged
    with contextlib.suppress(Exception):
        resolver = AlbumPidResolver(bot_id=clean_bot, album_price=0, reuse_across_accounts=False)
        raw_albums = await resolver._get_albums_raw(fetcher)
        for node in iter_dicts(raw_albums):
            pid = str(node.get("albumPid") or node.get("pid") or "").strip()
            unlocked_val = node.get("unlocked")
            is_unlocked = bool(unlocked_val) and str(unlocked_val).strip().lower() not in ("0", "false", "none")
            if pid and is_unlocked:
                merged = record_purchased_item(merged, pid, bot_id=clean_bot, is_bot_unlock=False)
    return merged


def summarize_account_purchases_for_bot(
    purchased_ids: list[str] | None,
    bot_id: str = "",
    known_bot_album_pids: list[str] | None = None,
) -> dict[str, Any]:
    """Tổng hợp lịch sử mở khóa của 1 acc (toàn cục & riêng cho Char đang chọn trên giao diện)."""
    items = [str(x).strip() for x in (purchased_ids or []) if str(x or "").strip()]
    clean_bot = str(bot_id or "").strip().upper()

    unlocked_chars: list[str] = []
    albums_by_bot: dict[str, list[str]] = {}
    legacy_albums: list[str] = []

    for entry in items:
        if entry.lower().startswith("bot_unlock:"):
            cid = entry.split(":", 1)[1].strip().upper()
            if cid and cid not in unlocked_chars:
                unlocked_chars.append(cid)
        else:
            ebot, epid = _extract_raw_album_pid(entry)
            if ebot and epid:
                albums_by_bot.setdefault(ebot, [])
                if epid not in albums_by_bot[ebot]:
                    albums_by_bot[ebot].append(epid)
            elif epid and epid not in legacy_albums:
                legacy_albums.append(epid)

    bot_unlocked = has_unlocked_bot(items, clean_bot) if clean_bot else False
    if known_bot_album_pids is not None and clean_bot:
        rem = get_unpurchased_albums_for_account(items, clean_bot, known_bot_album_pids)
        unique_known = list(dict.fromkeys(str(p).strip() for p in known_bot_album_pids if str(p).strip()))
        bot_alb_total: int | None = len(unique_known)
        bot_alb_rem: int | None = len(rem)
        bot_alb_bought = max(0, bot_alb_total - bot_alb_rem)
    else:
        bot_alb_total = None
        bot_alb_rem = None
        bot_alb_bought = len(albums_by_bot.get(clean_bot, [])) if clean_bot else 0

    tip_lines: list[str] = []
    if unlocked_chars:
        tip_lines.append(f"🔓 Char đã mở khóa (1 lần/char): {', '.join(unlocked_chars)}")
    for b_k, pids in albums_by_bot.items():
        short_pids = ", ".join(p[:12] + "..." if len(p) > 15 else p for p in pids[:6])
        more = f" (+{len(pids) - 6})" if len(pids) > 6 else ""
        tip_lines.append(f"📸 Album đã mở của {b_k} ({len(pids)} album): {short_pids}{more}")
    if legacy_albums:
        short_leg = ", ".join(p[:12] + "..." if len(p) > 15 else p for p in legacy_albums[:6])
        tip_lines.append(f"📸 Album đã mở (cũ, {len(legacy_albums)}): {short_leg}")
    if not tip_lines:
        tip_lines.append("Chưa mở khóa Char hay Album nào.")

    return {
        "total_count": len(unlocked_chars) + sum(len(v) for v in albums_by_bot.values()) + len(legacy_albums),
        "unlocked_chars_count": len(unlocked_chars),
        "bot_unlocked": bot_unlocked,
        "bot_albums_bought": bot_alb_bought,
        "bot_albums_total": bot_alb_total,
        "bot_albums_remaining": bot_alb_rem,
        "tooltip_lines": tip_lines,
    }


def get_private_vault_accounts() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Đọc toàn bộ tài khoản từ Kho Gmail Riêng (onyx_pool_vault.json), tự reset 00:00 theo múi giờ từng nước."""
    vault = load_vault_records()
    rows: list[dict[str, Any]] = []
    ready_cnt = 0
    cooldown_cnt = 0
    warmed_cnt = 0
    total_candies = 0

    for low, v_rec in vault.items():
        em = str(v_rec.get("email") or low).strip()
        if not em:
            continue
        max_ads = int(v_rec.get("max_daily_ads") or 15)
        watched = int(v_rec.get("daily_ads_watched") or 0)
        acc_country, acc_tz = resolve_country_timezone(v_rec.get("country"), v_rec.get("timezone"))
        reward_per_ad = int(v_rec.get("reward_per_ad") or 3)
        today_local, reset_cd = get_local_date_and_countdown(acc_tz, acc_country)
        last_watch_local = str(v_rec.get("last_watch_date_local") or "")

        if last_watch_local and last_watch_local != today_local and watched > 0:
            watched = 0
            upsert_vault_record(
                em,
                {
                    "daily_ads_watched": 0,
                    "last_watch_date_local": today_local,
                    "live_status": f"🔄 Đã reset 00:00 ({acc_country})",
                },
            )

        pids = list(v_rec.get("purchased_album_ids") or [])
        wallet = int(v_rec.get("wallet_candies") or 0)
        warmed = bool(v_rec.get("warmed_up", False))
        st_str = "cooldown" if watched >= max_ads else "ready"
        if st_str == "ready":
            ready_cnt += 1
        else:
            cooldown_cnt += 1
        if warmed:
            warmed_cnt += 1
        total_candies += wallet

        rows.append(
            {
                "account_id": str(v_rec.get("account_id") or v_rec.get("uid") or ""),
                "email": em,
                "uid": str(v_rec.get("uid") or v_rec.get("chat_user_id") or ""),
                "wallet_candies": wallet,
                "daily_ads_watched": watched,
                "max_daily_ads": max_ads,
                "remaining_ads_today": max(0, max_ads - watched),
                "reward_per_ad": reward_per_ad,
                "country": acc_country,
                "timezone": acc_tz,
                "reset_countdown": reset_cd,
                "last_watch_date_local": last_watch_local or today_local,
                "purchased_album_ids": pids,
                "purchased_count": len(pids),
                "warmed_up": warmed,
                "warmed_msgs_count": int(v_rec.get("warmed_msgs_count") or 0),
                "status": str(v_rec.get("live_status") or st_str),
                "raw_status": st_str,
                "has_local_session": bool(v_rec.get("session_state")),
                "updated_at": str(v_rec.get("updated_at") or ""),
            }
        )

    rows.sort(
        key=lambda r: (
            0 if r.get("warmed_up") else 1,
            -int(r.get("wallet_candies") or 0),
            str(r.get("updated_at") or ""),
        )
    )
    stats = {
        "total": len(rows),
        "ready": ready_cnt,
        "leased": 0,
        "cooldown": cooldown_cnt,
        "banned": 0,
        "total_candies": total_candies,
        "warmed": warmed_cnt,
    }
    return rows, stats


async def import_ttmtool_pool_to_private_vault(cloud: Any) -> int:
    """Chỉ khi người dùng bấm Nhập thủ công mới copy acc từ Pool TTMTool sang Kho Riêng."""
    imported = 0
    listed = await cloud.list_ad_pool_accounts(platform="miraimind")
    accs = getattr(listed, "accounts", None) or []
    if not accs:
        return 0
    # Thuê tạm để lấy session_state nếu cần rồi nhả ngay
    leases = await cloud.lease_ad_pool_accounts(platform="miraimind", limit=100, min_candies_needed=0)
    sess_by_email: dict[str, Any] = {}
    for l_acc in leases or []:
        em_l = str(l_acc.get("email") or "").strip().lower()
        if em_l and l_acc.get("session_state"):
            sess_by_email[em_l] = l_acc.get("session_state")
        cid = l_acc.get("account_id") or l_acc.get("id")
        if cid:
            with contextlib.suppress(Exception):
                await cloud.release_ad_pool_account(account_id=str(cid), platform="miraimind")

    vault = load_vault_records()
    for item in accs:
        d = item.model_dump() if hasattr(item, "model_dump") else (dict(item) if isinstance(item, dict) else {})
        em = str(d.get("email") or getattr(item, "email", "") or "").strip()
        if not em:
            continue
        low = em.lower()
        sess = sess_by_email.get(low) or (vault.get(low) or {}).get("session_state")
        acc_cc, acc_tz = resolve_country_timezone(d.get("country"), d.get("timezone"))
        today_loc, reset_cd = get_local_date_and_countdown(acc_tz, acc_cc)
        upsert_vault_record(
            em,
            {
                "account_id": str(d.get("id") or d.get("account_id") or ""),
                "uid": str(d.get("uid") or d.get("chat_user_id") or ""),
                "chat_user_id": str(d.get("chat_user_id") or d.get("uid") or ""),
                "session_state": sess,
                "wallet_candies": int(d.get("wallet_candies") or 0),
                "daily_ads_watched": int(d.get("daily_ads_watched") or 0),
                "max_daily_ads": int(d.get("max_daily_ads") or 15),
                "reward_per_ad": int(d.get("reward_per_ad") or 3),
                "country": acc_cc,
                "timezone": acc_tz,
                "reset_countdown": reset_cd,
                "last_watch_date_local": today_loc,
                "purchased_album_ids": list(d.get("purchased_album_ids") or []),
            },
        )
        imported += 1
    return imported


async def fetch_merged_pool_accounts(cloud: Any = None, include_cloud: bool = SYNC_TTMTOOL_CLOUD_POOL) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    Mặc định chỉ đọc từ Kho Gmail Riêng (onyx_pool_vault.json) để độc lập 100% với TTMTool.
    """
    if not include_cloud or cloud is None:
        return get_private_vault_accounts()
    vault = load_vault_records()
    merged_by_email: dict[str, dict[str, Any]] = {}
    cloud_stats = {
        "total": 0,
        "ready": 0,
        "leased": 0,
        "cooldown": 0,
        "banned": 0,
        "total_candies": 0,
    }

    with contextlib.suppress(Exception):
        res = await cloud.list_ad_pool_accounts(platform="miraimind")
        st = getattr(res, "stats", None)
        if st is not None:
            for k in cloud_stats:
                val = getattr(st, k, None)
                if val is None and isinstance(st, dict):
                    val = st.get(k)
                if val is not None:
                    cloud_stats[k] = int(val or 0)

        accs = getattr(res, "accounts", None) or []
        for item in accs:
            d = item.model_dump() if hasattr(item, "model_dump") else (dict(item) if isinstance(item, dict) else {})
            em = str(d.get("email") or getattr(item, "email", "") or "").strip()
            if not em:
                continue
            low = em.lower()
            v_rec = vault.get(low) or {}
            acc_id = str(d.get("id") or d.get("account_id") or getattr(item, "id", "") or v_rec.get("account_id") or "")
            uid = str(d.get("uid") or d.get("chat_user_id") or getattr(item, "uid", "") or v_rec.get("uid") or "")
            max_ads = int(d.get("max_daily_ads") or getattr(item, "max_daily_ads", 0) or v_rec.get("max_daily_ads") or 15)
            watched = int(
                d.get("daily_ads_watched")
                if d.get("daily_ads_watched") is not None
                else (getattr(item, "daily_ads_watched", None) if getattr(item, "daily_ads_watched", None) is not None else (v_rec.get("daily_ads_watched") or 0))
            )
            wallet = int(
                d.get("wallet_candies")
                if d.get("wallet_candies") is not None
                else (getattr(item, "wallet_candies", None) if getattr(item, "wallet_candies", None) is not None else (v_rec.get("wallet_candies") or 0))
            )
            # Nếu Vault local vừa cập nhật mới hơn (vd vừa mua album hoặc vừa cày xong)
            if v_rec.get("wallet_candies") is not None and v_rec.get("daily_ads_watched", 0) > watched:
                watched = int(v_rec["daily_ads_watched"])
                wallet = int(v_rec["wallet_candies"])

            pids = list(d.get("purchased_album_ids") or getattr(item, "purchased_album_ids", None) or v_rec.get("purchased_album_ids") or [])
            for vp in v_rec.get("purchased_album_ids") or []:
                if vp not in pids:
                    pids.append(vp)

            raw_status = str(d.get("status") or getattr(item, "status", "") or "ready")
            acc_country, acc_tz = resolve_country_timezone(
                str(d.get("country") or getattr(item, "country", "") or v_rec.get("country") or "VN"),
                str(d.get("timezone") or getattr(item, "timezone", "") or v_rec.get("timezone") or "Asia/Ho_Chi_Minh"),
            )
            reward_per_ad = int(
                d.get("reward_per_ad")
                if d.get("reward_per_ad") is not None
                else (getattr(item, "reward_per_ad", None) or v_rec.get("reward_per_ad") or 3)
            )
            today_local, reset_cd = get_local_date_and_countdown(acc_tz, acc_country)
            last_watch_local = str(v_rec.get("last_watch_date_local") or d.get("last_watch_date_utc") or "")

            # Tự động reset về 0 lượt quảng cáo khi đã qua 00:00 giờ địa phương của nước tạo acc!
            if last_watch_local and last_watch_local != today_local and watched > 0:
                watched = 0
                if raw_status == "cooldown":
                    raw_status = "ready"
                if low in vault:
                    upsert_vault_record(
                        em,
                        {
                            "daily_ads_watched": 0,
                            "last_watch_date_local": today_local,
                            "live_status": f"🔄 Đã reset 00:00 ({acc_country})",
                        },
                    )
            elif watched >= max_ads and raw_status == "ready":
                raw_status = "cooldown"

            merged_by_email[low] = {
                "account_id": acc_id,
                "email": em,
                "uid": uid,
                "wallet_candies": wallet,
                "daily_ads_watched": watched,
                "max_daily_ads": max_ads,
                "remaining_ads_today": max(0, max_ads - watched),
                "reward_per_ad": reward_per_ad,
                "country": acc_country,
                "timezone": acc_tz,
                "reset_countdown": reset_cd,
                "last_watch_date_local": last_watch_local or today_local,
                "purchased_album_ids": pids,
                "purchased_count": len(pids),
                "warmed_up": bool(v_rec.get("warmed_up", False)),
                "warmed_msgs_count": int(v_rec.get("warmed_msgs_count") or 0),
                "status": v_rec.get("live_status") or raw_status,
                "raw_status": raw_status,
                "has_local_session": bool(v_rec.get("session_state")),
                "updated_at": str(d.get("updated_at") or v_rec.get("updated_at") or ""),
            }

    # Bổ sung những acc vừa tạo trong Vault local nếu Cloud chưa kịp index
    for low, v_rec in vault.items():
        if low in merged_by_email:
            continue
        em = str(v_rec.get("email") or low)
        max_ads = int(v_rec.get("max_daily_ads") or 15)
        watched = int(v_rec.get("daily_ads_watched") or 0)
        acc_country, acc_tz = resolve_country_timezone(v_rec.get("country"), v_rec.get("timezone"))
        reward_per_ad = int(v_rec.get("reward_per_ad") or 3)
        today_local, reset_cd = get_local_date_and_countdown(acc_tz, acc_country)
        last_watch_local = str(v_rec.get("last_watch_date_local") or "")
        if last_watch_local and last_watch_local != today_local and watched > 0:
            watched = 0
            upsert_vault_record(em, {"daily_ads_watched": 0, "last_watch_date_local": today_local})
        pids = list(v_rec.get("purchased_album_ids") or [])
        st_str = "cooldown" if watched >= max_ads else "ready"
        merged_by_email[low] = {
            "account_id": str(v_rec.get("account_id") or v_rec.get("uid") or ""),
            "email": em,
            "uid": str(v_rec.get("uid") or v_rec.get("chat_user_id") or ""),
            "wallet_candies": int(v_rec.get("wallet_candies") or 0),
            "daily_ads_watched": watched,
            "max_daily_ads": max_ads,
            "remaining_ads_today": max(0, max_ads - watched),
            "reward_per_ad": reward_per_ad,
            "country": acc_country,
            "timezone": acc_tz,
            "reset_countdown": reset_cd,
            "last_watch_date_local": last_watch_local or today_local,
            "purchased_album_ids": pids,
            "purchased_count": len(pids),
            "warmed_up": bool(v_rec.get("warmed_up", False)),
            "warmed_msgs_count": int(v_rec.get("warmed_msgs_count") or 0),
            "status": str(v_rec.get("live_status") or st_str),
            "raw_status": st_str,
            "has_local_session": bool(v_rec.get("session_state")),
            "updated_at": str(v_rec.get("updated_at") or ""),
        }

    rows = list(merged_by_email.values())
    rows.sort(
        key=lambda r: (
            0 if r.get("warmed_up") else 1,
            -int(r.get("wallet_candies") or 0),
            str(r.get("updated_at") or ""),
        )
    )
    cloud_stats["total"] = max(cloud_stats["total"], len(rows))
    cloud_stats["warmed"] = sum(1 for r in rows if r.get("warmed_up"))
    cloud_stats["total_candies"] = max(
        cloud_stats["total_candies"],
        sum(int(r.get("wallet_candies") or 0) for r in rows),
    )
    return rows, cloud_stats


# ==============================================================================
# 2. ĐỌC / LƯU CẤU HÌNH API KEY MAIL & PRODUCT IDS TỪ TTMTOOL REGISTRY
# ==============================================================================
def load_mail_settings() -> dict[str, Any]:
    out: dict[str, Any] = {
        "selected_provider": "bamboommo_com",
        "keys": {k: "" for k, _ in MAIL_PROVIDER_OPTIONS},
        "product_ids": {
            "gmailvip_vn": "",
            "1trieumail_com": "",
        },
        "captcha_provider": "geetest_nine",
    }
    reg_subkeys = [
        r"Software\SvyFlow\TTM-Tool\runtime\miraimind",
        r"Software\SvyFlow\TTM-Tool\runtime",
        r"Software\SvyFlow\Mirai.AI\runtime\miraimind",
        r"Software\SvyFlow\Mirai.AI\runtime",
    ]
    found_album_prov = ""
    for sub in reg_subkeys:
        with contextlib.suppress(Exception):
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub) as k:
                i = 0
                while True:
                    try:
                        name, val, _ = winreg.EnumValue(k, i)
                        i += 1
                        low = name.lower()
                        sval = str(val or "").strip()
                        if not sval:
                            continue
                        if low == "album_mail_provider" and sval in out["keys"] and not found_album_prov:
                            found_album_prov = sval
                            out["selected_provider"] = sval
                        elif low == "mail_provider" and sval in out["keys"] and not found_album_prov:
                            out["selected_provider"] = sval
                        elif "api_key_otpgmail" in low and not out["keys"]["otpgmail_net"]:
                            out["keys"]["otpgmail_net"] = sval
                        elif "api_key_bamboommo" in low and not out["keys"]["bamboommo_com"]:
                            out["keys"]["bamboommo_com"] = sval
                        elif "api_key_1trieumail" in low and not out["keys"]["1trieumail_com"]:
                            out["keys"]["1trieumail_com"] = sval
                        elif "api_key_gmailvip" in low and not out["keys"]["gmailvip_vn"]:
                            out["keys"]["gmailvip_vn"] = sval
                        elif "product_ids_gmailvip" in low and not out["product_ids"]["gmailvip_vn"]:
                            out["product_ids"]["gmailvip_vn"] = sval
                        elif "product_ids_1trieumail" in low and not out["product_ids"]["1trieumail_com"]:
                            out["product_ids"]["1trieumail_com"] = sval
                        elif low == "captcha_provider":
                            out["captcha_provider"] = sval
                    except OSError:
                        break

    if MAIL_SETTINGS_FILE.is_file():
        with contextlib.suppress(Exception):
            saved = json.loads(MAIL_SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                if saved.get("selected_provider") in out["keys"]:
                    out["selected_provider"] = saved["selected_provider"]
                skeys = saved.get("keys")
                if isinstance(skeys, dict):
                    for pk in out["keys"]:
                        if skeys.get(pk):
                            out["keys"][pk] = str(skeys[pk]).strip()
                spids = saved.get("product_ids")
                if isinstance(spids, dict):
                    for pk in out["product_ids"]:
                        if spids.get(pk):
                            out["product_ids"][pk] = str(spids[pk]).strip()
    return out


def save_mail_settings(selected_provider: str, keys: dict[str, str], product_ids: dict[str, str] | None = None) -> None:
    cur = load_mail_settings()
    merged_keys = dict(cur.get("keys") or {})
    for k, v in (keys or {}).items():
        if v is not None and str(v).strip():
            merged_keys[k] = str(v).strip()
    merged_pids = dict(cur.get("product_ids") or {})
    if product_ids:
        for k, v in product_ids.items():
            if v is not None:
                merged_pids[k] = str(v).strip()
    payload = {
        "selected_provider": selected_provider,
        "keys": merged_keys,
        "product_ids": merged_pids,
    }
    with contextlib.suppress(Exception):
        MAIL_SETTINGS_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


# ==============================================================================
# 3. CÁC HÀM TIỆN ÍCH NỘI BỘ DÙNG CHUNG
# ==============================================================================
def _parse_ad_bonus_dict(ad_info: Any) -> dict[str, Any]:
    """Đọc chuẩn cả dict lẫn object từ fetcher.get_ad_bonus_info()."""
    def _g(key: str, default: Any = None) -> Any:
        if isinstance(ad_info, dict):
            v = ad_info.get(key)
            if v is None and isinstance(ad_info.get("data"), dict):
                v = ad_info["data"].get(key)
            return default if v is None else v
        v = getattr(ad_info, key, None)
        return default if v is None else v

    total_count = int(_g("total_count", _g("totalCount", 15)) or 15)
    watch_count = int(_g("watch_count", _g("watchCount", 0)) or 0)
    reward_per_ad = int(_g("reward_per_ad", _g("rewardPerAd", 10)) or 10)
    show_type = int(_g("show_type", _g("showType", 0)) or 0)
    is_eligible = bool(_g("is_eligible", show_type > 0))
    ad_unit_id = str(_g("ad_unit_id", _g("adUnitId", "")) or "").strip()
    return {
        "is_eligible": is_eligible,
        "show_type": show_type,
        "total_count": max(1, total_count),
        "watch_count": max(0, watch_count),
        "reward_per_ad": max(1, reward_per_ad),
        "ad_unit_id": ad_unit_id,
    }


def _serialize_fetcher_session(fetcher: Any) -> tuple[str, str, str, str, str]:
    """Trả về (session_json, uid, chat_user_id, country, timezone)."""
    exp_state = fetcher.export_authenticated_session()
    dev = exp_state.device
    dev_dump = dev.model_dump() if hasattr(dev, "model_dump") else dev.dict()
    session_json = json.dumps(
        {
            "device": dev_dump,
            "session_crypto_key": exp_state.session_crypto_key,
            "common_ext_local_time": exp_state.common_ext_local_time,
        },
        ensure_ascii=False,
    )
    reg_uid = str(getattr(dev, "uid", "") or getattr(dev, "chat_user_id", "") or "").strip()
    chat_uid = str(getattr(dev, "chat_user_id", "") or reg_uid).strip()
    country = str(getattr(dev, "country", "") or getattr(dev, "area", "") or "VN").upper()
    tz = str(getattr(dev, "timezone", "") or "Asia/Ho_Chi_Minh")
    return session_json, reg_uid, chat_uid, country, tz


async def _resolve_pool_account_id(cloud: Any, save_res: Any, email: str, fallback_uid: str = "") -> str | None:
    """Bóc account_id vừa lưu trên Cloud Pool D1 (hỗ trợ cả int trả về từ save_ad_pool_accounts)."""
    if isinstance(save_res, dict):
        for key in ("account_id", "id"):
            if save_res.get(key):
                return str(save_res[key])
        for list_key in ("account_ids", "ids"):
            arr = save_res.get(list_key)
            if isinstance(arr, list) and arr:
                return str(arr[0])

    with contextlib.suppress(Exception):
        listed = await cloud.list_ad_pool_accounts(platform="miraimind")
        items = getattr(listed, "accounts", None) or []
        target_low = email.strip().lower()
        for item in items:
            iem = str(getattr(item, "email", "") or (item.get("email") if isinstance(item, dict) else "")).strip().lower()
            if iem == target_low:
                iid = getattr(item, "id", None) or getattr(item, "account_id", None)
                if iid is None and isinstance(item, dict):
                    iid = item.get("account_id") or item.get("id")
                if iid:
                    return str(iid)
    return fallback_uid or None


def create_configured_mail_provider(provider_code: str, api_key: str) -> Any:
    from core.mail.factory import create_mail_provider

    ms = load_mail_settings()
    pids = (ms.get("product_ids") or {}).get(provider_code) or None
    kwargs: dict[str, Any] = {
        "name": provider_code,
        "platform": "miraimind",
    }
    if provider_code != "tempmail_sdk":
        kwargs["api_key"] = api_key.strip()
    if pids:
        kwargs["product_ids"] = pids
    return create_mail_provider(**kwargs)


def _find_adb_binary() -> str | None:
    import shutil

    adb_candidates = [
        r"C:\LDPlayer\LDPlayer14\adb.exe",
        r"C:\LDPlayer\LDPlayer9\adb.exe",
        r"D:\LDPlayer\LDPlayer14\adb.exe",
        r"D:\LDPlayer\LDPlayer9\adb.exe",
    ]
    which_adb = shutil.which("adb")
    if which_adb:
        adb_candidates.insert(0, which_adb)
    for adb_bin in adb_candidates:
        if Path(adb_bin).is_file():
            return adb_bin
    return None


def _detect_online_adb_serials() -> list[str]:
    """Tự động phát hiện các giả lập LDPlayer đang bật sẵn để gắn trực tiếp không cần chờ boot instance khác."""
    import subprocess

    adb_bin = _find_adb_binary()
    if not adb_bin:
        return []
    with contextlib.suppress(Exception):
        cp = subprocess.run(
            [adb_bin, "devices"],
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        serials: list[str] = []
        for raw_line in (cp.stdout or "").splitlines():
            line = raw_line.strip()
            if not line or line.lower().startswith("list of devices"):
                continue
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device":
                serials.append(parts[0])
        if serials:
            return serials
    return []


def _optimize_ldplayer_configs_before_launch() -> None:
    """Ép sẵn cấu hình nhẹ (30 FPS, tắt tiếng, không hiện FPS; tab runner 360x640/160 DPI) trước khi tool mở tab LDPlayer."""
    for base in (
        Path(r"C:\LDPlayer\LDPlayer14\vms\config"),
        Path(r"C:\LDPlayer\LDPlayer9\vms\config"),
        Path(r"D:\LDPlayer\LDPlayer14\vms\config"),
        Path(r"D:\LDPlayer\LDPlayer9\vms\config"),
    ):
        if not base.is_dir():
            continue
        for cfg_path in sorted(base.glob("leidian*.config")):
            with contextlib.suppress(Exception):
                data = json.loads(cfg_path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    continue
                is_runner = cfg_path.stem != "leidian0" or "admob" in str(data.get("statusSettings.playerName") or "").lower()
                data["basicSettings.fps"] = 30
                data["basicSettings.reduceAudio"] = True
                data["basicSettings.displayFps"] = False
                data["basicSettings.verticalSync"] = False
                if is_runner:
                    data["advancedSettings.resolution"] = {"width": 360, "height": 640}
                    data["advancedSettings.resolutionDpi"] = 160
                    data["advancedSettings.cpuCount"] = 2
                    data["advancedSettings.memorySize"] = 3072
                cfg_path.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")


def _optimize_emulator_runtime(serial: str) -> None:
    """Tối ưu trực tiếp Android runtime ngay khi gắn/mở tab giả lập (tắt animation, whitelist pin, dọn cache)."""
    import subprocess

    adb_bin = _find_adb_binary()
    if not adb_bin or not serial:
        return
    cmd = (
        "settings put global window_animation_scale 0; "
        "settings put global transition_animation_scale 0; "
        "settings put global animator_duration_scale 0; "
        "dumpsys deviceidle whitelist +com.immomo.miraimind; "
        "am kill-all"
    )
    with contextlib.suppress(Exception):
        subprocess.run(
            [adb_bin, "-s", serial, "shell", cmd],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )


def _find_ldconsole_binary() -> str | None:
    for p in (
        r"C:\LDPlayer\LDPlayer14\ldconsole.exe",
        r"C:\LDPlayer\LDPlayer9\ldconsole.exe",
        r"D:\LDPlayer\LDPlayer14\ldconsole.exe",
        r"D:\LDPlayer\LDPlayer9\ldconsole.exe",
    ):
        if Path(p).is_file():
            return p
    return None


def _is_emulator_responsive() -> bool:
    import subprocess

    adb_bin = _find_adb_binary()
    if not adb_bin:
        return False
    serials = _detect_online_adb_serials()
    if not serials:
        return False
    with contextlib.suppress(Exception):
        cp = subprocess.run(
            [adb_bin, "-s", serials[0], "shell", "echo ok"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return cp.returncode == 0 and "ok" in (cp.stdout or "")
    return False


async def _recover_ldplayer_if_needed(
    ensure_fn: Any,
    proxy_model: Any,
    log_fn: Callable[[str, str], None],
    *,
    force: bool = False,
) -> bool:
    """Tự động mở lại tab LDPlayer tối ưu nhất nếu tab bị treo, mất kết nối hoặc crash."""
    import subprocess

    if not force and _is_emulator_responsive():
        return False
    log_fn("⚠️ Phát hiện tab LDPlayer bị treo/crash -> Đang đóng tab lỗi và mở lại tab tối ưu nhất...", "WARNING")
    ldc = _find_ldconsole_binary()
    if ldc:
        with contextlib.suppress(Exception):
            subprocess.run(
                [ldc, "quitall"],
                capture_output=True,
                text=True,
                timeout=12,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        await asyncio.sleep(2.0)
    _optimize_ldplayer_configs_before_launch()
    ready_serial = await ensure_fn(
        proxy=proxy_model,
        target_serial=None,
        auto_launch=True,
        timeout=150,
    )
    _optimize_emulator_runtime(ready_serial)
    log_fn(f"✅ Đã mở lại tab LDPlayer tối ưu ({ready_serial}) thành công!", "SUCCESS")
    return True


# ==============================================================================
# 4. BƯỚC 1: TẠO GMAIL MỚI -> CÀY FULL QUẢNG CÁO -> LƯU KHO (KHÔNG MUA ALBUM)
# ==============================================================================
async def run_create_and_farm_full_ads_pipeline(
    *,
    api_key: str,
    mail_provider_name: str,
    mail_api_key: str,
    target_new_accounts: int,
    ld_limit: int = 1,
    proxy_list: list[str] | None = None,
    drain_existing_ready_pool: bool = False,
    selected_emails: list[str] | None = None,
    warmup_bot_id: str = "C20041431",
    log_fn: Callable[[str, str], None],
    progress_fn: Callable[[int, int], None],
    stat_fn: Callable[[int, int], None],
    is_stopped_fn: Callable[[], bool],
    account_update_fn: Callable[[dict[str, Any]], None] | None = None,
) -> tuple[int, int]:
    """
    Tạo tài khoản Gmail mới, lưu ngay vào Kho Pool D1 + Vault local, chạy kịch trần toàn bộ
    số quảng cáo AdMob còn lại trong ngày để gom full kẹo vào ví, rồi lưu lại và tạo acc kế tiếp.
    TUYỆT ĐỐI KHÔNG MUA ALBUM ở bước này.
    """
    from core.android.admob_broker import CentralAdMobBroker
    from core.api.cloud_client import CloudJobClient
    from core.captcha.broker import CaptchaBroker
    from core.captcha.client import CaptchaClient
    from core.config.constants import MIRAIMIND_WORKER_URL
    from core.device_identity import get_device_id
    from core.platforms.miraimind.admob import (
        MIRAIMIND_DEFAULT_AD_UNIT_ID,
        ensure_miraimind_admob_ready,
        watch_miraimind_ad,
    )
    from core.platforms.miraimind.fetcher import (
        AuthenticatedSessionState,
        DeviceProfile,
        MiraimindFetcher,
        ProxyModel,
    )
    from core.platforms.miraimind.runners.album_topup_job_runner import _read_wallet
    from core.platforms.miraimind.runners.invitation_job_runner import (
        AccountTaskInput,
        _create_mail_address,
        _release_mail_address,
        setup_new_account,
    )

    def _emit_acc(payload: dict[str, Any]) -> None:
        if account_update_fn is not None:
            with contextlib.suppress(Exception):
                account_update_fn(payload)

    eff_ld = max(1, min(int(ld_limit), 10))
    proxies = [p.strip() for p in (proxy_list or []) if p and p.strip()]
    dead_proxies: set[str] = set()
    selected_set = {e.strip().lower() for e in (selected_emails or []) if e and e.strip()}

    def _pick_proxy(idx: int) -> ProxyModel | None:
        live = [p for p in proxies if p not in dead_proxies]
        if not live:
            return None
        raw = live[(idx - 1) % len(live)]
        with contextlib.suppress(Exception):
            return ProxyModel.from_string(raw)
        return None

    dev_id = get_device_id()
    cloud = CloudJobClient(base_url=MIRAIMIND_WORKER_URL, api_key=api_key, device_id=dev_id)

    mail_provider = None
    if target_new_accounts > 0:
        try:
            mail_provider = create_configured_mail_provider(mail_provider_name, mail_api_key)
        except Exception as exc:
            log_fn(f"❌ Không khởi tạo được Mail Provider ({mail_provider_name}): {exc}", "ERROR")
            await cloud.stop()
            return 0, 0

    online_serials = _detect_online_adb_serials()
    preferred_serial = online_serials[0] if online_serials else None
    if preferred_serial:
        log_fn(
            f"🔍 Phát hiện LDPlayer đang bật sẵn ({preferred_serial}) -> Đang gắn trực tiếp Frida AdMob...",
            "INFO",
        )
    else:
        log_fn(
            f"🔍 Đang khởi động giả lập LDPlayer + Frida AdMob (Số máy song song: {eff_ld})...",
            "INFO",
        )
    try:
        if preferred_serial is None:
            _optimize_ldplayer_configs_before_launch()
        first_proxy = _pick_proxy(1)
        ready_serial = await ensure_miraimind_admob_ready(
            proxy=first_proxy,
            target_serial=preferred_serial,
            auto_launch=(preferred_serial is None),
            timeout=90 if preferred_serial else 150,
        )
        _optimize_emulator_runtime(ready_serial)
        log_fn(f"✅ Môi trường LDPlayer ({ready_serial}) + Frida AdMob login-free đã sẵn sàng!", "SUCCESS")
    except Exception as admob_exc:
        log_fn(f"❌ Khởi tạo môi trường LDPlayer AdMob thất bại: {admob_exc}", "ERROR")
        if mail_provider is not None:
            for close_fn in ("close", "stop"):
                if hasattr(mail_provider, close_fn):
                    with contextlib.suppress(Exception):
                        res_c = getattr(mail_provider, close_fn)()
                        if asyncio.iscoroutine(res_c):
                            await res_c
        await cloud.stop()
        return 0, 0

    captcha_broker = None
    captcha_client = None
    pump_task: asyncio.Task[Any] | None = None
    job_id = f"onyx_farm_{uuid.uuid4().hex[:8]}"

    if target_new_accounts > 0:
        ms = load_mail_settings()
        cap_prov = str(ms.get("captcha_provider") or "geetest_nine")
        req_q: queue.Queue[Any] = queue.Queue()
        rep_q: queue.Queue[Any] = queue.Queue()
        captcha_broker = CaptchaBroker(
            request_queue=req_q,
            max_workers=max(eff_ld, 2),
            headless=True,
            captcha_provider=cap_prov,
        )
        try:
            log_fn(f"🧩 Đang khởi động trình giải Geetest Captcha tự động ({cap_prov})...", "INFO")
            await asyncio.to_thread(captcha_broker.start, 60.0)
            captcha_broker.register_job(job_id, rep_q)
            captcha_client = CaptchaClient(request_queue=req_q, reply_queue=rep_q, job_id=job_id)
            pump_task = asyncio.create_task(captcha_client.response_pump())
        except Exception as cap_exc:
            log_fn(f"❌ Không mở được trình giải Captcha: {cap_exc}", "ERROR")
            with contextlib.suppress(Exception):
                captcha_broker.stop()
            await cloud.stop()
            return 0, 0

    slot_queue: asyncio.Queue[int] = asyncio.Queue()
    for s_i in range(eff_ld):
        slot_queue.put_nowait(s_i)

    success_count = 0
    fail_count = 0
    attempt_seq = 0
    max_attempts = max(target_new_accounts * 3, target_new_accounts + 4)
    state_lock = asyncio.Lock()

    async def _farm_full_ads_on_fetcher(
        fetcher: MiraimindFetcher,
        email: str,
        pool_acc_id: str | None,
        proxy_model: ProxyModel | None,
        initial_ads_watched: int = 0,
        purchased_pids: list[str] | None = None,
    ) -> tuple[int, int, int, bool]:
        """Cày sạch toàn bộ số lượt quảng cáo còn lại trong ngày trên 1 tài khoản (KHÔNG mua album)."""
        session_json, reg_uid, chat_uid, acc_country, acc_tz = _serialize_fetcher_session(fetcher)
        spendable_now, _ = await _read_wallet(fetcher, None)
        wallet_val = int(spendable_now or 0)
        ads_watched = int(initial_ads_watched or 0)
        kept_pids = list(purchased_pids or [])

        with contextlib.suppress(Exception):
            await fetcher.seed_chat_engagement(warmup_bot_id, timeout=12.0)

        try:
            raw_ad_info = await fetcher.get_ad_bonus_info()
            parsed = _parse_ad_bonus_dict(raw_ad_info)
            is_eligible = parsed["is_eligible"]
            show_type = parsed["show_type"]
            reward_per_ad = parsed["reward_per_ad"]
            max_daily_ads = parsed["total_count"]
            server_watched = parsed["watch_count"]
            ads_watched = max(ads_watched, server_watched)
            eff_ad_unit = parsed["ad_unit_id"] or MIRAIMIND_DEFAULT_AD_UNIT_ID
        except Exception as bonus_exc:
            log_fn(f"  ⚠️ [{email}] Không đọc được thông tin cổng AdMob ({bonus_exc}), giữ acc trong Kho.", "WARNING")
            return wallet_val, ads_watched, 15, False

        if not is_eligible or show_type == 0:
            log_fn(
                f"  ⚠️ [{email}] Cổng QC hiện đang đóng (showType={show_type}) -> Đã lưu an toàn vào Kho (Ví: {wallet_val} kẹo) để mang sang Bước 2 Nuôi Chat mở cổng!",
                "WARNING",
            )
            rec_saved = upsert_vault_record(
                email,
                {
                    "account_id": pool_acc_id or reg_uid,
                    "uid": reg_uid,
                    "chat_user_id": chat_uid,
                    "session_state": session_json,
                    "wallet_candies": wallet_val,
                    "daily_ads_watched": ads_watched,
                    "max_daily_ads": max_daily_ads,
                    "reward_per_ad": reward_per_ad,
                    "purchased_album_ids": kept_pids,
                    "country": acc_country,
                    "timezone": acc_tz,
                    "live_status": "Cổng QC đóng (cần nuôi)",
                },
            )
            _emit_acc(rec_saved)
            return wallet_val, ads_watched, max_daily_ads, False

        remaining = max(0, max_daily_ads - ads_watched)
        if remaining <= 0:
            log_fn(f"  ℹ️ [{email}] Đã hết sạch lượt xem QC hôm nay ({ads_watched}/{max_daily_ads}) | Ví: {wallet_val} kẹo.", "INFO")
            return wallet_val, ads_watched, max_daily_ads, True

        slot_idx = await slot_queue.get()
        seen_rids: set[str] = set()
        consecutive_fails = 0
        try:
            log_fn(
                f"  🎬 [{email}] Cổng QC MỞ (showType={show_type}, +{reward_per_ad} kẹo/video) -> Bắt đầu cày FULL {remaining} video còn lại trên Slot #{slot_idx} (Ví đầu: {wallet_val} kẹo)...",
                "INFO",
            )
            while ads_watched < max_daily_ads and not is_stopped_fn():
                _emit_acc(
                    upsert_vault_record(
                        email,
                        {
                            "account_id": pool_acc_id or reg_uid,
                            "uid": reg_uid,
                            "wallet_candies": wallet_val,
                            "daily_ads_watched": ads_watched,
                            "max_daily_ads": max_daily_ads,
                            "live_status": f"🎬 Đang cày QC ({ads_watched}/{max_daily_ads})...",
                        },
                    )
                )
                try:
                    ad_res = await watch_miraimind_ad(
                        fetcher,
                        slot_idx,
                        proxy=proxy_model,
                        ad_unit_id=eff_ad_unit,
                        timeout=65,
                    )
                except Exception as ad_exc:
                    ad_res = type("_AdCrashRes", (), {"success": False, "response_id": "", "candies_credited": 0, "error_message": str(ad_exc)})()
                    await _recover_ldplayer_if_needed(ensure_miraimind_admob_ready, proxy_model, log_fn, force=False)
                rid = str(getattr(ad_res, "response_id", "") or "").strip()
                if rid and rid in seen_rids:
                    await asyncio.sleep(2.0)
                    continue
                if rid:
                    seen_rids.add(rid)

                candies_from_driver = int(getattr(ad_res, "candies_credited", 0) or 0)
                if candies_from_driver <= 0 and rid:
                    with contextlib.suppress(Exception):
                        claimed = await fetcher.claim_ad_watch_result(rid, ad_unit_id=eff_ad_unit, max_polls=5, poll_interval=2.0)
                        candies_from_driver = max(candies_from_driver, int(claimed or 0))

                new_spendable, _ = await _read_wallet(fetcher, None)
                credited = bool(getattr(ad_res, "success", False)) and (candies_from_driver > 0 or (new_spendable is not None and new_spendable > wallet_val))
                if new_spendable is not None and new_spendable > wallet_val:
                    credited = True

                if credited:
                    consecutive_fails = 0
                    ads_watched += 1
                    if new_spendable is not None and new_spendable >= wallet_val:
                        wallet_val = int(new_spendable)
                    else:
                        wallet_val += candies_from_driver if candies_from_driver > 0 else reward_per_ad

                    # Đồng bộ lại watch_count từ server nếu có
                    with contextlib.suppress(Exception):
                        chk = _parse_ad_bonus_dict(await fetcher.get_ad_bonus_info())
                        ads_watched = max(ads_watched, chk["watch_count"])
                        max_daily_ads = chk["total_count"]

                    log_fn(
                        f"    🍬 [{email}] Đã xem video {ads_watched}/{max_daily_ads} -> Ví tích lũy: {wallet_val} kẹo",
                        "SUCCESS",
                    )
                    today_loc, reset_cd = get_local_date_and_countdown(acc_tz, acc_country)
                    rec_upd = upsert_vault_record(
                        email,
                        {
                            "account_id": pool_acc_id or reg_uid,
                            "uid": reg_uid,
                            "chat_user_id": chat_uid,
                            "session_state": session_json,
                            "wallet_candies": wallet_val,
                            "daily_ads_watched": ads_watched,
                            "max_daily_ads": max_daily_ads,
                            "reward_per_ad": reward_per_ad,
                            "purchased_album_ids": kept_pids,
                            "country": acc_country,
                            "timezone": acc_tz,
                            "reset_countdown": reset_cd,
                            "last_watch_date_local": today_loc,
                            "live_status": f"🍬 Đã cày {ads_watched}/{max_daily_ads} QC ({wallet_val} kon | +{reward_per_ad}/QC)",
                        },
                    )
                    _emit_acc(rec_upd)
                    if SYNC_TTMTOOL_CLOUD_POOL and pool_acc_id:
                        with contextlib.suppress(Exception):
                            await cloud.heartbeat_ad_pool_account(
                                account_id=pool_acc_id,
                                platform="miraimind",
                                wallet_candies=wallet_val,
                                daily_ads_watched=ads_watched,
                                purchased_album_ids=kept_pids,
                                country=acc_country,
                                timezone=acc_tz,
                                reward_per_ad=reward_per_ad,
                                max_daily_ads=max_daily_ads,
                            )
                    if ads_watched < max_daily_ads and not is_stopped_fn():
                        await asyncio.sleep(random.uniform(1.5, 3.0))
                else:
                    consecutive_fails += 1
                    err_desc = str(getattr(ad_res, "error_message", "") or "Không nhận được thưởng")
                    log_fn(
                        f"    ⏳ [{email}] Video lỗi/chưa cộng thưởng (lần liên tiếp {consecutive_fails}/6): {err_desc}",
                        "WARNING",
                    )
                    err_low = err_desc.lower()
                    if consecutive_fails >= 2 and any(k in err_low for k in ("frida", "adb", "device", "offline", "disconnect", "crash", "died", "not found", "timeout")):
                        with contextlib.suppress(Exception):
                            await _recover_ldplayer_if_needed(ensure_miraimind_admob_ready, proxy_model, log_fn, force=not _is_emulator_responsive())
                    if consecutive_fails >= 6:
                        log_fn(
                            f"    🛑 [{email}] Tạm dừng cày tiếp trên acc này sau 6 lần lỗi liên tiếp (giữ nguyên {wallet_val} kẹo đã cày).",
                            "WARNING",
                        )
                        break
                    with contextlib.suppress(Exception):
                        recheck = _parse_ad_bonus_dict(await fetcher.get_ad_bonus_info())
                        if not recheck["is_eligible"] or recheck["show_type"] == 0 or recheck["watch_count"] >= recheck["total_count"]:
                            ads_watched = max(ads_watched, recheck["watch_count"])
                            log_fn(f"    ℹ️ [{email}] Hết lượt / đóng cổng QC ({ads_watched}/{recheck['total_count']}); lưu {wallet_val} kẹo vào Kho.", "INFO")
                            break
                    await asyncio.sleep(random.uniform(3.0, 5.5))
        finally:
            with contextlib.suppress(Exception):
                broker = CentralAdMobBroker.get_instance()
                clean_uid = reg_uid.replace("user_", "")
                broker.release_genuine_account(clean_uid)
            slot_queue.put_nowait(slot_idx)

        return wallet_val, ads_watched, max_daily_ads, True

    try:
        # Tùy chọn: Vét nốt lượt quảng cáo còn lại của các acc còn lượt trong Kho Riêng trước khi tạo mới
        if drain_existing_ready_pool and not is_stopped_fn():
            vault_rows, _ = get_private_vault_accounts()
            ready_locals = [
                r for r in vault_rows
                if r.get("has_local_session") and int(r.get("remaining_ads_today") or 0) > 0
                and (not selected_set or str(r.get("email") or "").lower() in selected_set)
            ]
            if ready_locals:
                log_fn(f"♻️ Phát hiện {len(ready_locals)} acc trong Kho Riêng còn lượt xem QC hôm nay -> Vét full...", "INFO")
            vault_map = load_vault_records()
            for r_idx, r_acc in enumerate(ready_locals, start=1):
                if is_stopped_fn():
                    break
                r_email = str(r_acc.get("email") or f"Acc#{r_idx}")
                r_rec_full = vault_map.get(r_email.lower()) or {}
                r_sess = r_rec_full.get("session_state")
                r_id = r_acc.get("account_id") or r_acc.get("uid")
                r_watched = int(r_acc.get("daily_ads_watched") or 0)
                r_pids = list(r_acc.get("purchased_album_ids") or [])
                if not r_sess:
                    continue
                r_fetcher = None
                try:
                    sdata = r_sess if isinstance(r_sess, dict) else json.loads(r_sess)
                    dev = DeviceProfile.model_validate(sdata["device"])
                    st = AuthenticatedSessionState(
                        device=dev,
                        session_crypto_key=sdata.get("session_crypto_key"),
                        common_ext_local_time=sdata.get("common_ext_local_time"),
                    )
                    p_mod = _pick_proxy(r_idx)
                    r_fetcher = MiraimindFetcher(device=dev, cloud_client=cloud, proxy=p_mod)
                    r_fetcher.restore_authenticated_session(st)
                    w_coins, w_ads, w_max, _ = await _farm_full_ads_on_fetcher(
                        r_fetcher, r_email, str(r_id) if r_id else None, p_mod, r_watched, r_pids
                    )
                    _emit_acc(
                        upsert_vault_record(
                            r_email,
                            {
                                "wallet_candies": w_coins,
                                "daily_ads_watched": w_ads,
                                "max_daily_ads": w_max,
                                "live_status": "Full QC (Chờ nuôi)" if w_ads >= w_max else "Sẵn sàng",
                            },
                        )
                    )
                    log_fn(f"  ✅ Đã vét xong acc Kho Riêng {r_email}: Ví={w_coins} kon, Ads={w_ads}/{w_max}!", "SUCCESS")
                except Exception as rexc:
                    log_fn(f"  ⚠️ Lỗi khi vét acc Kho Riêng {r_email}: {rexc}", "WARNING")
                finally:
                    if r_fetcher is not None:
                        with contextlib.suppress(Exception):
                            await r_fetcher.stop()

        # Vòng lặp chính: Tạo Gmail mới -> Lưu Kho -> Cày Full Quảng Cáo -> Lưu Kho -> Lặp lại
        async def _worker_loop(worker_no: int) -> None:
            nonlocal success_count, fail_count, attempt_seq
            while not is_stopped_fn() and target_new_accounts > 0:
                async with state_lock:
                    if success_count >= target_new_accounts or attempt_seq >= max_attempts:
                        return
                    attempt_seq += 1
                    cur_attempt = attempt_seq

                proxy_model = _pick_proxy(cur_attempt)
                email_addr = ""
                fetcher: MiraimindFetcher | None = None
                pool_acc_id: str | None = None

                try:
                    log_fn(
                        f"🌱 [Lượt #{cur_attempt} | Đạt {success_count}/{target_new_accounts}] Đang mua Gmail mới từ {mail_provider_name}...",
                        "INFO",
                    )
                    email_addr = await _create_mail_address(mail_provider, proxy_model)
                    log_fn(f"  📧 Đã cấp hộp thư: {email_addr} -> Đang đăng ký MiraiMind & giải Geetest...", "INFO")
                    _emit_acc(
                        {
                            "email": email_addr,
                            "uid": "...",
                            "wallet_candies": 0,
                            "daily_ads_watched": 0,
                            "max_daily_ads": 15,
                            "warmed_up": False,
                            "purchased_count": 0,
                            "status": "🔑 Đang giải Captcha & OTP...",
                        }
                    )

                    dev = DeviceProfile()
                    fetcher = MiraimindFetcher(device=dev, cloud_client=cloud, proxy=proxy_model)
                    geo_cc = None
                    with contextlib.suppress(Exception):
                        geo_cc = await fetcher.localize_device_from_geo(timeout=8.0)
                    if not geo_cc:
                        d_cc, d_tz, _ = await detect_geo_for_proxy(proxy_model, timeout=6.0)
                        if d_cc:
                            fetcher.device.country = d_cc
                            fetcher.device.area = d_cc
                            if d_tz:
                                fetcher.device.timezone = d_tz
                    log_fn(
                        f"  🌍 [{email_addr}] Nhận diện GeoIP: Nước={fetcher.device.country} | Múi giờ={fetcher.device.timezone} (Tự reset 00:00 giờ {fetcher.device.country})",
                        "INFO",
                    )

                    task_in = AccountTaskInput(
                        email=email_addr,
                        proxy=proxy_model,
                        task_id=f"farm_{cur_attempt}_{uuid.uuid4().hex[:6]}",
                    )

                    def _log_bridge(ev: Any) -> None:
                        msg = getattr(ev, "message", "")
                        if msg:
                            log_fn(f"    [{email_addr}] {msg}", "INFO")

                    await setup_new_account(
                        fetcher,
                        task_in,
                        get_email_code_fn=lambda: mail_provider.get_email_code(email_addr),
                        job_id=job_id,
                        log_sink=_log_bridge,
                        captcha_solver=captcha_client.solve if captcha_client else None,
                    )

                    with contextlib.suppress(Exception):
                        await fetcher.get_guest_register_award_raw(timeout=10.0)

                    init_spendable, _ = await _read_wallet(fetcher, None)
                    wallet_init = int(init_spendable or 0)
                    session_json, reg_uid, chat_uid, acc_country, acc_tz = _serialize_fetcher_session(fetcher)

                    # LƯU VÀO KHO GMAIL RIÊNG CỦA ONYXBOTCHAT (Độc lập với TTMTool)
                    pool_acc_id = reg_uid or chat_uid
                    if SYNC_TTMTOOL_CLOUD_POOL:
                        save_res = await cloud.save_ad_pool_accounts(
                            accounts=[
                                {
                                    "email": email_addr,
                                    "uid": reg_uid,
                                    "chat_user_id": chat_uid,
                                    "session_state": session_json,
                                    "wallet_candies": wallet_init,
                                    "daily_ads_watched": 0,
                                    "country": acc_country,
                                    "timezone": acc_tz,
                                    "reward_per_ad": 3,
                                    "max_daily_ads": 15,
                                }
                            ],
                            platform="miraimind",
                            lease_immediately=True,
                        )
                        pool_acc_id = await _resolve_pool_account_id(cloud, save_res, email_addr, fallback_uid=reg_uid)
                    today_loc, reset_cd = get_local_date_and_countdown(acc_tz, acc_country)
                    rec_init = upsert_vault_record(
                        email_addr,
                        {
                            "account_id": pool_acc_id,
                            "uid": reg_uid,
                            "chat_user_id": chat_uid,
                            "session_state": session_json,
                            "wallet_candies": wallet_init,
                            "daily_ads_watched": 0,
                            "max_daily_ads": 15,
                            "reward_per_ad": 3,
                            "purchased_album_ids": [],
                            "warmed_up": False,
                            "country": acc_country,
                            "timezone": acc_tz,
                            "reset_countdown": reset_cd,
                            "last_watch_date_local": today_loc,
                            "live_status": f"💾 Đã lưu Kho ({acc_country} | Reset 00h: còn {reset_cd})",
                        },
                    )
                    _emit_acc(rec_init)
                    log_fn(
                        f"  💾 Đã lưu ngay Gmail mới {email_addr} (UID: {chat_uid}, Ví đầu: {wallet_init} kẹo) vào Kho Pool!",
                        "SUCCESS",
                    )

                    # Cày sạch toàn bộ số quảng cáo trong ngày (KHÔNG mua album)
                    final_wallet, final_ads, final_max_ads, _ = await _farm_full_ads_on_fetcher(
                        fetcher,
                        email_addr,
                        pool_acc_id,
                        proxy_model,
                        initial_ads_watched=0,
                        purchased_pids=[],
                    )

                    # Nhả khóa và lưu chốt số dư cuối cùng lên Cloud Pool D1
                    if SYNC_TTMTOOL_CLOUD_POOL and pool_acc_id:
                        with contextlib.suppress(Exception):
                            await cloud.release_ad_pool_account(
                                account_id=pool_acc_id,
                                platform="miraimind",
                                success=True,
                                wallet_candies=final_wallet,
                                daily_ads_watched=final_ads,
                                max_daily_ads=final_max_ads,
                                purchased_album_ids=[],
                                country=acc_country,
                                timezone=acc_tz,
                                is_banned=False,
                            )
                    done_status = "✅ Đã cày Full QC (Chờ nuôi)" if final_ads >= final_max_ads else f"Đã lưu Kho ({final_ads}/{final_max_ads} QC)"
                    rec_done = upsert_vault_record(
                        email_addr,
                        {
                            "account_id": pool_acc_id,
                            "wallet_candies": final_wallet,
                            "daily_ads_watched": final_ads,
                            "max_daily_ads": final_max_ads,
                            "live_status": done_status,
                        },
                    )
                    _emit_acc(rec_done)

                    async with state_lock:
                        success_count += 1
                        progress_fn(success_count, target_new_accounts)
                        stat_fn(success_count, fail_count)

                    log_fn(
                        f"  🎉 [HOÀN TẤT ACC #{success_count}/{target_new_accounts}] {email_addr} -> Đã cày {final_ads}/{final_max_ads} video | Ví tích trữ: {final_wallet} kẹo (CHƯA MUA ALBUM)!",
                        "SUCCESS",
                    )

                except Exception as acc_exc:
                    async with state_lock:
                        fail_count += 1
                        stat_fn(success_count, fail_count)
                    log_fn(f"  ❌ Lỗi ở lượt tạo/cày #{cur_attempt} ({email_addr or 'chưa có mail'}): {acc_exc}", "ERROR")
                    if SYNC_TTMTOOL_CLOUD_POOL and pool_acc_id:
                        with contextlib.suppress(Exception):
                            await cloud.release_ad_pool_account(
                                account_id=pool_acc_id,
                                platform="miraimind",
                                success=False,
                                is_banned=False,
                            )
                finally:
                    if email_addr and mail_provider is not None:
                        with contextlib.suppress(Exception):
                            await _release_mail_address(mail_provider, email_addr)
                    if fetcher is not None:
                        with contextlib.suppress(Exception):
                            await fetcher.stop()

        if target_new_accounts > 0:
            workers = [_worker_loop(i) for i in range(eff_ld)]
            await asyncio.gather(*workers, return_exceptions=True)

    finally:
        if pump_task is not None:
            pump_task.cancel()
        if captcha_broker is not None:
            with contextlib.suppress(Exception):
                captcha_broker.unregister_job(job_id)
                captcha_broker.stop()
        if mail_provider is not None:
            for close_fn in ("close", "stop"):
                if hasattr(mail_provider, close_fn):
                    with contextlib.suppress(Exception):
                        res_c = getattr(mail_provider, close_fn)()
                        if asyncio.iscoroutine(res_c):
                            await res_c
        await cloud.stop()

    return success_count, fail_count


# ==============================================================================
# 5. THU THẬP ACC CHO BƯỚC 2 (BAO GỒM CẢ ACC VỪA CÀY FULL QC & ACC ĐƯỢC CHỌN)
# ==============================================================================
async def collect_pool_accounts_for_warmup(
    cloud: Any,
    limit: int,
    selected_emails: list[str] | None = None,
) -> list[dict[str, Any]]:
    """
    Lấy danh sách tài khoản cần nuôi chat:
      - Nếu có selected_emails: ưu tiên lấy chính xác những email người dùng tích chọn trong bảng.
      - Nếu không: kết hợp thuê từ Cloud Pool D1 + các acc vừa cày Full QC trong Vault local.
    """
    vault = load_vault_records()
    selected_set = {e.strip().lower() for e in (selected_emails or []) if e and e.strip()}
    eff_limit = len(selected_set) if selected_set else max(1, limit)

    collected: list[dict[str, Any]] = []
    seen_emails: set[str] = set()

    # 1. Nếu chọn đích danh và đã có sẵn session trong Vault local -> lấy luôn không sợ bị vướng cooldown
    if selected_set:
        for em_low in selected_set:
            v_rec = vault.get(em_low)
            if v_rec and v_rec.get("session_state"):
                cp = dict(v_rec)
                cp["_leased_from_cloud"] = False
                collected.append(cp)
                seen_emails.add(em_low)

    # 2. Chỉ thuê từ Cloud Pool TTMTool nếu bật SYNC_TTMTOOL_CLOUD_POOL
    if SYNC_TTMTOOL_CLOUD_POOL and len(collected) < eff_limit:
        ask_limit = 100 if selected_set else eff_limit
        with contextlib.suppress(Exception):
            leases = await cloud.lease_ad_pool_accounts(platform="miraimind", limit=ask_limit, min_candies_needed=0)
            for acc in leases or []:
                em = str(acc.get("email") or "").strip().lower()
                acc_id = acc.get("account_id") or acc.get("id")
                if selected_set and em not in selected_set:
                    if acc_id:
                        with contextlib.suppress(Exception):
                            await cloud.release_ad_pool_account(account_id=str(acc_id), platform="miraimind")
                    continue
                if em and em not in seen_emails and len(collected) < eff_limit:
                    seen_emails.add(em)
                    acc["_leased_from_cloud"] = True
                    collected.append(acc)
                elif acc_id:
                    with contextlib.suppress(Exception):
                        await cloud.release_ad_pool_account(account_id=str(acc_id), platform="miraimind")

    # 3. Nếu không chọn đích danh và chưa đủ eff_limit, bổ sung các acc trong Vault local (ưu tiên acc chưa nuôi)
    if not selected_set and len(collected) < eff_limit:
        unwarmed_local = [r for r in vault.values() if r.get("session_state") and not r.get("warmed_up")]
        warmed_local = [r for r in vault.values() if r.get("session_state") and r.get("warmed_up")]
        for candidate in [*unwarmed_local, *warmed_local]:
            if len(collected) >= eff_limit:
                break
            em = str(candidate.get("email") or "").strip().lower()
            if em and em not in seen_emails:
                seen_emails.add(em)
                rec_copy = dict(candidate)
                rec_copy["_leased_from_cloud"] = False
                collected.append(rec_copy)

    return collected[:eff_limit]


# ==============================================================================
# 6. BƯỚC 3: MUA ALBUM HOẶC MỞ KHÓA CHAT CHAR (bot_unlock) TỪ KHO ĐÃ NUÔI
# ==============================================================================
_BOT_PRICING_MEM_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


async def inspect_target_bot_pricing(bot_id: str, api_key: str = "ADMIN_HAI_DANG", force_refresh: bool = False) -> dict[str, Any]:
    """
    Bóc tách thông tin char từ MiraiMind:
      - Tên char (botName)
      - Giá mở khóa Chat Char nếu là Paid Bot (paid=1, price=N kon)
      - Danh sách Album trả phí (unlockType=konpeito / price > 0) và số kon từng album.
    """
    from core.api.cloud_client import CloudJobClient
    from core.config.constants import MIRAIMIND_WORKER_URL
    from core.device_identity import get_device_id
    from core.platforms.miraimind.album_topup import iter_dicts, price_as_string
    from core.platforms.miraimind.fetcher import (
        AuthenticatedSessionState,
        DeviceProfile,
        MiraimindFetcher,
    )
    from core.platforms.miraimind.runners.album_topup_job_runner import AlbumPidResolver

    clean_bot_id = str(bot_id or "").strip().upper()
    if not force_refresh and clean_bot_id in _BOT_PRICING_MEM_CACHE:
        cached_ts, cached_val = _BOT_PRICING_MEM_CACHE[clean_bot_id]
        if (time.time() - cached_ts) < 600 and cached_val.get("ok"):
            return dict(cached_val)

    vault = load_vault_records()
    cloud = CloudJobClient(base_url=MIRAIMIND_WORKER_URL, api_key=api_key, device_id=get_device_id())

    fetcher: MiraimindFetcher | None = None
    try:
        any_saved = next((r for r in vault.values() if r.get("session_state")), None)
        if any_saved:
            sdata = json.loads(any_saved["session_state"]) if isinstance(any_saved["session_state"], str) else any_saved["session_state"]
            dev = DeviceProfile.model_validate(sdata["device"])
            fetcher = MiraimindFetcher(device=dev, cloud_client=cloud, proxy=None)
            fetcher.restore_authenticated_session(
                AuthenticatedSessionState(
                    device=dev,
                    session_crypto_key=sdata.get("session_crypto_key"),
                    common_ext_local_time=sdata.get("common_ext_local_time"),
                )
            )
        else:
            dev = DeviceProfile()
            fetcher = MiraimindFetcher(device=dev, cloud_client=cloud, proxy=None)
            res_login = await fetcher.login_guest()
            ldata = res_login.get("data", {}) if isinstance(res_login, dict) else getattr(res_login, "data", {})
            if hasattr(ldata, "model_dump"):
                ldata = ldata.model_dump()
            if isinstance(ldata, dict):
                uid = ldata.get("chatUserId") or ldata.get("uid") or ""
                sid = ldata.get("sessionId") or ldata.get("imToken") or ""
                dev.chat_user_id = uid
                dev.uid = uid
                dev.session_id = sid
                fetcher.chat_user_id = uid
                fetcher.session_id = sid

        bot_name = clean_bot_id
        chat_paid = False
        chat_unlock_price = 0
        with contextlib.suppress(Exception):
            binfo = await fetcher.get_bot_info(clean_bot_id)
            bdata = binfo.get("data", {}) if isinstance(binfo, dict) else {}
            if isinstance(bdata, dict):
                bot_name = str(bdata.get("botName") or clean_bot_id)
                chat_paid = bool(bdata.get("paid"))
                chat_unlock_price = int(bdata.get("price") or 0)

        paid_albums: list[dict[str, Any]] = []
        seen_pids: set[str] = set()
        with contextlib.suppress(Exception):
            resolver = AlbumPidResolver(bot_id=clean_bot_id, album_price=180, reuse_across_accounts=True)
            raw_albums = await resolver._get_albums_raw(fetcher)
            for node in iter_dicts(raw_albums):
                pid = str(node.get("albumPid") or node.get("pid") or "").strip()
                p_str = price_as_string(node.get("price"))
                p_val = int(float(p_str)) if p_str and p_str.replace(".", "", 1).isdigit() else 0
                if pid and p_val > 0 and pid not in seen_pids:
                    seen_pids.add(pid)
                    paid_albums.append({"albumPid": pid, "price": p_val})

        album_prices = sorted({int(a["price"]) for a in paid_albums})
        primary_album_price = int(paid_albums[0]["price"]) if paid_albums else 0

        if paid_albums and not (chat_paid and chat_unlock_price > 0):
            rec_option = "album"
            rec_price = primary_album_price
        elif chat_paid and chat_unlock_price > 0 and not paid_albums:
            rec_option = "bot_unlock"
            rec_price = chat_unlock_price
        elif paid_albums:
            rec_option = "album"
            rec_price = primary_album_price
        elif chat_unlock_price > 0:
            rec_option = "bot_unlock"
            rec_price = chat_unlock_price
        else:
            rec_option = "album"
            rec_price = 180

        res_pricing = {
            "ok": True,
            "bot_id": clean_bot_id,
            "bot_name": bot_name,
            "chat_paid": chat_paid,
            "chat_unlock_price": chat_unlock_price,
            "album_count": len(paid_albums),
            "album_prices": album_prices,
            "primary_album_price": primary_album_price,
            "albums": paid_albums,
            "recommended_option": rec_option,
            "recommended_price": rec_price,
        }
        _BOT_PRICING_MEM_CACHE[clean_bot_id] = (time.time(), res_pricing)
        return dict(res_pricing)
    finally:
        if fetcher is not None:
            with contextlib.suppress(Exception):
                await fetcher.stop()
        await cloud.stop()


async def _unlock_paid_bot_with_polling(
    fetcher: Any,
    *,
    bot_id: str,
    source: str = "single_bot_chat",
    max_polls: int = 8,
) -> dict[str, Any]:
    """Mở khóa Char thu phí (creator/unlockBot) theo đúng luồng polling busTradeNo của MiraiMind."""
    bus_trade_no = ""
    last_resp: dict[str, Any] = {}
    url = "https://api.miraimind.ai/miraimind-server/api/app/creator/unlockBot"
    for attempt in range(max_polls):
        resp = await fetcher._authenticated_post(
            url,
            {"botId": bot_id, "source": source, "busTradeNo": bus_trade_no},
            timeout=30.0,
        )
        if isinstance(resp, dict):
            last_resp = resp
        ec = resp.get("ec", -1) if isinstance(resp, dict) else -1
        if ec != 0:
            return last_resp
        data = resp.get("data") or {}
        st = data.get("status") if isinstance(data, dict) else None
        if st == 2:
            return last_resp
        if st == 1:
            bus_trade_no = str(data.get("busTradeNo") or bus_trade_no)
            if attempt + 1 < max_polls:
                await asyncio.sleep(3.0)
                continue
        return last_resp
    return last_resp


DEFAULT_WARMUP_BOT_ID = "C20041431"
DEFAULT_WARMUP_MESSAGES = [
    "Chào bạn nhé! Hôm nay của bạn thế nào?",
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
    "Cứ giữ nụ cười và năng lượng tích cực này nhé bạn!",
]


async def resolve_warmup_bot_for_target(
    target_bot_id: str,
    fetcher: Any = None,
    default_bot_id: str = DEFAULT_WARMUP_BOT_ID,
) -> tuple[str, bool, int, str]:
    """
    Quy tắc chọn Char để chat nuôi:
      - Nếu target_bot_id cho chat MIỄN PHÍ (paid == 0 và price == 0) -> chat trực tiếp trên chính target_bot_id.
      - Nếu target_bot_id là Char TRẢ PHÍ chat (paid != 0 hoặc price > 0) -> chuyển sang chat Char mặc định (C20041431).
    Trả về: (chat_bot_id, is_target_paid, target_unlock_price, target_bot_name)
    """
    clean_id = str(target_bot_id or "").strip().upper() or default_bot_id
    bot_name = clean_id
    is_paid = False
    price = 0

    if fetcher is not None:
        with contextlib.suppress(Exception):
            binfo = await fetcher.get_bot_info(clean_id)
            bdata = binfo.get("data", {}) if isinstance(binfo, dict) else {}
            if isinstance(bdata, dict) and bdata:
                bot_name = str(bdata.get("botName") or clean_id)
                is_paid = bool(bdata.get("paid"))
                price = int(bdata.get("price") or 0)
                chosen = default_bot_id if (is_paid or price > 0) else clean_id
                return chosen, (is_paid or price > 0), price, bot_name

    pricing = await inspect_target_bot_pricing(clean_id)
    bot_name = str(pricing.get("bot_name") or clean_id)
    is_paid = bool(pricing.get("chat_paid")) or int(pricing.get("chat_unlock_price") or 0) > 0
    price = int(pricing.get("chat_unlock_price") or 0)
    chosen = default_bot_id if is_paid else clean_id
    return chosen, is_paid, price, bot_name


async def send_sequential_warmup_chat(
    fetcher: Any,
    dev: Any,
    *,
    bot_id: str,
    msgs: list[str],
    wait_reply: bool = True,
    log_fn: Callable[[str, str], None],
    is_stopped_fn: Callable[[], bool],
    on_turn_fn: Callable[[int, int, str], None] | None = None,
) -> tuple[int, str]:
    """
    Hàm dùng chung cho cả Bước 2 và chế độ tự nuôi trước khi mua:
      Mở phòng chat bot_id -> gửi lần lượt từng câu (ưu tiên Photon IM, tự động
      fallback HTTP quickReply + pull_chat_stream_raw) -> đợi bot phản hồi xong từng câu -> thoát phòng.
    """
    import re
    from core.platforms.miraimind.photon_client import PhotonChatClient

    # Cố định chế độ chat cơ bản miễn phí (chat_basic) cho mọi loại acc để không bị trừ chatCoin
    for _mode_bot_id in ("", str(bot_id or "").strip()):
        with contextlib.suppress(Exception):
            await fetcher._authenticated_post(
                "https://api.miraimind.ai/miraimind-server/api/app/chatSettings/saveChatInteractionMode",
                {"modeCode": "chat_basic", "botId": _mode_bot_id, "styleCode": ""},
                timeout=12.0,
            )

    res_enter = await fetcher.enter_chat_session(bot_id=bot_id, scene_id="0")
    bot_info_data = res_enter.get("bot_info", {}).get("data", {}) if isinstance(res_enter, dict) else {}
    bot_name = str(bot_info_data.get("botName", bot_id) if isinstance(bot_info_data, dict) else bot_id)

    sender_id = str(
        getattr(dev, "chat_user_id", "")
        or getattr(dev, "business_user_id", "")
        or getattr(dev, "uid", "")
        or ""
    ).strip()
    im_token = str(getattr(dev, "session_id", "") or "").strip()
    total = len(msgs)
    sent_count = 0

    # 1. Thử qua Photon TCP trước
    if sender_id and im_token and total > 0:
        login_type = "user" if sender_id.startswith("U") else "guest"
        pclient = None
        try:
            pclient = PhotonChatClient()
            await pclient.connect(timeout=5.0)
            auth_res = await pclient.authenticate(user_id=sender_id, im_token=im_token, device=dev, timeout=5.0)
            if isinstance(auth_res, dict) and not auth_res.get("ok", True):
                raise RuntimeError(f"Photon auth failed: {auth_res.get('raw_ack', '')}")

            for m_i, msg_text in enumerate(msgs, start=1):
                if is_stopped_fn():
                    break
                log_fn(f"    💬 [{m_i}/{total}] Bạn: \"{msg_text}\"", "INFO")
                chat_res = await asyncio.wait_for(
                    pclient.chat(
                        bot_id=bot_id,
                        text=msg_text,
                        scene_id="0",
                        login_type=login_type,
                        timeout=15.0,
                    ),
                    timeout=18.0,
                )
                bot_reply = str(getattr(chat_res, "text", "") or getattr(chat_res, "final_text", "") or "").strip()
                chunks = getattr(chat_res, "chunks", None) or []
                if not bot_reply and not chunks:
                    raise RuntimeError("Photon không trả nội dung (EOF/0 gói)")
                sent_count += 1
                if on_turn_fn:
                    with contextlib.suppress(Exception):
                        on_turn_fn(sent_count, total, bot_name)
                log_fn(f"    🤖 {bot_name} phản hồi xong: \"{bot_reply.replace(chr(10), ' ')[:85]}\"", "SUCCESS")
                if m_i < total and not is_stopped_fn():
                    await asyncio.sleep(random.uniform(0.6, 1.2))
        except Exception as ph_err:
            if sent_count == 0:
                log_fn(f"    ℹ️ Chuyển sang HTTP Chat Stream ({ph_err})", "WARNING")
        finally:
            if pclient is not None:
                with contextlib.suppress(Exception):
                    await pclient.close()

    # 2. Fallback qua HTTP quickReply + pull_chat_stream_raw nếu Photon không gửi được
    if sent_count == 0 and total > 0 and not is_stopped_fn():
        qr_ids: list[str] = []
        with contextlib.suppress(Exception):
            ql_fn = getattr(fetcher, "get_quick_reply_list_raw", None)
            if callable(ql_fn):
                ql_res = await ql_fn(timeout=10.0)
                blob = json.dumps(ql_res, ensure_ascii=False, default=str)
                for m in re.findall(r'"quickReplyId"\s*:\s*"([^"]+)"', blob):
                    if m and m not in qr_ids:
                        qr_ids.append(m)
        for d_id in (
            "touch_hair", "pinch_cheek", "front_hug", "back_hug",
            "touch_leg", "pinch_ear", "lift_up", "kiss",
            "kiss_neck", "smell", "tickle", "scene_continue",
        ):
            if d_id not in qr_ids:
                qr_ids.append(d_id)

        pull_fn = getattr(fetcher, "pull_chat_stream_raw", None)
        for m_i, msg_text in enumerate(msgs, start=1):
            if is_stopped_fn():
                break
            log_fn(f"    💬 [{m_i}/{total}] Bạn: \"{msg_text}\"", "INFO")
            sent_turn = False
            reply_text = ""
            terminal_stop = False
            for attempt in range(10):
                if is_stopped_fn():
                    break
                cur_qid = qr_ids[(m_i - 1 + attempt) % len(qr_ids)]
                try:
                    res = await fetcher._authenticated_post(
                        "https://api.miraimind.ai/miraimind-server/api/app/chat/quickReply",
                        {"botId": bot_id, "quickReplyId": cur_qid, "sceneId": "0"},
                        timeout=15.0,
                    )
                    ec = res.get("ec", 0) if isinstance(res, dict) else 0
                    if ec == 0:
                        sent_turn = True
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
                        if msg_id and wait_reply and callable(pull_fn):
                            deadline = time.time() + 45.0
                            while time.time() < deadline and not is_stopped_fn():
                                with contextlib.suppress(Exception):
                                    pr = await pull_fn(msg_id, timeout=12.0)
                                    pd = pr.get("data", {}) if isinstance(pr, dict) else {}
                                    if isinstance(pd, dict):
                                        tl = pd.get("textList")
                                        if isinstance(tl, list) and tl:
                                            reply_text = "".join(str(x) for x in tl if x).strip()
                                        st = str(pd.get("streamStatus") or pd.get("status") or "").lower()
                                        if st in ("finished", "done", "end", "completed", "2") or pd.get("isEnd") is True:
                                            break
                                await asyncio.sleep(0.5)
                        elif wait_reply:
                            await asyncio.sleep(1.5)
                        break
                    elif ec == 55557:
                        await asyncio.sleep(3.0)
                    elif ec in (50001, 50011, 50012):
                        terminal_stop = True
                        break
                    else:
                        if attempt >= 3:
                            break
                        await asyncio.sleep(1.0)
                except Exception:
                    await asyncio.sleep(1.8)

            if sent_turn:
                sent_count += 1
                if on_turn_fn:
                    with contextlib.suppress(Exception):
                        on_turn_fn(sent_count, total, bot_name)
                log_fn(f"    🤖 {bot_name} đã phản hồi xong ({sent_count}/{total})!", "SUCCESS")
            else:
                if terminal_stop:
                    log_fn(f"    🛑 Server báo hết lượt miễn phí/yêu cầu mở khóa trên {bot_id}.", "WARNING")
                    break
            if m_i < total and not is_stopped_fn():
                await asyncio.sleep(random.uniform(1.6, 2.8))

    with contextlib.suppress(Exception):
        await fetcher.exit_chat_session(bot_id=bot_id)
    return sent_count, bot_name


async def run_buy_albums_from_pool_pipeline(
    *,
    api_key: str,
    bot_id: str,
    album_price: int,
    target_purchases: int,
    purchase_option: str = "auto",  # "album" | "bot_unlock" | "auto"
    only_warmed_up: bool = False,
    auto_warmup_if_needed: bool = True,
    warmup_msgs_range: tuple[int, int] = (10, 15),
    selected_emails: list[str] | None = None,
    concurrency: int = 3,
    proxy_list: list[str] | None = None,
    log_fn: Callable[[str, str], None],
    progress_fn: Callable[[int, int], None],
    stat_fn: Callable[[int, int], None],
    is_stopped_fn: Callable[[], bool],
    account_update_fn: Callable[[dict[str, Any]], None] | None = None,
) -> tuple[int, int]:
    """
    Lấy các tài khoản Gmail trong Kho đã đủ kon (và đã nuôi ở Bước 2 nếu bật lọc)
    để thực hiện theo đúng option người dùng chọn:
      - "album": Option 1 - Mua Album (unlock_bot_album_flow)
      - "bot_unlock": Option 2 - Mở Khóa Chat Char (creator/unlockBot)
      - "auto": Tự động nhận diện theo link Char
    """
    from core.api.cloud_client import CloudJobClient
    from core.config.constants import MIRAIMIND_WORKER_URL
    from core.device_identity import get_device_id
    from core.platforms.miraimind.fetcher import (
        AuthenticatedSessionState,
        DeviceProfile,
        MiraimindFetcher,
        ProxyModel,
    )
    from core.platforms.miraimind.runners.album_topup_job_runner import (
        AlbumPidResolver,
        _read_wallet,
    )

    def _emit_acc(payload: dict[str, Any]) -> None:
        if account_update_fn is not None:
            with contextlib.suppress(Exception):
                account_update_fn(payload)

    proxies = [p.strip() for p in (proxy_list or []) if p and p.strip()]
    selected_set = {e.strip().lower() for e in (selected_emails or []) if e and e.strip()}

    def _pick_proxy(idx: int) -> ProxyModel | None:
        if not proxies:
            return None
        with contextlib.suppress(Exception):
            return ProxyModel.from_string(proxies[(idx - 1) % len(proxies)])
        return None

    dev_id = get_device_id()
    cloud = CloudJobClient(base_url=MIRAIMIND_WORKER_URL, api_key=api_key, device_id=dev_id)

    try:
        vault = load_vault_records()
        clean_bot_id = str(bot_id or "").strip().upper()

        # 1. Bóc tách cấu hình Char mục tiêu để lấy đúng danh sách item & giá kon chuẩn
        log_fn(f"🔍 Đang bóc tách Char {clean_bot_id} (Chế độ: {purchase_option}, Giá nhập: {album_price} kon)...", "INFO")
        pricing = await inspect_target_bot_pricing(clean_bot_id, api_key=api_key)
        bot_name = pricing["bot_name"]
        paid_bot_flag = bool(pricing["chat_paid"])
        paid_bot_price = int(pricing["chat_unlock_price"] or 0)
        album_nodes = list(pricing.get("albums") or [])

        matching_pids = list(dict.fromkeys(
            str(a["albumPid"]).strip() for a in album_nodes if int(a["price"]) == int(album_price) and str(a.get("albumPid") or "").strip()
        ))
        if not matching_pids and album_nodes and int(album_price) <= 0:
            matching_pids = list(dict.fromkeys(str(a["albumPid"]).strip() for a in album_nodes if str(a.get("albumPid") or "").strip()))

        if purchase_option == "album":
            if not album_nodes:
                log_fn(
                    f"❌ Char {bot_name} ({clean_bot_id}) KHÔNG có Album trả phí nào! (Nếu là Char khóa chat, hãy chọn Option 2: Mở khóa Chat Char)",
                    "ERROR",
                )
                return 0, 0
            if not matching_pids:
                avail_prices = ", ".join(str(p) for p in pricing["album_prices"])
                log_fn(
                    f"❌ Char {bot_name} ({clean_bot_id}) có {len(album_nodes)} Album nhưng giá là [{avail_prices} kon], không có giá {album_price} kon! Hãy dùng đúng số kon ({avail_prices}).",
                    "ERROR",
                )
                return 0, 0
            buy_mode = "album"
            effective_price = int(album_price)
            target_items = matching_pids
            log_fn(
                f"📸 [OPTION 1 - MUA ALBUM] {bot_name} ({clean_bot_id}) có {len(target_items)} Album giá {effective_price} kon (1 acc mua được nhiều album khác nhau, mỗi album tối đa 1 lần)!",
                "SUCCESS",
            )
        elif purchase_option == "bot_unlock":
            if not (paid_bot_flag and paid_bot_price > 0):
                log_fn(
                    f"❌ Char {bot_name} ({clean_bot_id}) KHÔNG khóa chat (paid={paid_bot_flag}, price={paid_bot_price} kon)! Nếu muốn mua ảnh hãy chọn Option 1: Mua Album.",
                    "ERROR",
                )
                return 0, 0
            if int(album_price) > 0 and paid_bot_price != int(album_price):
                log_fn(
                    f"❌ Char {bot_name} ({clean_bot_id}) có giá Mở khóa là {paid_bot_price} kon, KHÔNG khớp với giá bạn set ({album_price} kon)! Hãy set đúng {paid_bot_price} kon để mua.",
                    "ERROR",
                )
                return 0, 0
            buy_mode = "bot_unlock"
            effective_price = int(album_price) if int(album_price) > 0 else paid_bot_price
            target_items = [make_bot_unlock_key(clean_bot_id)]
            log_fn(
                f"🔓 [OPTION 2 - MỞ KHÓA CHAT CHAR] {bot_name} ({clean_bot_id}) giá {effective_price} kon -> 1 acc chỉ mở khóa Char này đúng 1 lần!",
                "SUCCESS",
            )
        else:
            if matching_pids:
                buy_mode = "album"
                effective_price = int(album_price)
                target_items = matching_pids
                log_fn(
                    f"🎯 Phát hiện {len(target_items)} Album giá {effective_price} kon trên {bot_name} ({clean_bot_id})!",
                    "SUCCESS",
                )
            elif album_nodes:
                first_price = int(album_nodes[0]["price"])
                buy_mode = "album"
                effective_price = first_price
                target_items = list(dict.fromkeys(str(a["albumPid"]).strip() for a in album_nodes if int(a["price"]) == first_price))
                log_fn(
                    f"🎯 Tự khớp {len(target_items)} Album giá thực tế {effective_price} kon trên {bot_name} ({clean_bot_id})!",
                    "SUCCESS",
                )
            elif paid_bot_flag and paid_bot_price > 0:
                buy_mode = "bot_unlock"
                effective_price = paid_bot_price
                target_items = [make_bot_unlock_key(clean_bot_id)]
                log_fn(
                    f"🔓 Char {bot_name} ({clean_bot_id}) là Char thu phí mở khóa chat (giá thật: {effective_price} kon) -> Tự chuyển Mở khóa Char (1 lần/acc)!",
                    "SUCCESS",
                )
            else:
                log_fn(
                    f"❌ Char {bot_name} ({clean_bot_id}) KHÔNG có Album trả phí và cũng không khóa chat!",
                    "ERROR",
                )
                return 0, 0

        # 2. Tập hợp các ứng viên đủ kẹo (>= effective_price) từ Cloud Pool D1 + Kho đệm Vault local
        candidates: list[dict[str, Any]] = []
        seen_em: set[str] = set()

        if SYNC_TTMTOOL_CLOUD_POOL:
            with contextlib.suppress(Exception):
                cloud_leases = await cloud.lease_ad_pool_accounts(
                    platform="miraimind",
                    limit=max(target_purchases * 3, 50),
                    min_candies_needed=effective_price,
                )
                for c_acc in cloud_leases or []:
                    em = str(c_acc.get("email") or "").strip().lower()
                    cid = c_acc.get("account_id") or c_acc.get("id")
                    if selected_set and em not in selected_set:
                        if cid:
                            with contextlib.suppress(Exception):
                                await cloud.release_ad_pool_account(account_id=str(cid), platform="miraimind")
                        continue
                    if only_warmed_up and (em not in vault or not vault[em].get("warmed_up")):
                        if cid:
                            with contextlib.suppress(Exception):
                                await cloud.release_ad_pool_account(account_id=str(cid), platform="miraimind")
                        continue
                    if em and em not in seen_em:
                        seen_em.add(em)
                        c_acc["_leased_from_cloud"] = True
                        candidates.append(c_acc)
                    elif cid:
                        with contextlib.suppress(Exception):
                            await cloud.release_ad_pool_account(account_id=str(cid), platform="miraimind")

        # Bổ sung từ Vault local (kiểm tra chặt: 1 acc chỉ mở 1 char 1 lần; nhiều album thì mua tiếp album chưa mở, mỗi album 1 lần)
        skipped_already_unlocked = 0
        for em, v_rec in vault.items():
            if em in seen_em or not v_rec.get("session_state"):
                continue
            if selected_set and em not in selected_set:
                continue
            if only_warmed_up and not auto_warmup_if_needed and not v_rec.get("warmed_up"):
                continue
            est_coins = int(v_rec.get("wallet_candies") or 0)
            bought_list = list(v_rec.get("purchased_album_ids") or [])
            if buy_mode == "bot_unlock":
                can_buy_target = not has_unlocked_bot(bought_list, clean_bot_id)
            else:
                can_buy_target = len(get_unpurchased_albums_for_account(bought_list, clean_bot_id, target_items)) > 0

            if not can_buy_target:
                if est_coins >= effective_price:
                    skipped_already_unlocked += 1
                continue

            if est_coins >= effective_price:
                seen_em.add(em)
                cp = dict(v_rec)
                cp["_leased_from_cloud"] = False
                candidates.append(cp)

        if not candidates:
            extra_msg = " (đã qua Bước 2 Nuôi Chat)" if (only_warmed_up and not auto_warmup_if_needed) else ""
            sel_msg = f" trong {len(selected_set)} acc đã tích chọn" if selected_set else ""
            lock_note = (
                f" (Có {skipped_already_unlocked} acc đủ kon nhưng đã mở hết lượt cho phép trên {clean_bot_id})"
                if skipped_already_unlocked > 0
                else ""
            )
            log_fn(
                f"⚠️ Không tìm thấy tài khoản nào{sel_msg} trong Kho có đủ >= {effective_price} kon{extra_msg} và còn lượt mở mới cho {clean_bot_id}!{lock_note}",
                "WARNING",
            )
            return 0, 0

        # Xác định đúng Char để chat nuôi nếu cần (Free chat -> chính clean_bot_id; Paid chat -> C20041431)
        warmup_chat_bot_id = DEFAULT_WARMUP_BOT_ID if (paid_bot_flag or paid_bot_price > 0) else clean_bot_id
        if auto_warmup_if_needed:
            if warmup_chat_bot_id == bot_id:
                log_fn(
                    f"💬 Quy tắc nuôi trước khi mua: Char {bot_name} ({bot_id}) chat MIỄN PHÍ -> Acc chưa nuôi sẽ chat thẳng {bot_id} 10-15 câu rồi mới mua Album {effective_price} kon!",
                    "INFO",
                )
            else:
                log_fn(
                    f"💬 Quy tắc nuôi trước khi mua: Char {bot_name} ({bot_id}) TRẢ PHÍ ({paid_bot_price} kon) -> Acc chưa nuôi sẽ chat Char mặc định {DEFAULT_WARMUP_BOT_ID} 10-15 câu rồi mới mở khóa {bot_id}!",
                    "INFO",
                )

        log_fn(
            f"📦 Tìm thấy {len(candidates)} tài khoản đủ kẹo (>= {effective_price} kẹo). Bắt đầu xử lý {target_purchases} lượt...",
            "INFO",
        )

        purchased_total = 0
        reserved_in_flight = 0
        fail_accounts = 0
        lock = asyncio.Lock()
        sem = asyncio.Semaphore(max(1, min(concurrency, 10)))

        async def _buy_worker(idx: int, rec: dict[str, Any]) -> None:
            nonlocal purchased_total, reserved_in_flight, fail_accounts
            acc_id = rec.get("account_id") or rec.get("id")
            email = str(rec.get("email") or f"Pool#{idx}")
            raw_sess = rec.get("session_state")
            leased_cloud = bool(rec.get("_leased_from_cloud"))
            bought_pids = list(rec.get("purchased_album_ids") or [])
            fetcher: MiraimindFetcher | None = None
            spendable = int(rec.get("wallet_candies") or 0)

            async with sem:
                if is_stopped_fn():
                    if leased_cloud and acc_id:
                        with contextlib.suppress(Exception):
                            await cloud.release_ad_pool_account(account_id=str(acc_id), platform="miraimind")
                    return

                try:
                    sdata = raw_sess if isinstance(raw_sess, dict) else json.loads(raw_sess)
                    dev = DeviceProfile.model_validate(sdata["device"])
                    st = AuthenticatedSessionState(
                        device=dev,
                        session_crypto_key=sdata.get("session_crypto_key"),
                        common_ext_local_time=sdata.get("common_ext_local_time"),
                    )
                    fetcher = MiraimindFetcher(device=dev, cloud_client=cloud, proxy=_pick_proxy(idx))
                    fetcher.restore_authenticated_session(st)

                    latest_vault_rec = load_vault_records().get(email.lower()) or {}
                    bought_pids = list(latest_vault_rec.get("purchased_album_ids") or rec.get("purchased_album_ids") or [])

                    spendable_read, _ = await _read_wallet(fetcher, None)
                    if spendable_read is not None:
                        spendable = int(spendable_read)

                    if buy_mode == "bot_unlock":
                        if has_unlocked_bot(bought_pids, clean_bot_id):
                            log_fn(f"  🔒 Bỏ qua {email}: Đã mở khóa Char {clean_bot_id} từ trước (1 acc chỉ mở 1 lần/char).", "WARNING")
                            _emit_acc(upsert_vault_record(email, {"wallet_candies": spendable, "purchased_album_ids": bought_pids}))
                            return
                        avail_items = [make_bot_unlock_key(clean_bot_id)]
                    else:
                        bought_pids = await sync_account_unlocked_albums_from_server(fetcher, clean_bot_id, bought_pids)
                        avail_items = get_unpurchased_albums_for_account(bought_pids, clean_bot_id, target_items)

                    if spendable < effective_price or not avail_items:
                        if spendable < effective_price:
                            reason = f"Ví chatCoin={spendable} kon (cần {effective_price})"
                        elif buy_mode == "bot_unlock":
                            reason = f"Đã mở khóa Char {clean_bot_id} (tối đa 1 lần/acc)"
                        else:
                            reason = f"Đã mở hết {len(target_items)}/{len(target_items)} Album giá {effective_price} kon của {clean_bot_id}"
                        log_fn(f"  ℹ️ Bỏ qua {email}: {reason}.", "WARNING")
                        _emit_acc(upsert_vault_record(email, {"wallet_candies": spendable, "purchased_album_ids": bought_pids}))
                        return

                    # Nếu Acc chưa qua Bước 2 nuôi chat & bật auto_warmup_if_needed -> Nuôi chat 10-15 câu trước rồi mới mua!
                    v_cur = vault.get(email.lower()) or {}
                    is_already_warmed = bool(v_cur.get("warmed_up") or rec.get("warmed_up"))
                    if auto_warmup_if_needed and not is_already_warmed and not is_stopped_fn():
                        lo_m, hi_m = warmup_msgs_range
                        cnt_m = random.randint(max(1, min(lo_m, hi_m)), max(lo_m, hi_m))
                        picked_msgs = random.sample(DEFAULT_WARMUP_MESSAGES, min(cnt_m, len(DEFAULT_WARMUP_MESSAGES)))
                        log_fn(
                            f"  💬 [{email}] Chưa nuôi chat -> Đang mở {warmup_chat_bot_id} chat {len(picked_msgs)} câu trước khi mua...",
                            "INFO",
                        )
                        _emit_acc({"email": email, "status": f"💬 Đang chat {warmup_chat_bot_id}..."})
                        sent_cnt, chat_bname = await send_sequential_warmup_chat(
                            fetcher,
                            dev,
                            bot_id=warmup_chat_bot_id,
                            msgs=picked_msgs,
                            wait_reply=True,
                            log_fn=log_fn,
                            is_stopped_fn=is_stopped_fn,
                            on_turn_fn=lambda c, t, bn: _emit_acc({"email": email, "status": f"💬 Chat {c}/{t} ({bn})"}),
                        )
                        if sent_cnt > 0:
                            with contextlib.suppress(Exception):
                                _sp_after, _tot_after = await _read_wallet(fetcher, None)
                                if _sp_after is not None:
                                    spendable = int(_sp_after)
                            rec_w = upsert_vault_record(
                                email,
                                {
                                    "account_id": acc_id,
                                    "session_state": raw_sess if isinstance(raw_sess, str) else json.dumps(sdata, ensure_ascii=False),
                                    "wallet_candies": spendable,
                                    "warmed_up": True,
                                    "warmed_msgs_count": sent_cnt,
                                    "last_warmed_bots": [warmup_chat_bot_id],
                                    "live_status": f"✅ Đã nuôi ({sent_cnt} câu) -> Chuẩn bị mua",
                                },
                            )
                            _emit_acc(rec_w)
                            is_already_warmed = True
                        else:
                            log_fn(f"  ⚠️ [{email}] Chat nuôi không thành công câu nào.", "WARNING")

                    if only_warmed_up and not is_already_warmed:
                        log_fn(f"  ℹ️ Bỏ qua {email}: Chưa nuôi chat xong nên chưa được phép mua.", "WARNING")
                        return

                    bought_this_acc = 0
                    for item_key in avail_items:
                        if is_stopped_fn() or spendable < effective_price:
                            break

                        async with lock:
                            if purchased_total + reserved_in_flight >= target_purchases:
                                break
                            reserved_in_flight += 1

                        try:
                            if buy_mode == "bot_unlock":
                                if has_unlocked_bot(bought_pids, clean_bot_id):
                                    async with lock:
                                        reserved_in_flight -= 1
                                    break
                                log_fn(
                                    f"  🔓 [{email}] Đang mở khóa chat Char {bot_name} ({clean_bot_id}) giá {effective_price} kẹo (Ví chatCoin: {spendable} kẹo)...",
                                    "INFO",
                                )
                                unlock_resp = await _unlock_paid_bot_with_polling(
                                    fetcher,
                                    bot_id=clean_bot_id,
                                    source="single_bot_chat",
                                )
                                ec = unlock_resp.get("ec", -1) if isinstance(unlock_resp, dict) else -1
                                st_code = (unlock_resp.get("data") or {}).get("status") if isinstance(unlock_resp, dict) else None
                                success_buy = ec == 0 and (st_code in (2, None) or unlock_resp.get("ok") is True)
                            else:
                                if has_unlocked_album(bought_pids, clean_bot_id, item_key):
                                    async with lock:
                                        reserved_in_flight -= 1
                                    continue
                                done_on_bot = len(target_items) - len(get_unpurchased_albums_for_account(bought_pids, clean_bot_id, target_items))
                                log_fn(
                                    f"  🛒 [{email}] Đang mở Album [{done_on_bot + 1}/{len(target_items)}] ({item_key[:16]}...) của {clean_bot_id} giá {effective_price} kẹo (Ví: {spendable} kẹo)...",
                                    "INFO",
                                )
                                unlock_resp = await fetcher.unlock_bot_album_flow(
                                    clean_bot_id,
                                    item_key,
                                    price=effective_price,
                                    check_permission=True,
                                    confirm_with_trade_no=True,
                                    timeout=60,
                                )
                                ec = unlock_resp.get("ec", -1) if isinstance(unlock_resp, dict) else getattr(unlock_resp, "ec", -1)
                                success_buy = ec == 0 or (isinstance(unlock_resp, dict) and unlock_resp.get("ok") is True)

                            if success_buy:
                                bought_pids = record_purchased_item(
                                    bought_pids,
                                    item_key,
                                    bot_id=clean_bot_id,
                                    is_bot_unlock=(buy_mode == "bot_unlock"),
                                )
                                bought_this_acc += 1
                                new_sp, _ = await _read_wallet(fetcher, None)
                                spendable = int(new_sp) if new_sp is not None else max(0, spendable - effective_price)

                                async with lock:
                                    reserved_in_flight -= 1
                                    purchased_total += 1
                                    cur_done = purchased_total
                                    progress_fn(cur_done, target_purchases)
                                    stat_fn(cur_done, fail_accounts)

                                if buy_mode == "bot_unlock":
                                    live_st = f"🔒 Đã mở Char {clean_bot_id} (1/1) | Còn {spendable} kon"
                                else:
                                    rem_cnt = len(get_unpurchased_albums_for_account(bought_pids, clean_bot_id, target_items))
                                    opened_cnt = len(target_items) - rem_cnt
                                    live_st = f"📸 Đã mở {opened_cnt}/{len(target_items)} Album ({clean_bot_id}) | Còn {spendable} kon"

                                rec_bought = upsert_vault_record(
                                    email,
                                    {
                                        "account_id": acc_id,
                                        "wallet_candies": spendable,
                                        "purchased_album_ids": bought_pids,
                                        "live_status": live_st,
                                    },
                                )
                                _emit_acc(rec_bought)
                                log_fn(
                                    f"  🎉 [THÀNH CÔNG #{cur_done}/{target_purchases}] {email} đã mở {bought_pids[-1]} (-{effective_price} kon | Ví còn: {spendable} kon)!",
                                    "SUCCESS",
                                )
                                if buy_mode == "bot_unlock":
                                    # Quy tắc cứng: 1 acc chỉ mở 1 Char đúng 1 lần duy nhất
                                    break
                            else:
                                async with lock:
                                    reserved_in_flight -= 1
                                em_msg = unlock_resp.get("em", unlock_resp) if isinstance(unlock_resp, dict) else str(unlock_resp)
                                em_low = str(em_msg).lower()
                                if any(kw in em_low for kw in ("already", "unlocked", "repeat", "exists", "đã mở")):
                                    bought_pids = record_purchased_item(
                                        bought_pids,
                                        item_key,
                                        bot_id=clean_bot_id,
                                        is_bot_unlock=(buy_mode == "bot_unlock"),
                                    )
                                    log_fn(f"  🔒 [{email}] Mục {item_key} đã được mở từ trước trên server -> Ghi nhận khóa chống lặp, chuyển sang mục kế tiếp!", "WARNING")
                                    if buy_mode == "bot_unlock":
                                        break
                                    continue
                                log_fn(f"  ⚠️ [{email}] Mua {item_key} không thành công: ec={ec} ({em_msg})", "WARNING")
                                break
                        except Exception as buy_exc:
                            async with lock:
                                reserved_in_flight -= 1
                            log_fn(f"  ❌ [{email}] Lỗi khi mua {item_key}: {buy_exc}", "ERROR")
                            break

                    upsert_vault_record(
                        email,
                        {
                            "account_id": acc_id,
                            "wallet_candies": spendable,
                            "purchased_album_ids": bought_pids,
                        },
                    )
                    if SYNC_TTMTOOL_CLOUD_POOL and not acc_id:
                        acc_id = await _resolve_pool_account_id(cloud, None, email)
                    if SYNC_TTMTOOL_CLOUD_POOL and acc_id and bought_this_acc > 0:
                        with contextlib.suppress(Exception):
                            await cloud.heartbeat_ad_pool_account(
                                account_id=str(acc_id),
                                platform="miraimind",
                                wallet_candies=spendable,
                                daily_ads_watched=int(rec.get("daily_ads_watched") or 0),
                                purchased_album_id=bought_pids[-1],
                                purchased_album_ids=bought_pids,
                            )

                except Exception as acc_err:
                    async with lock:
                        fail_accounts += 1
                        stat_fn(purchased_total, fail_accounts)
                    log_fn(f"  ❌ Lỗi xử lý acc {email}: {acc_err}", "ERROR")
                finally:
                    if fetcher is not None:
                        with contextlib.suppress(Exception):
                            await fetcher.stop()
                    if leased_cloud and acc_id:
                        with contextlib.suppress(Exception):
                            await cloud.release_ad_pool_account(
                                account_id=str(acc_id),
                                platform="miraimind",
                                success=True,
                                wallet_candies=spendable,
                                purchased_album_ids=bought_pids,
                                is_banned=False,
                            )

        await asyncio.gather(*(_buy_worker(i, r) for i, r in enumerate(candidates, start=1)), return_exceptions=True)
        net_each = max(1, int(effective_price) // 2)
        record_job_history_entry(
            clean_bot_id,
            bot_name=bot_name,
            mode="Bước 3: Mua từ Kho",
            buy_mode=buy_mode,
            unit_price=effective_price,
            target_kon=int(target_purchases) * net_each,
            achieved_kon=int(purchased_total) * net_each,
            purchased_count=purchased_total,
            fail_count=fail_accounts,
        )
        return purchased_total, fail_accounts
    finally:
        await cloud.stop()


# ==============================================================================
# 7. CHẾ ĐỘ GỘP ALL-IN-ONE: TẠO ACC -> GEOIP -> CÀY QC -> CHAT NUÔI -> MUA 1 ALBUM -> LẶP ĐỦ KON MỤC TIÊU
# ==============================================================================
async def run_all_in_one_pipeline(
    *,
    api_key: str,
    mail_provider_name: str,
    mail_api_key: str,
    bot_id: str,
    album_price: int,
    target_total_kon: int,
    purchase_option: str = "auto",
    ld_limit: int = 1,
    proxy_list: list[str] | None = None,
    warmup_msgs_range: tuple[int, int] = (10, 15),
    reuse_vault_first: bool = False,
    log_fn: Callable[[str, str], None],
    progress_fn: Callable[[int, int], None],
    stat_fn: Callable[[int, int], None],
    is_stopped_fn: Callable[[], bool],
    account_update_fn: Callable[[dict[str, Any]], None] | None = None,
) -> tuple[int, int, int]:
    """
    Gộp cả 3 bước thành 1 luồng tự động hoàn toàn cho từng tài khoản:
      1. Mua Gmail mới -> nhận diện GeoIP (nước + múi giờ) -> đăng ký MiraiMind + lưu Kho.
      2. Xem quảng cáo AdMob trên LDPlayer (đọc rõ +bao nhiêu kon / 1 QC của nước đó) tới khi đủ kon mua 1 lượt (hoặc hết lượt hôm nay).
      3. Chat nuôi 10-15 câu (Char Free: chat chính Char; Char Thu Phí: chat C20041431).
      4. Mua đúng 1 Album / Mở khóa 1 Char đúng giá đã set -> đồng bộ Kho -> tạo Acc mới kế tiếp tới khi đạt đủ `target_total_kon`.
    Trả về: (số_lượt_mua_thành_công, số_lượt_lỗi, tổng_kon_đã_đạt)
    """
    from core.android.admob_broker import CentralAdMobBroker
    from core.api.cloud_client import CloudJobClient
    from core.captcha.broker import CaptchaBroker
    from core.captcha.client import CaptchaClient
    from core.config.constants import MIRAIMIND_WORKER_URL
    from core.device_identity import get_device_id
    from core.platforms.miraimind.admob import (
        MIRAIMIND_DEFAULT_AD_UNIT_ID,
        ensure_miraimind_admob_ready,
        watch_miraimind_ad,
    )
    from core.platforms.miraimind.fetcher import (
        DeviceProfile,
        MiraimindFetcher,
        ProxyModel,
    )
    from core.platforms.miraimind.runners.album_topup_job_runner import _read_wallet
    from core.platforms.miraimind.runners.invitation_job_runner import (
        AccountTaskInput,
        _create_mail_address,
        _release_mail_address,
        setup_new_account,
    )

    def _emit_acc(payload: dict[str, Any]) -> None:
        if account_update_fn is not None:
            with contextlib.suppress(Exception):
                account_update_fn(payload)

    eff_ld = max(1, min(int(ld_limit), 10))
    proxies = [p.strip() for p in (proxy_list or []) if p and p.strip()]

    def _pick_proxy(idx: int) -> ProxyModel | None:
        if not proxies:
            return None
        with contextlib.suppress(Exception):
            return ProxyModel.from_string(proxies[(idx - 1) % len(proxies)])
        return None

    clean_bot_id = str(bot_id or "").strip().upper()
    # 1. Bóc tách giá & loại giao dịch của Char mục tiêu trước
    log_fn(f"🔍 [AUTO TRỌN GÓI] Kiểm tra mục tiêu {clean_bot_id} | Giá set: {album_price} kon | Mục tiêu tổng: {target_total_kon} kon...", "INFO")
    pricing = await inspect_target_bot_pricing(clean_bot_id, api_key=api_key)
    bot_name = pricing["bot_name"]
    paid_bot_flag = bool(pricing["chat_paid"])
    paid_bot_price = int(pricing["chat_unlock_price"] or 0)
    album_nodes = list(pricing.get("albums") or [])
    matching_pids = list(dict.fromkeys(
        str(a["albumPid"]).strip() for a in album_nodes if int(a["price"]) == int(album_price) and str(a.get("albumPid") or "").strip()
    ))

    if purchase_option == "album" or (purchase_option == "auto" and album_nodes):
        if not album_nodes:
            log_fn(f"❌ Char {bot_name} ({clean_bot_id}) không có Album trả phí nào!", "ERROR")
            return 0, 0, 0
        buy_mode = "album"
        if matching_pids:
            effective_price = int(album_price)
            target_items = matching_pids
        else:
            first_price = int(album_nodes[0].get("price") or 0)
            effective_price = int(album_price) if int(album_price) > 0 else first_price
            target_items = list(dict.fromkeys(
                str(a["albumPid"]).strip() for a in album_nodes if str(a.get("albumPid") or "").strip()
            ))
    elif purchase_option == "bot_unlock" or (purchase_option == "auto" and paid_bot_flag and paid_bot_price > 0):
        if not (paid_bot_flag and paid_bot_price > 0):
            log_fn(f"❌ Char {bot_name} ({clean_bot_id}) không phải Char khóa chat!", "ERROR")
            return 0, 0, 0
        buy_mode = "bot_unlock"
        effective_price = int(album_price) if int(album_price) > 0 else paid_bot_price
        target_items = [make_bot_unlock_key(clean_bot_id)]
    else:
        log_fn(f"❌ Không xác định được gói mua hợp lệ cho {clean_bot_id}!", "ERROR")
        return 0, 0, 0

    net_kon_per_buy = max(1, effective_price // 2)
    warmup_chat_bot_id = DEFAULT_WARMUP_BOT_ID if (paid_bot_flag or paid_bot_price > 0) else clean_bot_id
    log_fn(
        f"🎯 Chế độ [{buy_mode}] | Giá mỗi lượt: {effective_price} kon (Khách nhận ~{net_kon_per_buy} kon/lượt) | Bot chat nuôi: {warmup_chat_bot_id} | Mục tiêu thực nhận: >= {target_total_kon} kon",
        "SUCCESS",
    )

    dev_id = get_device_id()
    cloud = CloudJobClient(base_url=MIRAIMIND_WORKER_URL, api_key=api_key, device_id=dev_id)

    try:
        mail_provider = create_configured_mail_provider(mail_provider_name, mail_api_key)
    except Exception as exc:
        log_fn(f"❌ Không khởi tạo được Mail Provider ({mail_provider_name}): {exc}", "ERROR")
        await cloud.stop()
        return 0, 0, 0

    online_serials = _detect_online_adb_serials()
    preferred_serial = online_serials[0] if online_serials else None
    try:
        if preferred_serial is None:
            _optimize_ldplayer_configs_before_launch()
        ready_serial = await ensure_miraimind_admob_ready(
            proxy=_pick_proxy(1),
            target_serial=preferred_serial,
            auto_launch=(preferred_serial is None),
            timeout=90 if preferred_serial else 150,
        )
        _optimize_emulator_runtime(ready_serial)
        log_fn(f"✅ Môi trường LDPlayer ({ready_serial}) + Frida AdMob đã sẵn sàng!", "SUCCESS")
    except Exception as admob_exc:
        log_fn(f"❌ Lỗi khởi tạo LDPlayer AdMob: {admob_exc}", "ERROR")
        await cloud.stop()
        return 0, 0, 0

    ms = load_mail_settings()
    cap_prov = str(ms.get("captcha_provider") or "geetest_nine")
    job_id = f"onyx_aio_{uuid.uuid4().hex[:8]}"
    req_q: queue.Queue[Any] = queue.Queue()
    rep_q: queue.Queue[Any] = queue.Queue()
    captcha_broker = CaptchaBroker(request_queue=req_q, max_workers=max(eff_ld, 2), headless=True, captcha_provider=cap_prov)
    pump_task: asyncio.Task[Any] | None = None
    try:
        await asyncio.to_thread(captcha_broker.start, 60.0)
        captcha_broker.register_job(job_id, rep_q)
        captcha_client = CaptchaClient(request_queue=req_q, reply_queue=rep_q, job_id=job_id)
        pump_task = asyncio.create_task(captcha_client.response_pump())
    except Exception as cap_exc:
        log_fn(f"❌ Không mở được CaptchaBroker: {cap_exc}", "ERROR")
        with contextlib.suppress(Exception):
            captcha_broker.stop()
        await cloud.stop()
        return 0, 0, 0

    slot_queue: asyncio.Queue[int] = asyncio.Queue()
    for s_i in range(eff_ld):
        slot_queue.put_nowait(s_i)

    achieved_kon = 0
    in_flight_kon = 0
    purchased_count = 0
    fail_count = 0
    attempt_seq = 0
    max_attempts = max(20, (int(target_total_kon) // max(1, net_kon_per_buy)) * 4 + 4)
    lock = asyncio.Lock()

    if reuse_vault_first and not is_stopped_fn():
        vault_map = load_private_vault()
        eligible_vault: list[tuple[str, dict[str, Any]]] = []
        for _k, v_rec in vault_map.items():
            if not isinstance(v_rec, dict) or not v_rec.get("session_state"):
                continue
            v_email = str(v_rec.get("email") or _k).strip()
            v_candies = int(v_rec.get("wallet_candies") or 0)
            if v_candies < effective_price:
                continue
            v_pids = list(v_rec.get("purchased_album_ids") or [])
            if buy_mode == "bot_unlock":
                if has_unlocked_bot(v_pids, clean_bot_id):
                    continue
            else:
                if not get_unpurchased_albums_for_account(v_pids, clean_bot_id, target_items):
                    continue
            eligible_vault.append((v_email, v_rec))

        if eligible_vault:
            log_fn(
                f"♻️ [RÀ KHO] Tìm thấy {len(eligible_vault)} acc sẵn có đủ >= {effective_price} kon & còn lượt mua {clean_bot_id} -> Mua hết trước khi tạo Acc mới...",
                "INFO",
            )
        for v_idx, (v_email, v_rec) in enumerate(eligible_vault, start=1):
            if is_stopped_fn() or achieved_kon >= target_total_kon:
                break
            v_fetcher: MiraimindFetcher | None = None
            try:
                raw_sess = v_rec.get("session_state")
                sdata = raw_sess if isinstance(raw_sess, dict) else json.loads(raw_sess)
                v_dev = DeviceProfile.model_validate(sdata["device"])
                v_st = AuthenticatedSessionState(
                    device=v_dev,
                    session_crypto_key=sdata.get("session_crypto_key"),
                    common_ext_local_time=sdata.get("common_ext_local_time"),
                )
                v_proxy = _pick_proxy(v_idx)
                v_fetcher = MiraimindFetcher(device=v_dev, cloud_client=cloud, proxy=v_proxy)
                v_fetcher.restore_authenticated_session(v_st)

                sp_v, _ = await _read_wallet(v_fetcher, None)
                v_wallet = int(sp_v) if sp_v is not None else int(v_rec.get("wallet_candies") or 0)
                v_pids = list(v_rec.get("purchased_album_ids") or [])
                if v_wallet < effective_price:
                    upsert_vault_record(v_email, {"wallet_candies": v_wallet})
                    continue

                v_warmed = bool(v_rec.get("warmed_up"))
                if not v_warmed and not is_stopped_fn():
                    lo_m, hi_m = warmup_msgs_range
                    cnt_m = random.randint(max(1, min(lo_m, hi_m)), max(lo_m, hi_m))
                    picked_msgs = random.sample(DEFAULT_WARMUP_MESSAGES, min(cnt_m, len(DEFAULT_WARMUP_MESSAGES)))
                    log_fn(f"  💬 [Rà Kho: {v_email}] Chưa nuôi -> Chat cơ bản {len(picked_msgs)} câu trên {warmup_chat_bot_id}...", "INFO")
                    s_cnt, _ = await send_sequential_warmup_chat(
                        v_fetcher, v_dev, bot_id=warmup_chat_bot_id, msgs=picked_msgs,
                        wait_reply=True, log_fn=log_fn, is_stopped_fn=is_stopped_fn,
                    )
                    v_warmed = s_cnt > 0
                    upsert_vault_record(v_email, {"warmed_up": v_warmed, "warmed_msgs_count": s_cnt, "last_warmed_bots": [warmup_chat_bot_id]})
                    sp_chk2, _ = await _read_wallet(v_fetcher, None)
                    if sp_chk2 is not None:
                        v_wallet = int(sp_chk2)

                if not v_warmed or v_wallet < effective_price or is_stopped_fn():
                    continue

                if buy_mode == "bot_unlock":
                    if not has_unlocked_bot(v_pids, clean_bot_id):
                        u_res = await _unlock_paid_bot_with_polling(v_fetcher, bot_id=clean_bot_id, source="single_bot_chat")
                        ec = u_res.get("ec", -1) if isinstance(u_res, dict) else -1
                        st_code = (u_res.get("data") or {}).get("status") if isinstance(u_res, dict) else None
                        if ec == 0 and (st_code in (2, None) or u_res.get("ok") is True):
                            v_pids = record_purchased_item(v_pids, make_bot_unlock_key(clean_bot_id), bot_id=clean_bot_id, is_bot_unlock=True)
                            sp_a, _ = await _read_wallet(v_fetcher, None)
                            v_wallet = int(sp_a) if sp_a is not None else max(0, v_wallet - effective_price)
                            achieved_kon += net_kon_per_buy
                            purchased_count += 1
                            progress_fn(achieved_kon, target_total_kon)
                            stat_fn(purchased_count, fail_count)
                            _emit_acc(upsert_vault_record(v_email, {"wallet_candies": v_wallet, "purchased_album_ids": v_pids, "live_status": f"🔒 Đã mở {clean_bot_id} | Còn {v_wallet} kon"}))
                            log_fn(f"🎉 [RÀ KHO: {achieved_kon}/{target_total_kon} kon (+{net_kon_per_buy} kon)] {v_email} đã mở khóa {clean_bot_id}!", "SUCCESS")
                        else:
                            err_txt = f"ec={ec} ({u_res.get('em', '') if isinstance(u_res, dict) else u_res})"
                            log_fn(f"⚠️ [Rà Kho: {v_email}] Mở khóa {clean_bot_id} thất bại ({err_txt}) | Ví: {v_wallet} kon", "WARNING")
                else:
                    v_pids = await sync_account_unlocked_albums_from_server(v_fetcher, clean_bot_id, v_pids)
                    avail_v = get_unpurchased_albums_for_account(v_pids, clean_bot_id, target_items)
                    for cand_pid in avail_v:
                        if is_stopped_fn() or v_wallet < effective_price or achieved_kon >= target_total_kon:
                            break
                        u_res = await v_fetcher.unlock_bot_album_flow(
                            clean_bot_id, cand_pid, price=effective_price, check_permission=True, confirm_with_trade_no=True, timeout=60
                        )
                        ec = u_res.get("ec", -1) if isinstance(u_res, dict) else getattr(u_res, "ec", -1)
                        if ec == 0 or (isinstance(u_res, dict) and u_res.get("ok") is True):
                            v_pids = record_purchased_item(v_pids, cand_pid, bot_id=clean_bot_id, is_bot_unlock=False)
                            sp_a, _ = await _read_wallet(v_fetcher, None)
                            v_wallet = int(sp_a) if sp_a is not None else max(0, v_wallet - effective_price)
                            achieved_kon += net_kon_per_buy
                            purchased_count += 1
                            progress_fn(achieved_kon, target_total_kon)
                            stat_fn(purchased_count, fail_count)
                            _emit_acc(upsert_vault_record(v_email, {"wallet_candies": v_wallet, "purchased_album_ids": v_pids, "live_status": f"📸 Đã mở {cand_pid[:12]} | Còn {v_wallet} kon"}))
                            log_fn(f"🎉 [RÀ KHO: {achieved_kon}/{target_total_kon} kon (+{net_kon_per_buy} kon)] {v_email} đã mua {cand_pid}!", "SUCCESS")
                        else:
                            em_low = str(u_res.get("em", "") if isinstance(u_res, dict) else u_res).lower()
                            if any(kw in em_low for kw in ("already", "unlocked", "repeat", "exists", "đã mở")):
                                v_pids = record_purchased_item(v_pids, cand_pid, bot_id=clean_bot_id, is_bot_unlock=False)
                                upsert_vault_record(v_email, {"purchased_album_ids": v_pids})
                                continue
                            break
            except Exception as v_err:
                log_fn(f"⚠️ [Rà Kho: {v_email}] Bỏ qua do lỗi: {v_err}", "WARNING")
            finally:
                if v_fetcher is not None:
                    with contextlib.suppress(Exception):
                        close_fn = getattr(v_fetcher, "close", None)
                        if callable(close_fn):
                            res_cl = close_fn()
                            if asyncio.iscoroutine(res_cl):
                                await res_cl

        if achieved_kon >= target_total_kon:
            record_job_history_entry(
                clean_bot_id,
                bot_name=bot_name,
                mode="Auto Trọn Gói",
                buy_mode=buy_mode,
                unit_price=effective_price,
                target_kon=target_total_kon,
                achieved_kon=achieved_kon,
                purchased_count=purchased_count,
                fail_count=fail_count,
            )
            await cloud.stop()
            return purchased_count, fail_count, achieved_kon

    async def _aio_worker(_w_no: int) -> None:
        nonlocal achieved_kon, in_flight_kon, purchased_count, fail_count, attempt_seq
        while not is_stopped_fn():
            async with lock:
                if achieved_kon + in_flight_kon >= target_total_kon or attempt_seq >= max_attempts:
                    return
                attempt_seq += 1
                cur_attempt = attempt_seq
                in_flight_kon += net_kon_per_buy

            reserved = True
            proxy_model = _pick_proxy(cur_attempt)
            email_addr = ""
            fetcher: MiraimindFetcher | None = None
            pool_acc_id: str | None = None

            try:
                log_fn(f"🌱 [Acc #{cur_attempt} | Đạt {achieved_kon}/{target_total_kon} kon] Mua Gmail mới ({mail_provider_name})...", "INFO")
                email_addr = await _create_mail_address(mail_provider, None)
                dev = DeviceProfile()
                fetcher = MiraimindFetcher(device=dev, cloud_client=cloud, proxy=proxy_model)

                # Nhận diện nước & múi giờ từ IP/Proxy
                geo_cc = await fetcher.localize_device_from_geo(timeout=8.0)
                if not geo_cc:
                    d_cc, d_tz, _ = await detect_geo_for_proxy(proxy_model, timeout=6.0)
                    if d_cc:
                        fetcher.device.country = d_cc
                        fetcher.device.area = d_cc
                        if d_tz:
                            fetcher.device.timezone = d_tz
                acc_country, acc_tz = resolve_country_timezone(fetcher.device.country, fetcher.device.timezone)
                today_loc, reset_cd = get_local_date_and_countdown(acc_tz, acc_country)
                log_fn(f"  🌍 [{email_addr}] GeoIP: {acc_country} ({acc_tz}) | Tự reset 00:00 (còn {reset_cd})", "INFO")

                await setup_new_account(
                    fetcher,
                    AccountTaskInput(email=email_addr, proxy=proxy_model, task_id=f"aio_{cur_attempt}"),
                    get_email_code_fn=lambda: mail_provider.get_email_code(email_addr),
                    job_id=job_id,
                    log_sink=lambda evt: log_fn(f"    [{email_addr}] {getattr(evt, 'message', evt)}", "INFO"),
                    captcha_solver=captcha_client.solve,
                )
                with contextlib.suppress(Exception):
                    await fetcher.get_guest_register_award_raw(timeout=10.0)

                sp_now, _ = await _read_wallet(fetcher, None)
                wallet_val = int(sp_now or 0)
                session_json, reg_uid, chat_uid, acc_country, acc_tz = _serialize_fetcher_session(fetcher)

                pool_acc_id = reg_uid or chat_uid
                if SYNC_TTMTOOL_CLOUD_POOL:
                    save_res = await cloud.save_ad_pool_accounts(
                        accounts=[{
                            "email": email_addr, "uid": reg_uid, "chat_user_id": chat_uid,
                            "session_state": session_json, "wallet_candies": wallet_val,
                            "daily_ads_watched": 0, "country": acc_country, "timezone": acc_tz,
                            "reward_per_ad": 3, "max_daily_ads": 15,
                        }],
                        platform="miraimind",
                        lease_immediately=True,
                    )
                    pool_acc_id = await _resolve_pool_account_id(cloud, save_res, email_addr, fallback_uid=reg_uid)

                with contextlib.suppress(Exception):
                    await fetcher.seed_chat_engagement(warmup_chat_bot_id, timeout=12.0)

                parsed_ad = _parse_ad_bonus_dict(await fetcher.get_ad_bonus_info())
                reward_per_ad = parsed_ad["reward_per_ad"]
                max_daily_ads = parsed_ad["total_count"]
                ads_watched = parsed_ad["watch_count"]
                eff_ad_unit = parsed_ad["ad_unit_id"] or MIRAIMIND_DEFAULT_AD_UNIT_ID

                log_fn(
                    f"  💎 [{email_addr}] Quốc gia {acc_country}: Thưởng = +{reward_per_ad} kon / 1 QC (Tối đa {max_daily_ads} QC/ngày)",
                    "INFO",
                )
                _emit_acc(upsert_vault_record(email_addr, {
                    "account_id": pool_acc_id, "uid": reg_uid, "chat_user_id": chat_uid,
                    "session_state": session_json, "wallet_candies": wallet_val,
                    "daily_ads_watched": ads_watched, "max_daily_ads": max_daily_ads,
                    "reward_per_ad": reward_per_ad, "country": acc_country, "timezone": acc_tz,
                    "reset_countdown": reset_cd, "last_watch_date_local": today_loc,
                    "purchased_album_ids": [], "warmed_up": False,
                    "live_status": f"🎬 Cày QC (+{reward_per_ad} kon/QC)",
                }))

                # 2. Cày quảng cáo tới khi ĐỦ >= effective_price kon (hoặc hết lượt hôm nay)
                if parsed_ad["is_eligible"] and parsed_ad["show_type"] > 0 and wallet_val < effective_price:
                    slot_idx = await slot_queue.get()
                    fails_in_row = 0
                    try:
                        while wallet_val < effective_price and ads_watched < max_daily_ads and not is_stopped_fn():
                            try:
                                ad_res = await watch_miraimind_ad(fetcher, slot_idx, proxy=proxy_model, ad_unit_id=eff_ad_unit, timeout=65)
                            except Exception as ad_exc:
                                ad_res = type("_AdCrashRes", (), {"success": False, "response_id": "", "candies_credited": 0, "error_message": str(ad_exc)})()
                                await _recover_ldplayer_if_needed(ensure_miraimind_admob_ready, proxy_model, log_fn, force=False)
                            rid = str(getattr(ad_res, "response_id", "") or "").strip()
                            credited_val = int(getattr(ad_res, "candies_credited", 0) or 0)
                            if credited_val <= 0 and rid:
                                with contextlib.suppress(Exception):
                                    credited_val = int(await fetcher.claim_ad_watch_result(rid, ad_unit_id=eff_ad_unit, max_polls=5, poll_interval=2.0) or 0)
                            new_sp, _ = await _read_wallet(fetcher, None)
                            if bool(getattr(ad_res, "success", False)) and (credited_val > 0 or (new_sp is not None and new_sp > wallet_val)):
                                fails_in_row = 0
                                ads_watched += 1
                                wallet_val = int(new_sp) if new_sp is not None else (wallet_val + (credited_val or reward_per_ad))
                                log_fn(f"    🍬 [{email_addr}] QC {ads_watched}/{max_daily_ads} (+{reward_per_ad}/QC) -> Ví: {wallet_val}/{effective_price} kon", "SUCCESS")
                                _emit_acc(upsert_vault_record(email_addr, {
                                    "wallet_candies": wallet_val, "daily_ads_watched": ads_watched,
                                    "live_status": f"🍬 Cày QC {ads_watched}/{max_daily_ads} ({wallet_val} kon)",
                                }))
                                if wallet_val < effective_price and ads_watched < max_daily_ads:
                                    await asyncio.sleep(random.uniform(1.5, 2.8))
                            else:
                                fails_in_row += 1
                                err_raw = str(getattr(ad_res, "error_message", "") or "no fill / chưa cộng thưởng")
                                err_msg = err_raw.lower()
                                log_fn(f"    ⏳ [{email_addr}] QC lỗi/chưa cộng thưởng ({fails_in_row}/5): {err_raw}", "WARNING")
                                if fails_in_row >= 2 and any(k in err_msg for k in ("frida", "adb", "device", "offline", "disconnect", "crash", "died", "not found", "timeout")):
                                    with contextlib.suppress(Exception):
                                        await _recover_ldplayer_if_needed(ensure_miraimind_admob_ready, proxy_model, log_fn, force=not _is_emulator_responsive())
                                if fails_in_row >= 5:
                                    break
                                await asyncio.sleep(3.5)
                    finally:
                        with contextlib.suppress(Exception):
                            CentralAdMobBroker.get_instance().release_genuine_account(reg_uid.replace("user_", ""))
                        slot_queue.put_nowait(slot_idx)

                # 3. Chat nuôi 10-15 câu trước khi mua (chỉ chat khi đã đủ kon để đỡ mất thời gian với acc 0/thiếu kon)
                sent_cnt = 0
                if wallet_val >= effective_price and not is_stopped_fn():
                    lo_m, hi_m = warmup_msgs_range
                    cnt_m = random.randint(max(1, min(lo_m, hi_m)), max(lo_m, hi_m))
                    picked_msgs = random.sample(DEFAULT_WARMUP_MESSAGES, min(cnt_m, len(DEFAULT_WARMUP_MESSAGES)))
                    log_fn(f"  💬 [{email_addr}] Đang mở {warmup_chat_bot_id} chat nuôi {len(picked_msgs)} câu...", "INFO")
                    sent_cnt, _ = await send_sequential_warmup_chat(
                        fetcher, fetcher.device, bot_id=warmup_chat_bot_id, msgs=picked_msgs,
                        wait_reply=True, log_fn=log_fn, is_stopped_fn=is_stopped_fn,
                        on_turn_fn=lambda c, t, bn: _emit_acc({"email": email_addr, "status": f"💬 Chat {c}/{t} ({bn})"}),
                    )
                    upsert_vault_record(email_addr, {"warmed_up": sent_cnt > 0, "warmed_msgs_count": sent_cnt, "last_warmed_bots": [warmup_chat_bot_id]})
                    with contextlib.suppress(Exception):
                        sp_chk, _ = await _read_wallet(fetcher, None)
                        if sp_chk is not None:
                            wallet_val = int(sp_chk)

                # 4. Nếu đủ kon -> Mua đúng 1 Album chưa mở / Mở khóa 1 Char (1 lần/acc) rồi qua acc mới!
                bought_pids: list[str] = []
                bought_ok = False
                last_buy_err = ""
                if wallet_val >= effective_price and sent_cnt > 0 and not is_stopped_fn():
                    if buy_mode == "bot_unlock":
                        if not has_unlocked_bot(bought_pids, clean_bot_id):
                            item_key = make_bot_unlock_key(clean_bot_id)
                            u_res = await _unlock_paid_bot_with_polling(fetcher, bot_id=clean_bot_id, source="single_bot_chat")
                            ec = u_res.get("ec", -1) if isinstance(u_res, dict) else -1
                            st_code = (u_res.get("data") or {}).get("status") if isinstance(u_res, dict) else None
                            bought_ok = ec == 0 and (st_code in (2, None) or u_res.get("ok") is True)
                            if bought_ok:
                                bought_pids = record_purchased_item(bought_pids, item_key, bot_id=clean_bot_id, is_bot_unlock=True)
                            else:
                                last_buy_err = f"ec={ec} ({u_res.get('em', '') if isinstance(u_res, dict) else u_res})"
                    else:
                        bought_pids = await sync_account_unlocked_albums_from_server(fetcher, clean_bot_id, bought_pids)
                        rot_idx = (cur_attempt - 1) % len(target_items)
                        rotated_targets = target_items[rot_idx:] + target_items[:rot_idx]
                        avail_pids = get_unpurchased_albums_for_account(bought_pids, clean_bot_id, rotated_targets)
                        for cand_pid in avail_pids:
                            u_res = await fetcher.unlock_bot_album_flow(
                                clean_bot_id, cand_pid, price=effective_price, check_permission=True, confirm_with_trade_no=True, timeout=60
                            )
                            ec = u_res.get("ec", -1) if isinstance(u_res, dict) else getattr(u_res, "ec", -1)
                            if ec == 0 or (isinstance(u_res, dict) and u_res.get("ok") is True):
                                bought_ok = True
                                bought_pids = record_purchased_item(bought_pids, cand_pid, bot_id=clean_bot_id, is_bot_unlock=False)
                                break
                            em_low = str(u_res.get("em", "") if isinstance(u_res, dict) else u_res).lower()
                            if any(kw in em_low for kw in ("already", "unlocked", "repeat", "exists", "đã mở")):
                                bought_pids = record_purchased_item(bought_pids, cand_pid, bot_id=clean_bot_id, is_bot_unlock=False)
                                continue
                            break

                    if bought_ok:
                        sp_after, _ = await _read_wallet(fetcher, None)
                        wallet_val = int(sp_after) if sp_after is not None else max(0, wallet_val - effective_price)

                async with lock:
                    in_flight_kon -= net_kon_per_buy
                    reserved = False
                    if bought_ok:
                        purchased_count += 1
                        achieved_kon += net_kon_per_buy
                    else:
                        fail_count += 1
                    progress_fn(achieved_kon, target_total_kon)
                    stat_fn(purchased_count, fail_count)

                status_txt = f"🎉 Đã mở {bought_pids[-1]} | Còn {wallet_val} kon" if bought_ok else f"⏳ Lưu Kho ({wallet_val}/{effective_price} kon - chờ 00h {acc_country})"
                _emit_acc(upsert_vault_record(email_addr, {
                    "wallet_candies": wallet_val, "daily_ads_watched": ads_watched,
                    "purchased_album_ids": bought_pids, "live_status": status_txt,
                }))
                if SYNC_TTMTOOL_CLOUD_POOL and pool_acc_id:
                    with contextlib.suppress(Exception):
                        await cloud.release_ad_pool_account(
                            account_id=str(pool_acc_id), platform="miraimind", success=True,
                            wallet_candies=wallet_val, daily_ads_watched=ads_watched,
                            purchased_album_ids=bought_pids, country=acc_country, timezone=acc_tz, is_banned=False,
                        )
                if bought_ok:
                    log_fn(f"🎉 [MỤC TIÊU THỰC NHẬN: {achieved_kon}/{target_total_kon} kon (+{net_kon_per_buy} kon)] {email_addr} đã mở xong {bought_pids[-1]}! Chuyển sang Acc mới...", "SUCCESS")
                elif last_buy_err:
                    log_fn(f"⚠️ [{email_addr}] Mua/mở khóa {clean_bot_id} thất bại ({last_buy_err}) | Ví giữ nguyên: {wallet_val} kon -> Đã lưu Kho Riêng!", "WARNING")
                else:
                    log_fn(f"ℹ️ [{email_addr}] Chưa đủ {effective_price} kon hôm nay (Ví: {wallet_val} kon, +{reward_per_ad}/QC) -> Đã lưu Kho Riêng tự reset 00:00 giờ {acc_country}!", "WARNING")

            except Exception as err:
                async with lock:
                    if reserved:
                        in_flight_kon -= net_kon_per_buy
                    fail_count += 1
                    stat_fn(purchased_count, fail_count)
                log_fn(f"❌ Lỗi lượt All-in-One #{cur_attempt}: {err}", "ERROR")
                if SYNC_TTMTOOL_CLOUD_POOL and pool_acc_id:
                    with contextlib.suppress(Exception):
                        await cloud.release_ad_pool_account(account_id=str(pool_acc_id), platform="miraimind", success=False)
            finally:
                if email_addr:
                    with contextlib.suppress(Exception):
                        await _release_mail_address(mail_provider, email_addr)
                if fetcher is not None:
                    with contextlib.suppress(Exception):
                        await fetcher.stop()

    try:
        await asyncio.gather(*(_aio_worker(i) for i in range(eff_ld)), return_exceptions=True)
    finally:
        if pump_task is not None:
            pump_task.cancel()
        with contextlib.suppress(Exception):
            captcha_broker.unregister_job(job_id)
            captcha_broker.stop()
        await cloud.stop()

    record_job_history_entry(
        clean_bot_id,
        bot_name=bot_name,
        mode="Auto Trọn Gói",
        buy_mode=buy_mode,
        unit_price=effective_price,
        target_kon=target_total_kon,
        achieved_kon=achieved_kon,
        purchased_count=purchased_count,
        fail_count=fail_count,
    )
    return purchased_count, fail_count, achieved_kon
