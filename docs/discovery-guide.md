# Giai đoạn 0 — Hướng dẫn bắt API app Vinhomes Resident (Windows)

Mục tiêu: bắt được 3 luồng request của app để dựng sniper — **đăng nhập**, **lấy danh sách
sân/khung giờ**, **đặt sân**. Ghi kết quả vào [`api_notes.md`](api_notes.md).

Toàn bộ chạy trên **PC Windows** bằng giả lập Android → dễ cài chứng chỉ và bypass SSL
pinning, không cần điện thoại thật, không cần root máy thật.

> Ước lượng thời gian: 1–2 tiếng nếu lần đầu cài công cụ. Cứ làm tuần tự, kẹt bước nào nhắn tôi.

---

## 0. Cài công cụ (một lần)

| Công cụ | Cách cài | Ghi chú |
|---------|----------|---------|
| **Android Studio** | https://developer.android.com/studio | Để tạo emulator + có sẵn `adb`, `emulator` |
| **Python 3.11+** | https://python.org | Đã có nếu bạn chạy được tool |
| **mitmproxy** | `pip install mitmproxy` | Cho `mitmweb` (giao diện web xem traffic) |
| **frida-tools + objection** | `pip install frida-tools objection` | Chỉ cần nếu app có SSL pinning |

Thêm vào PATH (nếu chưa): thư mục `platform-tools` (chứa `adb.exe`) và `emulator` của
Android SDK — thường ở `C:\Users\<bạn>\AppData\Local\Android\Sdk`.

Kiểm tra:
```powershell
adb version
emulator -version
mitmweb --version
```

---

## 1. Tạo emulator ROOT được (quan trọng)

Trong Android Studio → **Device Manager** → **Create Device**:

1. Chọn máy: **Pixel 6** (hoặc bất kỳ).
2. Chọn System Image: chọn tab **x86 Images**, lấy bản có label **"Google APIs"**
   (KHÔNG phải **"Google Play"**). Ví dụ: *API 30 (Android 11) — Google APIs — x86_64*.
   - ⚠️ Bản "Google Play" **không** cho `adb root`. Bắt buộc lấy bản "Google APIs".
3. Đặt tên AVD → Finish.

Khởi động emulator, kiểm tra root:
```powershell
adb root
# Kỳ vọng: "restarting adbd as root" hoặc "adbd is already running as root"
```
Nếu báo *"adbd cannot run as root in production builds"* → bạn đã lỡ chọn image "Google
Play". Tạo lại AVD với image "Google APIs".

---

## 2. Chạy mitmproxy + trỏ proxy cho emulator

**Cách A (khuyến nghị) — bật proxy khi khởi động emulator:**
```powershell
# Terminal 1: chạy mitmweb (mở giao diện xem traffic ở http://127.0.0.1:8081)
mitmweb --listen-port 8080

# Terminal 2: khởi động emulator kèm proxy (thay <TÊN_AVD> bằng tên bạn đặt)
emulator -avd <TÊN_AVD> -writable-system -http-proxy 127.0.0.1:8080
```
`-writable-system` để bước 3 ghi được CA cert vào system store.

Kiểm tra proxy hoạt động: mở Chrome trong emulator vào `http://mitm.it` → nếu thấy trang
mitmproxy nghĩa là traffic đã đi qua proxy.

---

## 3. Cài CA cert của mitmproxy vào SYSTEM store

Android 7+ không tin CA do người dùng cài; phải nhét vào **system store**. Script:

```powershell
adb root
adb remount

# Lấy đường dẫn CA của mitmproxy (Windows thường ở đây)
$cert = "$env:USERPROFILE\.mitmproxy\mitmproxy-ca-cert.cer"

# Android nhận diện CA theo hash tên file. Tính hash:
# (cần openssl — có sẵn trong Git for Windows: "C:\Program Files\Git\usr\bin\openssl.exe")
$hash = & openssl x509 -inform PEM -subject_hash_old -in $cert -noout
Copy-Item $cert "$hash.0"

adb push "$hash.0" /system/etc/security/cacerts/
adb shell chmod 644 /system/etc/security/cacerts/$hash.0
adb reboot
```

Sau khi reboot: **Settings → Security → Trusted credentials → System** phải thấy
"mitmproxy". Từ đây HTTPS thường của app sẽ giải mã được trong mitmweb.

> Nếu `adb remount` lỗi: chạy `adb disable-verity` rồi `adb reboot`, sau đó `adb root` +
> `adb remount` lại.

---

## 4. Cài app Vinhomes Resident

1. Tải APK `com.vinhomes.resident` từ APKPure hoặc APKMirror (bản mới nhất).
2. Cài:
   ```powershell
   adb install duong-dan-den-file.apk
   ```
   (Nếu là `.apks`/`.xapk` nhiều file → dùng `adb install-multiple *.apk` sau khi giải nén.)
3. Mở app.

---

## 5. Nếu app KHÔNG kết nối được → bypass SSL pinning

Dấu hiệu pinning: app báo lỗi mạng / không đăng nhập được, và trong mitmweb thấy dòng
**đỏ** kiểu `Client TLS handshake failed` cho host của Vinhomes.

Bypass bằng Frida + objection:

```powershell
# 5a. Tải frida-server đúng kiến trúc emulator (x86_64) từ
#     https://github.com/frida/frida/releases  (file frida-server-*-android-x86_64.xz)
#     Giải nén ra file "frida-server".

adb root
adb push frida-server /data/local/tmp/
adb shell chmod 755 /data/local/tmp/frida-server
adb shell "/data/local/tmp/frida-server &"   # để nó chạy nền

# 5b. Ở terminal khác, tắt pinning rồi mở app:
objection -g com.vinhomes.resident explore
# Trong prompt objection gõ:
android sslpinning disable
```
Giữ objection mở, thao tác trong app. Giờ traffic sẽ hiện trong mitmweb.

> Nếu vẫn không được: nhắn tôi kèm ảnh chụp lỗi trong mitmweb — có thể app dùng pinning
> kiểu khác, cần script Frida riêng.

---

## 6. Bắt 3 luồng request (phần quan trọng nhất)

Mở **mitmweb** (http://127.0.0.1:8081). Lọc theo host của Vinhomes cho gọn (gõ host vào ô
Search). Thao tác trong app và ghi lại:

### Luồng A — Đăng nhập
- Trong app: đăng xuất (nếu đang đăng nhập) rồi **đăng nhập lại bằng SĐT + mật khẩu**.
- Tìm request POST kiểu `/login` / `/auth` / `/token`. Ghi:
  - URL đầy đủ, method, request **body** (JSON gì).
  - Response: token nằm ở field nào (`access_token`, `token`, `data.accessToken`…),
    có `refresh_token` không, thời hạn (`expires_in`).

### Luồng B — Danh sách sân & khung giờ
- Trong app: vào mục **đặt sân cầu lông**, chọn ngày, xem các khung giờ.
- Tìm các request GET trả về danh sách. Ghi:
  - Endpoint lấy **danh sách sân/tiện ích** (mã `facilityId`/`utilityId`…).
  - Endpoint lấy **khung giờ theo ngày** (`slotId`, giờ bắt đầu/kết thúc, còn trống?).
  - Các tham số ngày/giờ truyền thế nào (format `YYYY-MM-DD`? timestamp?).

### Luồng C — Đặt sân (quan trọng nhất)
- Trong app: **đặt thật 1 khung giờ trống bất kỳ** (chọn khung ít người, giờ xấu để không
  tốn tiền/không tranh với ai).
- Tìm request **POST** tạo booking. Ghi **đầy đủ**:
  - URL, method.
  - **Toàn bộ header** (copy hết — đặc biệt `Authorization`, và bất kỳ header lạ:
    `x-device-id`, `x-signature`, `x-timestamp`, `x-api-key`, `user-agent`…).
  - **Toàn bộ body** (payload JSON: facilityId, courtId, slotId, date, số người…).
  - Response khi thành công trông thế nào (để tool biết lúc nào "trúng").

---

## 7. ⚠️ Kiểm tra 2 thứ QUYẾT ĐỊNH tính khả thi

Khi xem luồng C, để ý:

1. **Có chữ ký request (signature) không?**
   - Dấu hiệu: header hoặc body có field kiểu `signature`, `sign`, `hmac`, `x-sign`, hoặc
     một chuỗi hex/base64 dài **thay đổi mỗi request** dù nội dung gần giống nhau.
   - Nếu **CÓ** → không thể replay HTTP thuần; phải trích thuật toán ký (khó). Khi đó ta sẽ
     cân nhắc phương án dự phòng: **tự động hoá giao diện app trên emulator (Appium)**.
   - Nếu **KHÔNG** (chỉ cần `Authorization: Bearer <token>`) → tuyệt vời, sniper HTTP thuần chạy ngon.

2. **Có captcha / OTP xen vào lúc đặt không?**
   - Nếu bước đặt sân đòi OTP/captcha → cần xử lý riêng, báo tôi.

👉 **Hãy chụp màn hình luồng C (headers + body) gửi tôi, hoặc điền vào `api_notes.md`.**
Chỉ cần 2 câu trả lời trên là tôi biết build được sniper HTTP thuần hay phải đổi hướng.

---

## 8. Xong thì làm gì

Điền tất cả vào [`api_notes.md`](api_notes.md) (có sẵn mẫu). Sau đó báo tôi — tôi hoàn thiện
`auth.py` / `catalog.py` / `booking.py` và chúng ta test luồng đặt thử ngay.

> 🔒 Lưu ý bảo mật: **đừng commit token/mật khẩu thật** vào git. Khi gửi tôi ảnh chụp, có
> thể che bớt vài ký tự giữa của token — tôi chỉ cần biết *cấu trúc*, không cần giá trị thật.
