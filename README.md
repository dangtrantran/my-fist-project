<div align="center">
  <img src="https://capsule-render.vercel.app/api?type=waving&color=0:0d1117,50:1e3a8a,100:2563eb&height=180&section=header&text=MiraiMind%20Automation%20Suite&fontSize=38&fontColor=f8fafc&fontAlignY=40&desc=High-Performance%20Offline%20Desktop%20Orchestration%20%E2%80%A2%20v1.2.86&descAlignY=64&descSize=16&animation=fadeIn" width="100%" alt="MiraiMind Automation Suite Banner" />
</div>

<div align="center">
  <img src="https://img.shields.io/badge/Version-v1.2.86-2563EB?style=for-the-badge" alt="Version v1.2.86" />
  <img src="https://img.shields.io/badge/Python-3.11%20Asyncio-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11" />
  <img src="https://img.shields.io/badge/UI-PySide6%20%2F%20Qt6-41CD52?style=for-the-badge&logo=qt&logoColor=white" alt="PySide6 Qt6" />
  <img src="https://img.shields.io/badge/Security-AES--256--GCM-1E293B?style=for-the-badge" alt="AES-256-GCM" />
  <img src="https://img.shields.io/badge/Runtime-Windows%20x64%20%7C%20LDPlayer%209%2F14-0F172A?style=for-the-badge" alt="Windows LDPlayer" />
</div>

<br/>

## Tổng Quan Hệ Thống

**MiraiMind Automation Suite** (`CayKonMiraiMind` / `OnyxBotChat`) là nền tảng phần mềm desktop chuyên dụng được thiết kế theo kiến trúc **bất đồng bộ đa luồng (Asyncio)** kết hợp **nhân mã hóa xử lý hoàn toàn cục bộ (100% Offline Crypto & Session Engine)** — vận hành độc lập trên máy trạm Windows mà không phụ thuộc máy chủ trung gian bên ngoài.

Hệ thống tích hợp đồng bộ từ khâu khởi tạo và quản lý vòng đời tài khoản, nhận diện & đồng bộ ngữ cảnh địa lý (**GeoIP / Locale / Timezone**), điều phối môi trường giả lập **Android (LDPlayer 9 / 14)** được tinh chỉnh hiệu năng sâu, giao tiếp trực tiếp qua giao thức **Photon TCP IM**, đến cơ chế quản trị chiến dịch, hàng đợi tự động, kiểm soát rủi ro thông minh và tra cứu dữ liệu tập trung.

---

## Kiến Trúc Kỹ Thuật

```text
┌────────────────────────────────────────────────────────────────────────────┐
│                   PRESENTATION LAYER (PySide6 / Qt6 UI)                    │
│  Dark Slate Sidebar (5 Modules) • Live Topbar Pill • KPI Telemetry Cards   │
│  O(1) Row Patching • Batched Repaints • Ring-Buffer Console • Compact UI   │
├────────────────────────────────────────────────────────────────────────────┤
│                  ORCHESTRATION & ASYNC PIPELINE ENGINE                     │
│  Auto Full-Pipeline • Invitation Engine • Target Character Engagement      │
│  Job Queue Scheduler • Crash-Safe Checkpoints • Pre-Rent Gate & Cooldowns  │
├──────────────────────────────────────┬─────────────────────────────────────┤
│  OFFLINE CRYPTO & PROTOCOL LAYER     │  ANDROID / EMULATOR RUNTIME LAYER   │
│  • Local Signing (mdata / native_m)  │  • LDPlayer 9 & 14 Profiling        │
│  • MMUID v1/v3 & HData Synthesis     │  • 2048 MB RAM / 10 FPS / ASTC      │
│  • Free Photon TCP IM Provisioning   │  • Frida Activity Auto-Recovery     │
│  • AES-256-GCM Encrypted Bundle      │  • Low-Priority Host Scheduling     │
├──────────────────────────────────────┴─────────────────────────────────────┤
│                PERSISTENCE, NETWORK & OTA DELIVERY LAYER                   │
│  orjson Vault (~3ms I/O) • Static/Rotating Proxy Pool • SHA-Verified OTA   │
└────────────────────────────────────────────────────────────────────────────┘
```

---

## Các Chế Độ Vận Hành Chính

### 1. `AUTO TRỌN GÓI` — Quy Trình Tự Động Toàn Trình
Điều phối trọn vòng đời xử lý theo từng phiên tài khoản với cơ chế tối ưu chi phí và bảo vệ rủi ro nhiều lớp:
- **Ưu tiên tái sử dụng Kho nội bộ (`Vault Reuse First`):** Quét, phân tầng và khai thác tối đa tài khoản hợp lệ sẵn có trong kho trước khi phát sinh chi phí khởi tạo mới.
- **Đồng bộ GeoIP & Locale:** Tự động nhận diện quốc gia, múi giờ và mức thưởng quảng cáo thực tế theo từng node Proxy.
- **Chuẩn hóa tương tác & đánh thức hàng ngày (UTC+8):** Tự động cấp phát `imToken` miễn phí qua Photon IM và thực hiện chu trình tương tác bảo toàn số dư trước khi giao dịch.
- **Phân tầng độ tin cậy (Tier-Aware Routing):** Tự động phân biệt ngưỡng tài khoản `<= 100 kon` và `> 100 kon` để tối ưu tỷ lệ thành công trên từng phân khúc mục tiêu.

### 2. `CÀY MÃ MỜI` — Luồng Chiến Dịch Cách Ly Qua HTTPS Proxy
- Thực thi luồng đăng ký, tương tác đa phòng hội thoại tự nhiên và kích hoạt mã mời theo kiến trúc cô lập mạng hoàn toàn qua HTTPS Proxy (không rò rỉ IP gốc qua kết nối TCP ngoài luồng).
- Kiểm soát chính xác số lượng đang chạy (`success + in_flight <= target`), loại bỏ tình trạng vượt chỉ tiêu hoặc lãng phí tài nguyên thuê email.
- Tích hợp cơ chế dừng sớm khi mã mục tiêu chạm giới hạn hoặc phát sinh lỗi hạ tầng mạng (ví dụ HTTP `407 Proxy Authentication Required`), tự động lưu trạng thái để tiếp tục sau.

### 3. `NUÔI ACC CHAT CHAR` — Tương Tác Mục Tiêu Miễn Phí (`0 Kon • 0đ Mail`)
- Lấy danh sách tài khoản sạch trực tiếp từ kho cục bộ (hoặc nhóm tài khoản chỉ định thủ công) để tương tác trực tiếp với đúng **Link / ID Character miễn phí** do người vận hành cung cấp — **không cần mở giả lập LDPlayer, không phát sinh chi phí mail hay số dư**.
- Tự động xác minh trạng thái Character mục tiêu trước khi chạy (từ chối ngay Character thu phí hoặc đã ẩn/khóa để bảo vệ tuyệt đối số dư ví).
- Sắp xếp ưu tiên thông minh theo thứ tự tài khoản chưa tương tác với Character mục tiêu và chưa đánh thức trong ngày theo múi giờ chuẩn `UTC+8`, cập nhật trạng thái trực tiếp theo thời gian thực.

### 4. `HÀNG ĐỢI, LỊCH SỬ & TRA CỨU JOB` — Quản Trị & Truy Xuất Dữ Liệu
- **Hàng Đợi Tự Động (Job Queue):** Xếp lịch nhiều chiến dịch nối tiếp nhau, tự động chuyển đổi cấu hình và khởi chạy kế tiếp ngay khi hoàn thành mục tiêu trước đó.
- **Phục Hồi Sự Cố (Crash-Safe Resume):** Liên tục ghi nhận checkpoint; khi bị gián đoạn hoặc tắt đột ngột, hệ thống tự phát hiện và cho phép khôi phục chạy bù chính xác phần mục tiêu còn thiếu.
- **Tra Cứu Đa Chiều (`Tra Cứu Job`):** Tìm kiếm tức thì theo **Mã Mời**, **ID / Link Character**, **Album PID**, **Tên Character** hoặc **Email/UID**; tổng hợp KPI trực quan, trích xuất nhanh danh sách email (`Copy Email 1 chạm`), theo dõi và gỡ trạng thái **Creator Cooldown**, nháy đúp để nạp nhanh lại vào bảng Chiến Dịch.

---

## Cơ Chế Bảo Vệ & Tối Ưu Hiệu Năng Chuyên Sâu

| Hạng Mục | Cơ Chế Triển Khai |
| :--- | :--- |
| **Chống Lãng Phí Chi Phí Mail** | **Pre-Rent Gate** xác minh Character mục tiêu còn hoạt động và không nằm trong danh sách cooldown trước khi thuê email; lọc nghiêm ngặt tên miền hỗ trợ cổng thanh toán; hỗ trợ đa nhà cung cấp (`BambooMMO`, `OTPGmail`, `GmailVip`, `1TrieuMail`) với cơ chế xoay vòng Product ID & OTP tự động (`Graph API / IMAP XOAUTH2 / api999`). |
| **Bảo Toàn Tuyệt Đối Số Dư Ví** | Khóa cứng cơ chế kiểm tra số dư trước mọi thao tác chat (`Chat Guard`), ưu tiên tuyệt đối giao thức **Photon TCP miễn phí** với cấp phát `imToken` tự động, ngăn chặn triệt để các lời gọi API trả phí trừ nhầm số dư thật. |
| **Kiểm Soát Rủi Ro & Cooldown Tác Giả** | Đối chiếu chéo thông qua hệ thống **Canary 2 tầng** trước khi chạm vào mục tiêu chính; tự động phân loại lỗi phía tài khoản hay phía tác giả, kích hoạt **Creator Cooldown** lũy tiến (`6h → 24h → 72h`) và dừng sớm khi phát hiện bất thường chuỗi `ec=500` nhằm bảo vệ 100% tài khoản sạch trong kho. |
| **Hiệu Năng Giao Diện & Bộ Nhớ** | Kiến trúc giao diện **Dark Slate + Royal Blue** tối giản, chống giãn bố cục ở độ phân giải `1080p / 2K`, giới hạn kích thước hộp thoại thông báo chống tràn màn hình; cập nhật bảng tài khoản độ phức tạp `O(1)`, gộp vẽ theo lô (`batched repaint`), bộ đệm log vòng 300 dòng, đọc/ghi kho bằng `orjson` (`~3ms`) và tự động thu hồi RAM định kỳ. |
| **Tối Ưu Hóa Giả Lập LDPlayer** | Cấu hình nhẹ hóa chuyên sâu (`2048 MB RAM`, `10 FPS`, bật nén texture `ASTC`, tắt xoay/âm thanh, tắt tiến trình phụ không cần thiết, hạ ưu tiên CPU xuống `BELOW_NORMAL`), tích hợp cơ chế tự động khôi phục Activity (`ActivityThread`) và phục hồi tab khi treo. |
| **Cập Nhật OTA Chuẩn Xác** | Truy vấn trực tiếp commit SHA mới nhất từ GitHub API (loại bỏ hoàn toàn độ trễ cache CDN), chống hạ cấp nhầm phiên bản cục bộ, tự động tải gói mã hóa `onyx_bundle.enc` và khởi động lại mượt mà. |

---

## Yêu Cầu Hệ Thống & Triển Khai

### Yêu Cầu Môi Trường
- **Hệ điều hành:** Windows 10 / Windows 11 (`64-bit`).
- **Bộ nhớ RAM:** Tối thiểu `8 GB` (khuyến nghị `16 GB+` khi vận hành đồng thời `2–4` phiên bản LDPlayer).
- **Giả lập Android (chỉ cần cho chế độ xem quảng cáo):** **LDPlayer 9** hoặc **LDPlayer 14** (bật ADB Debugging & quyền Root).
- **Mạng / Proxy:** Hỗ trợ kết nối trực tiếp (`Direct IP`), **Proxy Tĩnh** (`host:port` hoặc `host:port:user:pass`) và **Proxy Xoay API** cho từng luồng cũng như riêng cho môi trường giả lập.

### Hướng Dẫn Cài Đặt Lần Đầu
1. Tải gói phát hành đầy đủ (`.zip` chứa runtime và tệp thực thi) tại mục **[Releases](https://github.com/dangtrantran/my-fist-project/releases)** của repository và giải nén vào thư mục cố định (ví dụ `C:\Tools\MiraiMindSuite`).
2. Trường hợp nâng cấp thủ công từ mã phát hành mới nhất trên nhánh `main`, sao chép đè các tệp trong danh mục `files` của `version.json` vào cùng thư mục cài đặt.
3. Khởi chạy ứng dụng qua **`CayKonMiraiMind.exe`** hoặc **`Onyx_Bot_Chat.bat`**.
4. Khi có phiên bản mới, chọn **Kiểm tra cập nhật** ở góc dưới thanh điều hướng để hệ thống tự động tải và áp dụng bản vá mới nhất.

---

## Ghi Chú Bảo Mật & Phân Phối

- Phần lõi nghiệp vụ được đóng gói và phân phối dưới dạng mã byte biên dịch được mã hóa **AES-256-GCM** (`onyx_bundle.enc`), đi kèm bộ nạp gọn nhẹ (`onyx_bot_chat_ui.py`).
- Toàn bộ dữ liệu nhạy cảm cục bộ (`onyx_pool_vault.json`, `onyx_mail_settings.json`, `onyx_proxy_settings.json`, lịch sử và checkpoint) được loại trừ hoàn toàn khỏi kho lưu trữ thông qua `.gitignore` và chỉ lưu trữ ngoại tuyến trên máy người vận hành.

---

<div align="center">
  <b>Maintained by <a href="https://github.com/dangtrantran">Dang Tran</a></b> • <i>Vibe Coding • C++ • Python • Java</i>
</div>
