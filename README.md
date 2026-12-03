# ⚡ Cày Kon MiraiMind — by Đăngđz

Tool tự động tạo tài khoản Gmail, nhận diện GeoIP, cày quảng cáo AdMob trên LDPlayer, nuôi chat cơ bản miễn phí (`chat_basic`) và mua Album / Mở khóa Char trên **MiraiMind** — chạy **100% offline trên máy** không phụ thuộc server ngoài.

---

## ✨ Tính Năng Chính

- **100% Offline Crypto Engine (`local_miraimind_rpc.py`):** Tự ký/giải mã `mdata`, `native_m`, `decrypt_response`, `MMUID v1 (101/107)` ngay trên máy.
- **5 Chế Độ Chạy Linh Hoạt:**
  1. **⚡ Auto Trọn Gói:** Tạo Acc ➜ GeoIP ➜ Cày QC ➜ Chat Nuôi ➜ Mua Album / Mở Khóa Char ➜ Đạt đủ tổng Kon mục tiêu.
  2. **🎬 Bước 1:** Tạo Gmail mới ➜ Cày Full QC ➜ Lưu Kho Riêng (`onyx_pool_vault.json`).
  3. **💬 Bước 2:** Nuôi chat 10–15 câu trên acc trong Kho.
  4. **🛒 Bước 3:** Mua Album / Mở khóa Char từ Kho đã nuôi.
  5. **🔥 Phụ Trợ:** Bơm khách mới (Guest).
- **♻️ Rà Soát Kho Thông Minh:** Tùy chọn tự quét nhanh các acc sẵn có trong Kho đủ kẹo & còn lượt mua để mua hết trước khi tạo acc mới.
- **💬 Chat Cơ Bản Không Mất Kẹo (`chat_basic`):** Tự động ép chế độ chat về `chat_basic` (miễn phí) trước khi nuôi chat cho mọi loại acc.
- **🎯 Bộ Đếm Thực Nhận Chuẩn:** Tính điểm mục tiêu theo số kon thực nhận (`1/2` giá mua) và cho phép tùy chỉnh ô `Số Kon` tự do không bị ép theo link.
- **📱 Tối Ưu & Tự Phục Hồi LDPlayer:** Tự ép cấu hình nhẹ (`360x640`, `160 DPI`, `30 FPS`, tắt tiếng, tắt animation Android, whitelist pin) và tự khởi động lại tab LDPlayer nếu bị treo/crash.
- **📊 Quản Lý Kho & Job Đã Làm:** Theo dõi bảng tài khoản, tab **Job Đã Làm Theo Char ID** (`onyx_job_history.json`), tự động lưu tiến độ khi đóng tool (`closeEvent`).
- **⬆️ Auto-Update từ GitHub:** Tự kiểm tra `version.json` trên GitHub khi mở tool (hoặc bấm nút `⬆️ Update`), tải bản mới và khởi động lại.

---

## 🛠️ Cài Đặt Cho Máy Mới (Lần Đầu)

1. Tải bản phát hành đầy đủ (`.zip` chứa `TTMTool.exe` + runtime) tại mục **Releases** của repo này (do file `.exe` > 100MB nên được đặt trong Releases), giải nén vào một thư mục (ví dụ `C:\Tools\CayKonMiraiMind`).
2. Hoặc nếu đã có sẵn `TTMTool.exe`, chỉ cần clone/tải toàn bộ file code từ repo đè vào cùng thư mục.
3. Cài đặt **LDPlayer 9 / 14** (bật ADB debug & Root).
4. Mở **`Onyx_Bot_Chat.bat`** (hoặc `TTMTool.exe`) để chạy giao diện.

---

## 📖 Hướng Dẫn Nhanh & Mẹo Chạy Ổn Định

- **Mail Provider:** Nhập API Key của `BambooMMO.com` / `OTPGmail.net` / `GmailVip.vn` / `1TrieuMail.com` (khâu thuê mail chạy thẳng Direct IP để tránh timeout).
- **Proxy Nước Ngoài (ví dụ TW +12 kon/QC):**
  - Nếu dùng ProxyEmpire hoặc proxy xoay, **không gắn `-sid-...`** cố định để mỗi luồng tự xoay sang IP sạch mới (tránh dính AdMob `no fill / frequency cap` khi nhiều acc dùng chung 1 IP).
  - Định dạng: `host:port` hoặc `host:port:user:pass`.
- **Cập nhật tự động:** Khi mở tool sẽ tự kiểm tra `version.json` trên GitHub; nếu có phiên bản mới chỉ cần bấm **Yes** để tool tự tải và khởi động lại.

---

## 👤 Tác Giả

- **Đăngđz**
- Repository: https://github.com/dangtrantran/my-fist-project
