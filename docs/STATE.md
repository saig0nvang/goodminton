# STATE.md — Trạng thái tiến trình & cách khôi phục (cập nhật 2026-10-26)

Tài liệu này để **tiếp tục nhanh ở phiên sau** mà không phải dựng lại từ đầu.

---

## Tổng quan: tool đang ở đâu

✅ **TOOL ĐẶT ĐƯỢC SÂN QUA API THUẦN (2026-10-27).** Nguyên nhân 1321 đã giải: **thiếu phễu
`ticket-info` + `total-point` trước khi POST đặt**. Fix đã tích hợp vào `catalog.py` +
`booking.py::make_resolve_book_attempt` (gọi phễu trước mỗi `book`). Xác minh end-to-end bằng
chính code sniper: đặt được txn 5604120 (get-by-transaction = status R). Không cần app/Frida/
token reCAPTCHA/AppCheck/fingerprint. Chi tiết: [api_notes.md](api_notes.md) mục 4·0.

Đã LOẠI dứt khoát: `cs` (khớp byte app), TLS fingerprint (JA3 khớp vẫn 1321), reCAPTCHA/App
Check (app không gửi), login/session (request giống hệt). Thủ phạm duy nhất = phễu.

Cấu hình thật: `mode=http`, `transport=dart`, `booking_tokens=none`, `open_time=08:30`,
`auto_schedule=on`. ⚠️ Giữ target HẸP (1 giờ + khu cụ thể) để không trip rate-limit lúc
resolve (xem api_notes 4·0). Code `mode="ui"` (`app/ui_driver.py`,`app/ui_booking.py`) còn đó
nhưng KHÔNG dùng (fix thuần API đã đủ).

Đã chứng minh với server thật `https://vh.vinhomes.vn/api/vhr`:
- ✅ Login (`auth.py`), lấy sân + khung giờ (`catalog.py`)
- ✅ Khôi phục `UtilityRepository.cs` từ APK 1.6.0 — dịch ngược `0x15083d0`/`0x15085b0`
  khớp từng bước với `app/checksum.py` + 1 vector capture → `cs` ĐÚNG, không phải thủ phạm.
- ✅ Dry-run pipeline sniper end-to-end (login → đo offset → resolve → bắn T-0)
- ✅ Đường UI test thật trên emulator: prestage về Danh sách tiện ích, tap 'Sân cầu lông',
  nhận diện đúng chặn 08:30–17:30 → retryable. 3 màn giữa (ngày/giờ/sân) chốt selector LIVE
  trong khung 08:30–17:30 (sáng mai) vì app chặn vào ngoài giờ.
- ❗ Đặt thật bằng tool CHƯA chạy được 1 lần trọn vẹn (quota 1 sân/ngày đã dùng cho 27/10).
- ✅ Lớp kết nối BoringSSL qua `curl_cffi` tới được JSON API; Python/OpenSSL bị Cloudflare
  challenge ở đường dẫn booking trong lần kiểm tra 2026-10-26.
- ✅ Phiên đăng nhập lưu mã hoá `.session.enc`; `/api/preflight` chỉ đọc sân theo cấu hình.

Môi trường hiện tại là Linux. Android CLI, REA, SDK, emulator và đầu ra phân tích ở
`.local-tools/` và `.analysis/` (đều bỏ qua trong git). Các bước Windows bên dưới là
ghi chép của môi trường cũ. Emulator API 30 đang được thử với software emulation vì
máy chưa có `/dev/kvm`; cần kiểm tra độ ổn định trước khi dùng cho luồng vận hành.

---

## Việc còn lại

0. ⚠️ **BÀI HỌC 2026-07-11:** đường đút mã cứng (`resolve_options_fast`) bị **930 "hết chỗ"
   OAN** cho 18:00 dù slot còn trống (đặt tay qua app OK ngay sau). Đã bật mặc định
   `live_resolve=True` → lúc bắn gọi `booking-time+places` lấy ID + trạng thái trống THẬT.
   Xem api_notes.md mục 4f. Lần test tới PHẢI chạy với `live_resolve=True`.
1. **Test đặt thật** khi tài khoản còn quota (ngày chưa đặt sân nào): cấu hình mục tiêu +
   giờ bắn trên Web UI → START → xác nhận đặt được (với resolve live).
2. ✅ **ĐÃ XÁC NHẬN (2026-07-23):** slot ngày mai mở đúng **8:30 sáng** — `open_time=08:30`
   mặc định là chính xác. Mục tiêu người dùng: khu **Tonkin** (1 sân, VHSMC_CL06).

---

## Hạ tầng bắt API — CÁCH KHÔI PHỤC (khi cần bắt thêm traffic)

Máy ảo/proxy/iptables **mất khi tắt máy hoặc reboot VM**; cert trong /system thì bền.
Các đường dẫn công cụ trên máy này:
- adb: `%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe`
- emulator/gmtool: `C:\Program Files\Genymobile\Genymotion\gmtool.exe`
- VBoxManage: `C:\Program Files\Oracle\VirtualBox\VBoxManage.exe`
- mitmdump/mitmweb: `C:\Users\speed\anaconda3\Scripts\`
- Genymotion VM tên: **"Custom Phone"** (Android 11 x86_64), device adb: `192.168.56.101:5555`
- Host IP cho proxy (VirtualBox host-only adapter #2): **`192.168.56.2`**, cổng mitmproxy `8080`
- Cert hash đã cài: `c8750f0d.0` (từ `%USERPROFILE%\.mitmproxy\mitmproxy-ca-cert.cer`)

**Các bước khôi phục (chạy trong PowerShell):**
```powershell
$adb="$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
$gm="C:\Program Files\Genymobile\Genymotion\gmtool.exe"
# 1. Bat VM (Hyper-V phai dang TAT: bcdedit hypervisorlaunchtype off + da restart)
& $gm admin start "Custom Phone"
& $adb connect 192.168.56.101:5555
# 2. Root + them lai iptables DNAT (bat traffic Flutter/Dart)
& $adb root; & $adb connect 192.168.56.101:5555
& $adb shell "iptables -t nat -A OUTPUT -p tcp --dport 443 -j DNAT --to-destination 192.168.56.2:8080"
# 3. Chay mitmdump ghi capture
Start-Process "C:\Users\speed\anaconda3\Scripts\mitmdump.exe" -ArgumentList "--listen-host","0.0.0.0","--listen-port","8080","-w","$env:TEMP\cap.mitm" -WindowStyle Hidden
# 4. Thao tac tren app (cua so Genymotion) -> traffic vao $env:TEMP\cap.mitm
```

**⚠️ Nếu houdini bị mất sau factory reset** (app Flutter crash "libflutter.so"): cài lại từ
`%USERPROFILE%\Downloads\Genymotion_A11_libhoudini-main.zip` — push `system/bin|lib|lib64`
vào /system + sửa build.prop (`ro.dalvik.vm.native.bridge=libhoudini.so`, abilist thêm
arm64-v8a...) rồi restart VM qua Genymotion (KHÔNG `adb reboot`). Chi tiết ở api_notes.md
mục 6. LƯU Ý: build.prop có thể bị init "already set" — hiện app đã chạy được nên houdini
đang OK; chỉ làm lại nếu app crash thiếu thư viện.

**Đọc capture (che thông tin nhạy cảm):**
```bash
PYTHONIOENCODING=utf-8 <anaconda>/Scripts/mitmdump.exe -n -r <file.mitm> -s scripts/dump_redacted.py -q
```

---

## Điểm quan trọng đã học (đừng quên)

- **Flutter/Dart bỏ qua proxy hệ thống Android** → phải dùng iptables DNAT, không dùng
  `settings put global http_proxy` (cái đó chỉ bắt được traffic Java/Firebase).
- **Android Studio emulator crash** trên máy này (WHPX/GPU) → dùng **Genymotion** thay thế.
- **Phải tắt Hyper-V** để VirtualBox/Genymotion chạy tăng tốc phần cứng (nếu không cực chậm).
  Bật lại: `bcdedit /set hypervisorlaunchtype auto` + restart (để dùng lại Docker/WSL).
- **KHÔNG in mật khẩu/token/SĐT ra transcript** — dùng `scripts/dump_redacted.py` (che
  hoàn toàn). Đã từng lỡ lộ SĐT 1 lần do thiếu keyword, đã vá.
- Tài khoản test: căn hộ I2.1106, Vinhomes Smart City (areaId 8). utilityId sân cầu lông = 78.
