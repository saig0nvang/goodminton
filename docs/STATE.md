# STATE.md — Trạng thái tiến trình & cách khôi phục (cập nhật 2026-07-05)

Tài liệu này để **tiếp tục nhanh ở phiên sau** mà không phải dựng lại từ đầu.

---

## Tổng quan: tool đang ở đâu

Tool **đã hoàn thiện code + test thật thành công** ở mọi bước TRỪ phát đặt sân thật cuối
cùng (bị chặn vì tài khoản đã hết quota 1 sân/ngày hôm nay). Xem [README.md](../README.md)
và [api_notes.md](api_notes.md) để biết chi tiết.

Đã chứng minh với server thật `https://vh.vinhomes.vn/api/vhr`:
- ✅ Login (`auth.py`), lấy sân + khung giờ (`catalog.py`)
- ✅ Server **KHÔNG kiểm field chữ ký `cs`** (bỏ hẳn field vẫn xử lý) → không cần reverse-engineer
- ✅ Dry-run pipeline sniper end-to-end (login → đo offset → resolve → bắn T-0)
- ⏳ **Chưa test:** phát POST `customer-utility/booking` thành công thật (cần ngày còn quota)

---

## Việc còn lại

1. **Test đặt thật** khi tài khoản còn quota (ngày chưa đặt sân nào): cấu hình mục tiêu +
   giờ bắn trên Web UI → START → xác nhận đặt được.
2. **Xác nhận thời điểm slot ngày mai "mở"** để đặt `fire_at` (giả thuyết: 8:30 sáng).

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
