<div align="center">
  <img src="https://capsule-render.vercel.app/api?type=waving&color=0:0d1117,50:1e3a8a,100:2563eb&height=180&section=header&text=MiraiMind%20Automation%20Suite&fontSize=38&fontColor=f8fafc&fontAlignY=40&desc=High-Performance%20Offline%20Desktop%20Orchestration%20%E2%80%A2%20v1.3.3%20(APK%201.4.4.1)&descAlignY=64&descSize=16&animation=fadeIn" width="100%" alt="MiraiMind Automation Suite Banner" />
</div>

<div align="center">
  <img src="https://img.shields.io/badge/Version-v1.3.3-2563EB?style=for-the-badge" alt="Version v1.3.3" />
  <img src="https://img.shields.io/badge/Target%20APK-1.4.4.1%20(1341)-0EA5E9?style=for-the-badge" alt="Target APK 1.4.4.1" />
  <img src="https://img.shields.io/badge/Python-3.11%20Asyncio-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11" />
  <img src="https://img.shields.io/badge/UI-PySide6%20%2F%20Qt6-41CD52?style=for-the-badge&logo=qt&logoColor=white" alt="PySide6 Qt6" />
  <img src="https://img.shields.io/badge/Security-AES--256--GCM-1E293B?style=for-the-badge" alt="AES-256-GCM" />
  <img src="https://img.shields.io/badge/Runtime-Windows%20x64%20%7C%20LDPlayer%209%2F14-0F172A?style=for-the-badge" alt="Windows LDPlayer" />
</div>

<br/>

## Tổng Quan Hệ Thống

**MiraiMind Automation Suite** (`CayKonMiraiMind` / `OnyxBotChat`) là nền tảng phần mềm desktop chuyên dụng được thiết kế theo kiến trúc **bất đồng bộ đa luồng (Asyncio)** kết hợp **nhân mã hóa xử lý hoàn toàn cục bộ (100% Offline Crypto & Session Engine)** — đồng bộ đầy đủ giao thức **MiraiMind `1.4.4.1` (`versionCode 1341`)** và vận hành độc lập trên máy trạm Windows không phụ thuộc máy chủ trung gian bên ngoài.

Hệ thống tích hợp đồng bộ từ khâu khởi tạo tài khoản (**Google SSO EmbeddedSetup + lưu `google_master_token` tự hồi phiên 0.4s**, Email OTP đa shop), quản lý hồ sơ thiết bị đa hãng (**20 OEM thật + `HData 2.2.6` + `SConfig` + `mmuid`/`mmuidv3`**), khóa Proxy bắt buộc 100% mọi tầng, điều phối giả lập **LDPlayer 9 / 14 (`360x640`, `30 FPS`, đồng bộ Proxy TW)**, đến **Lá chắn Creator 5 chiều**, **Creator Velocity Guard**, và kho tài khoản **SQLite WAL + `orjson`** chống mất dữ liệu.

---

## Kiến Trúc Kỹ Thuật

```text
┌────────────────────────────────────────────────────────────────────────────┐
│                   PRESENTATION LAYER (PySide6 / Qt6 UI)                    │
│  Dark Slate Sidebar (5 Modules) • Live Topbar Pill • KPI Telemetry Cards   │
│  Soi Sức Khỏe Link 0đ • Mở Acc Lên LDPlayer • Bộ lọc <24 câu & Delta       │
├────────────────────────────────────────────────────────────────────────────┤
│                  ORCHESTRATION & ASYNC PIPELINE ENGINE                     │
│  Auto Full-Pipeline • Invitation Engine • Character Warmup • Ad Farming    │
│  0-Kon Pre-Job Gate • Creator 5-Dim Shield & Velocity Guard • Greedy Drain │
├──────────────────────────────────────┬─────────────────────────────────────┤
│  OFFLINE CRYPTO & PROTOCOL (1.4.4.1) │  ANDROID / EMULATOR RUNTIME LAYER   │
│  • Local Signing (mdata / native_m)  │  • LDPlayer 9/14 Auto-Optimization  │
│  • OkHttp Lkq/b mmuid/mmuidv3 Hdrs   │  • miraimind_1.4.4.1.xapk (arm64)   │
│  • 100% Mandatory Proxy Lock (TCP/H) │  • Frida UUID/Build.MODEL/MAT2 Hook │
│  • Externalized onyx_master.key GCM  │  • Full SConfig XML Session Inject  │
├──────────────────────────────────────┴─────────────────────────────────────┤
│                PERSISTENCE, NETWORK & OTA DELIVERY LAYER                   │
│  SQLite WAL + orjson Vault • 1-Acc-1-Sticky-SID Proxy • SHA-Verified OTA   │
└────────────────────────────────────────────────────────────────────────────┘
```

---

## Các Chế Độ Vận Hành Chính

### 1. `AUTO TRỌN GÓI` — Quy Trình Tự Động Toàn Trình
- **Chốt chặn cổng thanh toán 0-kon đầu Job:** Tự soi chéo Canary 0-kon (~3–5 giây) trước khi mở LDPlayer, bơm Decoy hay rà Kho — tự dừng ngay nếu Char/Tác giả bị khóa cổng `ec=500` hoặc xóa `403`.
- **Ưu tiên tái sử dụng Kho nội bộ (`Vault Reuse First`) & Vét Kon Lẻ (`Greedy Drain` / `Top-up Delta`):** Tự ưu tiên nhóm `154–179 kon`, tận dụng tối đa tổ hợp album nhỏ, hỗ trợ đổi giá động `ec=80001 / 50011` và giao dịch bất biến (`pending_trades`).
- **Phễu H5 chuẩn `1.4.4.1` + Tương tác Char cùng Tác giả + Lá chắn Creator 5 chiều:** Tự quét `/api/app/creator/creatorBotList` để chat Photon TCP thật (0 kon) với các Char miễn phí của **chính Tác giả** (tự chuyển hầm Photon sang proxy mở cổng `8003` và tự làm mới `im_token`), đi đủ `getOutGoto` → `bot/profile` → `getBotAlbums` → `enterPageConfig` → `MAT2 PV` (`_version_: 1000`), kèm tương tác tự nhiên (**Follow + Favorite/Like + Comment + Decoy 0-kon**) và **Creator Velocity Guard** giãn nhịp theo cấp VIP (`VIP 0: 4/h`, `VIP 1: 8/h`, `VIP 2+: 15/h`).

### 2. `CÀY MÃ MỜI` — Luồng Chiến Dịch Cách Ly Qua Proxy
- Thực thi luồng đăng ký Google SSO / Email OTP, chat đa ngôn ngữ (`zh-TW` / `vi` / `en` / `ja`) đủ `24–26` câu (tự tận dụng `giftCoin` miễn phí khi ví `chatCoin = 0`) và nhập mã mời hoàn toàn qua Sticky Proxy riêng theo từng acc.
- Tự động dừng sớm khi mã mục tiêu chạm giới hạn hoặc lỗi proxy (`407`), lưu đầy đủ `google_master_token` và `sticky_proxy_sid` để tái sử dụng về sau.

### 3. `NUÔI ACC CÀY QC` & `NUÔI ACC CHAT CHAR` (`0đ Mail`)
- **Trần dừng cày QC theo kon (`🎯 Dừng cày QC khi ví >= X kon`):** Ưu tiên vét nhóm Delta `154–179 kon` trước, dừng ngay khi chạm trần thay vì đốt hết lượt ngày; hỗ trợ lịch tự động vét QC sau `23:00` VN (`00:00` TW).
- **Đồng bộ Proxy vùng cho AdMob:** Tùy chọn ép LDPlayer dùng đúng Sticky Proxy của tài khoản và tự xoay SID khi gặp `no-fill`.
- **Bộ lọc Kho nhanh:** Lọc tức thì **`🟢 Chỉ acc Sạch`**, **`💬 Chưa đủ 24 câu chat (<24)`**, **`🎯 Vét lẻ Delta (154-179 kon)`**, **`🔴 Banned`** và mở trực tiếp 1 tài khoản lên LDPlayer bằng nút **`📱 Mở Acc Lên LDPlayer`**.

### 4. `SOI SỨC KHỎE LINK KHÁCH`, `HÀNG ĐỢI` & `TRA CỨU JOB`
- **Nút `🔍 Soi Sức Khỏe Link Khách` (2 giây, `0đ`):** Giải mã link `$aes$`, đọc bảng giá Album / Mở Chat / `settingCoin`, cấp VIP, số Connectors, chỉ số Follow/Like/Feed, trạng thái cổng `50001 / 500 / 403` và **Nhịp giờ Velocity Guard** hiện tại.
- **Hàng đợi tự động & Crash-Safe Resume:** Lưu checkpoint liên tục, tự phát hiện job gián đoạn và cho phép tiếp tục chính xác phần mục tiêu còn thiếu.

---

## Cơ Chế Bảo Vệ & Tối Ưu Hiệu Năng Chuyên Sâu

| Hạng Mục | Cơ Chế Triển Khai |
| :--- | :--- |
| **Đồng Bộ APK `1.4.4.1 (1341)`** | Đóng gói sẵn `resources/apk/miraimind_1.4.4.1.xapk`, đồng bộ `appVersion=1.4.4.1`, `versionCode=1341`, `hdata_sdk_version=2.2.6`, 20 mẫu OEM thật tại TW, tự chèn HTTP headers `mmuid` + `mmuidv3` (`Lkq/b`) và tự nạp bù `mmuid`/`mmuidv3` qua Proxy khi khôi phục acc Kho cũ. |
| **Khóa Proxy Bắt Buộc 100%** | Khóa cứng ở `MiraimindFetcher.__init__`, `_post`, Google Auth, Soi link và hầm `HTTP CONNECT`/`SOCKS5` cho Photon TCP; mỗi acc gắn 1 Sticky SID riêng và chống trùng Exit IP trên cùng Creator. |
| **Bảo Toàn Ví & Chống Ban Oan** | `[Chat Guard]` bảo toàn 100% `chatCoin`, ưu tiên Photon miễn phí & chỉ dùng `giftCoin` sắp hết hạn khi ví thật `= 0`; tách riêng tạm hoãn Tier-2 (`>= 100 kon`, 16h) khỏi gói `< 100 kon`; tự làm mới `SESSIONID` bằng `google_master_token` (~0.4s). |
| **An Toàn Dữ Liệu Kho (`WAL`)** | Lưu kép **SQLite WAL (`onyx_pool_vault.db`)** + **`orjson` (`onyx_pool_vault.json`)** với xếp hạng bản ghi sạch theo phiên bản thiết bị chống ghi đè ngược, sao lưu tự động tại `vault_backups/`. |
| **Cập Nhật OTA & Tách Khóa** | Mã byte biên dịch mã hóa **AES-256-GCM** (`onyx_bundle.enc`), khóa giải mã tách biệt hoàn toàn sang `onyx_master.key` (hoặc biến môi trường `ONYX_MASTER_KEY`, đã chặn trong `.gitignore`); kiểm tra OTA trực tiếp qua commit SHA GitHub API. |

---

## Yêu Cầu Hệ Thống & Triển Khai

### Yêu Cầu Môi Trường
- **Hệ điều hành:** Windows 10 / Windows 11 (`64-bit`).
- **Bộ nhớ RAM:** Tối thiểu `8 GB` (khuyến nghị `16 GB+` khi chạy `2–4` tab LDPlayer song song).
- **Giả lập Android (chỉ cần cho chế độ xem quảng cáo):** **LDPlayer 9** hoặc **LDPlayer 14** (bật ADB Debugging & Root).
- **Khóa giải mã cục bộ:** Cần tệp `onyx_master.key` nằm cùng thư mục ứng dụng (hoặc thiết lập biến môi trường `ONYX_MASTER_KEY`).

### Hướng Dẫn Cài Đặt & Cập Nhật
1. Giải nén gói phát hành vào thư mục cố định và đặt kèm tệp `onyx_master.key`.
2. Khởi chạy ứng dụng qua **`CayKonMiraiMind.exe`** hoặc **`Onyx_Bot_Chat.bat`**.
3. Khi có bản cập nhật mới, bấm **`⬆️ Check Update`** trên thanh tiêu đề để tải `onyx_bundle.enc`, `version.json` và bộ hook Frida mới nhất.

---

<div align="center">
  <b>Maintained by <a href="https://github.com/dangtrantran">Dang Tran</a></b> • <i>Vibe Coding • C++ • Python • Java</i>
</div>
