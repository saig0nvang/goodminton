# HANDOFF — tiếp tục ở session mới (cập nhật 2026-10-27 ~11:00 ICT)

> Đọc file này đầu tiên. Khi xung đột với STATE.md/api_notes.md cũ, tin file này (mới hơn).

Branch: `redesign-booking-ui`.

## ✅✅ 1321 ĐÃ GIẢI — TOOL ĐẶT ĐƯỢC QUA API THUẦN (2026-10-27)

**Nguyên nhân:** POST đặt phải đi sau phễu **`ticket-info` + `total-point`** (như app); thiếu →
1321. **Fix đã code + test end-to-end** (txn 5604120 đặt bằng chính `make_resolve_book_attempt`,
verify status R). Không cần app/Frida/token/fingerprint.
- Code: `catalog.ticket_info/total_point` + `BookingOption.place_utility_id` + phễu trong
  `booking.py::make_resolve_book_attempt`. Tests 31/31 pass.
- Config thật: mode=http, transport=dart, open_time=08:30, auto_schedule=on, booking_tokens=none.
- ⚠️ **Giữ target HẸP** (1 giờ + khu cụ thể) — target rộng làm resolve gọi places/classifies
  quá 3/60s → trip rate-limit → 1321 oan. Chi tiết: api_notes.md mục 4·0.
- ✅ **Nút hủy sân đã thêm** (2026-10-27): `Booking.cancel(bookingId)` + `POST /api/cancel`
  + nút "Hủy sân đã đặt" trên web. Hủy = `POST cancel-booking-with-otp {"id": bookingId}`,
  KHÔNG cần OTP cho sân 0đ. Xác minh end-to-end: đặt→hủy→status C. Booking test đã hủy sạch,
  quota trống. Tests 32/32 pass.
- Việc còn lại (tùy chọn): dọn code UI/Frida (`ui_driver.py`,`ui_booking.py`,`booking_tokens.py`,
  `android_booking_tokens.js`) — không còn cần. Phần dưới là ghi chép điều tra cũ (đã lỗi thời).

**Cập nhật mới hơn:** đọc [api-investigation.md](api-investigation.md). Đã sửa lỗi
`AppConfig.load()` bỏ mất `transport`; đã lấy được token reCAPTCHA mới bằng SDK trực
tiếp, không bấm UI; đã thêm `booking_tokens=android` + `/api/booking-readiness`.
Đã đo TLS từ app thật và dựng `transport=dart` khớp JA3/ALPN/signature algorithms/
supported versions, kiểm tra gói tin thật. GET user/me 200; booking-time ngoài giờ 1059.
Đường HTTP chưa xác nhận đặt thành công. `native` dùng OpenSSL, không khớp Dart.

---

## ▶️ SÁNG MAI CHẠY GÌ (đã lên sẵn kịch bản — chỉ cần OK 1 phát)

**Trong khung 08:30–17:30**, chạy một lệnh:

```
.analysis/mai.sh                 # test: chrome (control) → dart (H1 fix)
.analysis/mai.sh --with-tokens   # thêm giai đoạn Frida token (H2)
.analysis/mai.sh --area ""       # nhận BẤT KỲ sân trống (dễ trúng hơn khi test)
```

Script `.analysis/run_1321_test.py` sẽ: login (transport dart) → resolve sân trống (in ra) →
**HỎI 'yes'** → POST đặt thật theo từng giai đoạn, **DỪNG NGAY khi đặt được**:
1. `chrome` (control) — kỳ vọng 1321, xác nhận baseline vẫn lỗi (fail KHÔNG tốn quota).
2. `dart` (H1) — JA3 đã khớp app. **Đặt được ⇒ 1321 do fingerprint, GIẢI thuần API.** 🎯
3. `dart+tokens` (H2, chỉ khi `--with-tokens`) — nhồi reCAPTCHA/App Check rút từ app qua Frida.

An toàn: phát FAIL (1321/930) không tốn quota; chỉ phát THÀNH CÔNG mới dùng hết quota 1
sân/ngày rồi dừng. Giãn 35s/phát để né rate-limit; tự resolve lại mỗi phát. Ngoài khung giờ
script tự từ chối (tránh 1059 vô nghĩa). Cuối cùng in KẾT LUẬN (H1/H2/khác) + bước kế.

⚠️ Dùng script NÀY để test, **đừng đồng thời bấm START trên web UI** (tránh 2 phiên đặt đua nhau).
Nếu muốn sân CỤ THỂ, truyền `--hour`/`--area`/`--court`; mặc định lấy từ `config.json` target.
Không xem các kết luận “nguyên nhân gốc đã chắc chắn” trong ghi chép cũ là bằng chứng.

---

## TL;DR — hướng CHỐT: tool gọi API (KHÔNG lái app). 1321 còn 1 phép thử quyết định sáng mai.

**User đã chốt: giữ đường HTTP/API, không dùng app thật.** (`config.sniper.mode="http"`.)
Code UI (`app/ui_driver.py`, `app/ui_booking.py`, `_run_ui_session`) GIỮ LẠI nhưng KHÔNG dùng.

### Nguyên nhân 1321 — 2 giả thuyết còn lại (đã loại cs/token/device-id)
- `cs` ĐÚNG tuyệt đối (dịch ngược khớp `app/checksum.py`), token trùng app, device-id trùng.
- Server nhận request tool tới tận lớp nghiệp vụ: ngoài giờ trả **1059**, login/GET trả 200.
  → 1321 là kiểm tra CÓ ĐIỀU KIỆN, chỉ bật ở POST đặt sân (có thể chỉ khi request lẽ ra hợp lệ).
- **(H1) Fingerprint mâu thuẫn** — tool gửi UA `Dart/3.12` NHƯNG TLS giả-Chrome + HTTP/2
  (curl_cffi). App thật là Dart: TLS thường + HTTP/1.1 + UA Dart (nhất quán). Bot-check ở
  endpoint đặt sân có thể gắn cờ "bất thường" = 1321. **FIX được thuần API.**
- **(H2) Attestation** — binary nhét `appCheckToken`+`recaptchaEnterprise` (App Check +
  reCAPTCHA Enterprise) vào request đặt (chỉ bỏ khi rỗng). Nếu server BẮT BUỘC token này và
  app sinh non-rỗng → thuần-API-không-app khó khả thi (reCAPTCHA token ngắn hạn, cần app sinh).

### Bằng chứng mới tối nay (2026-10-26), KHÔNG tốn quota
- ✅ **httpx TLS THƯỜNG qua được Cloudflare** cho GET (200, cả HTTP/2 lẫn HTTP/1.1, không
  challenge). ⇒ giả-Chrome KHÔNG cần thiết nữa → có thể khớp app bằng transport "native".
- ❌ POST đặt sân ngoài khung 08:30–17:30 luôn trả **1059** → KHÔNG thể test 1321 tối nay.

### Đã DỰNG tối nay (ứng viên sửa H1, thuần API)
- `app/client.py::make_client(transport_mode=...)`: thêm **"native"** = httpx/OpenSSL +
  HTTP/1.1 (giống app Dart). `AppConfig.transport` ("chrome"|"native"), đã wire vào mọi
  make_client trong `app/main.py`. Smoke test native: GET user/me → 200 HTTP/1.1. ✅
- Tests 17/17 PASS: `PYTHONPATH="$PWD" .venv/bin/python -m unittest discover -s tests`

---

## LÀM SÁNG MAI (trong khung 08:30–17:30 — bắt buộc, vì ngoài giờ chỉ nhận 1059)

### Bước 1 — Phép thử A/B KHÔNG tốn quota (chrome vs native) trên 1 slot ĐÃ FULL
```
PYTHONPATH="$PWD" .venv/bin/python .analysis/probe_transport_1321.py <placeId_slot_FULL> 08:00 <ngày>
```
Chọn slot VALID NHƯNG ĐÃ KÍN (để không đặt thật). Đọc kết quả:
- chrome=1321 & native=930  → **H1 đúng, fingerprint là thủ phạm** → sang Bước 2 (native).
- cả hai=930                → H1 sai ở slot full; 1321 chắc do **H2 attestation** → Bước 3.
- cả hai=1321               → cờ bất thường bật bất kể → soi thêm header/thứ tự header.

### Bước 2 — Nếu H1: đặt THẬT bằng native (tiêu 1 quota — đây là mục tiêu)
`config.transport="native"` rồi chạy sniper (web UI START, hoặc `app.booking` trực tiếp) cho
slot CÒN TRỐNG. Nếu ra transactionId → **1321 GIẢI, tool thuần API hoạt động.** 🎉

### Bước 3 — Nếu H2: bắt request đặt THẬT của app rồi đối chiếu/nhồi token
Vấn đề cũ: POST đặt của app ĐI THẲNG, không qua proxy (IPv6/last-mile) nên chưa bắt được.
Phải ép app qua `.analysis/mobile_proxy.py` (:8443):
- iptables DNAT hiện chỉ bắt 104.18.4.11/.5.11 (IPv4). App lọt qua **IPv6** (2606:4700::6812:*).
- Ép IPv4 cho riêng host Vinhomes: chặn IPv6 tới các IP đó cho uid app (10167), vd:
  `adb shell su 0 ip6tables -A OUTPUT -d 2606:4700::6812:40b -j REJECT` (+ ::6812:50b) —
  LƯU Ý ip6tables `nat` không có; dùng bảng `filter` REJECT để buộc fallback IPv4 → DNAT bắt.
- Sau khi bắt được `native-booking-body.json` + headers: xem có `appCheckToken`/`recaptcha`
  không, ĐẶT Ở ĐÂU (body hay header), độ dài/định dạng. Rồi nhồi vào `app/booking.py::book`
  (thêm field vào body khi non-rỗng). Token ngắn hạn → app phải sinh ngay trước khi bắn:
  cân nhắc Frida hook getTokens (lưu ý app chạy x86_64, offset ARM ở .analysis KHÔNG dùng
  trực tiếp — hook theo lớp Java reCAPTCHA/AppCheck: `MethodChannelRecaptchaEnterprise`,
  `firebase_app_check`).
- ⚠️ Nếu H2 đúng và token bắt buộc: **thuần-API-không-app là bất khả thi** — phải có app
  chạy nền sinh token (không lái UI, chỉ mint). Báo user để quyết.

---

## Hạ tầng (lúc bàn giao)
- Emulator `emulator-5554` (API 30, có Play Store+GMS), app Vinhomes 1.6.0 đã đăng nhập, đồng
  hồ == host. uvicorn `app.main:app`@8000, mitmproxy@8443 (chưa bắt được POST đặt của app).
- CLI: `.local-tools/android`, `.local-tools/platform-tools/adb`.
- `.session.enc`: token tool đã login mới tối nay (24h). `config.json`: mode=http,
  transport=chrome (đổi "native" để test H1), target 78/2026-10-27/08:00/[Tonkin,S1].

## Dữ liệu tham chiếu
- `verified-native-booking.json` (app đặt 27/10, booking_id 2465908) · `live-booking-result.json`
  (tool 1321) · `official-common-headers.enc` (headers app, KHÔNG phải của POST đặt) ·
  disasm `annotated-0x1507b54/.._dcc/..83d0/..85b0.asm`, `cs-pool.json`.
- api_notes.md **mục 4·0** = phân tích đầy đủ 1321. STATE.md = tổng quan.

## Việc phụ (không chặn)
- `docs/apk-analysis.md` CÓ tồn tại → docstring `checksum.py` trỏ nó là ĐÚNG.
- `tests/__init__.py` đã thêm (unittest discover chạy được).
