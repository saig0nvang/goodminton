# api_notes.md — Kết quả bắt API (ĐÃ BẮT ĐƯỢC — cập nhật 2026-07-05)

> Cập nhật 2026-10-26: đã khôi phục đúng công thức `cs` từ APK 1.6.0, khớp capture
> thành công cũ. POST của tool vẫn trả 1321; chưa có booking thành công. Kết luận cũ
> "server bỏ qua cs" ở mục 4b không đủ bằng chứng. Xem [apk-analysis.md](apk-analysis.md).

> Bắt bằng mitmproxy + Genymotion (root, ARM translation qua houdini) +
> iptables DNAT redirect port 443 (bắt buộc vì app Flutter/Dart không theo
> proxy hệ thống Android, chỉ code Java/Firebase mới theo).

---

## 0. Thông tin chung

- **Base URL:** `https://vh.vinhomes.vn/api/vhr/` (kiến trúc microservices theo path:
  `iam`, `customer`, `utility`, `notification`, `event`, `master-data`, `storage`,
  `privilege`, `debit-note`, `news`...)
- **SSL pinning:** ❌ KHÔNG có — mitmproxy chặn được ngay mà không cần Frida/objection.
- **Login bằng:** SĐT + mật khẩu, field tên là `username`/`password` (không phải `phone`).
- **App version:** 1.5.7 (build 128), package `com.vinhomes.resident`.
- **Client:** Flutter — `User-Agent: Dart/3.9 (dart:io)`.

### Header nền BẮT BUỘC cho MỌI request (kể cả login)
```
user-agent: Dart/3.9 (dart:io)
app-version-name: 1.5.7
device-inf: Phone <Manufacturer> <API level>      (ví dụ thật: "Phone Genymobile 30")
accept-language: vi
accept-encoding: gzip
device-id: <id thiết bị, cố định theo máy — không rõ thuật toán sinh, có thể tự generate UUID/ANDROID_ID>
content-type: application/json; charset=UTF-8
```
Sau khi login xong, MỌI request tiếp theo cần thêm:
```
x-vinhome-token: <accessToken>      ← header CUSTOM, KHÔNG PHẢI "Authorization: Bearer ..."
```

---

## 1. Luồng A — Đăng nhập ✅ ĐÃ BẮT ĐẦY ĐỦ

**Request**
```
POST https://vh.vinhomes.vn/api/vhr/iam/v0/security/oauth-login
Content-Type: application/json; charset=UTF-8
(+ toàn bộ header nền ở mục 0, KHÔNG có x-vinhome-token vì chưa đăng nhập)

{
  "username": "<số điện thoại>",
  "password": "<mật khẩu>"
}
```

**Response (200)**
```json
{
  "message": null,
  "code": "200",
  "data": {
    "accessToken": "<JWT — dùng cho header x-vinhome-token của các request sau>",
    "tokenType": "<che, có thể là 'Bearer' nhưng KHÔNG dùng theo scheme Bearer thường>",
    "refreshToken": "<JWT refresh>",
    "miniAppSupportedVersion": "2.0.0",
    "customerInfo": {
      "id": "...", "userLoginVin3sId": "...", "userName": "...", "fullName": "...",
      "email": "...", "mobile": "...",
      "apartmentId": "...", "apartmentCode": "...",
      "areaId": "...", "areaName": "...",
      "blockId": "...", "blockName": "...",
      "floorId": "...", "floorName": "...",
      "isMaster": "ZO", "leasing": false,
      "menuAppCodes": ["SMART_PARKING","BILLS","GSM","VINHOME_MAP", ...]
    }
  }
}
```

- Token dùng cho request sau ở header: **`x-vinhome-token: <accessToken>`** — KHÔNG phải
  `Authorization: Bearer`. Đây là điểm quan trọng, khác giả định ban đầu.
- Có `refreshToken` — chưa bắt được request refresh token cụ thể (endpoint riêng, có thể
  `/iam/v0/security/refresh-token` kiểu tương tự — CẦN XÁC NHẬN THÊM khi test thực tế, có
  thể để accessToken hết hạn rồi thử 1 request xem app tự gọi refresh ở đâu).
- `areaId`/`blockId`/`floorId`/`apartmentId` trong `customerInfo` — cần cho các bước sau
  (một số API tiện ích lọc theo area).

---

## 2. Luồng B — Danh sách tiện ích (sân) ✅ ĐÃ BẮT ĐẦY ĐỦ (list), ⏳ CHƯA có slot/giờ

### B1. Lấy danh sách tất cả tiện ích trong khu
```
GET https://vh.vinhomes.vn/api/vhr/utility/v0/utility
x-vinhome-token: <accessToken>
(+ header nền mục 0)
```

**Response (200)** — mảng `data[]`, mỗi phần tử là 1 tiện ích:
```json
{
  "data": [
    {
      "id": "<utilityId — dùng cho bước đặt/xem slot>",
      "areaId": "...",
      "areaName": "...",
      "code": "CL",                    ← "CL" = Cầu Lông (sân cầu lông, MỤC TIÊU của mình)
      "name": "...",
      "type": "DC",
      "classify": true,
      "monthlyTicket": false,
      "startBookingTime": 1783215000000,   ← epoch ms, GIỜ MỞ ĐẶT trong ngày (không phải ngày cụ thể)
      "endBookingTime": 1783247400000,     ← epoch ms, GIỜ ĐÓNG ĐẶT trong ngày
      "startDateOfRegistration": 1701622800000,
      "endDateOfRegistration": null,
      "minNumberOfDaysReservation": 1,
      "maxNumberOfDaysReservation": 1,     ← chỉ đặt được cho đúng 1 ngày (chắc là hôm sau)
      "minNumberOfParticipants": 1,
      "maxNumberOfParticipants": 10,
      "allowRefund": true,
      "requireCaptcha": false,             ← XÁC NHẬN: KHÔNG có captcha
      "hasTimeConstraint": true,
      "utilityGroup": null
    },
    ... (các mã khác đã thấy: BBT, BBQ, BR, CL, VUONNHAT, SBB, PICKLEBALL, BC, NG, ST)
  ]
}
```

- **Mã sân cầu lông = `"CL"`**. Lấy `id` tương ứng của phần tử có `code: "CL"` làm
  `utilityId` cho các bước sau.
- **Xác nhận từ người dùng:** sân cầu lông chỉ cho **thao tác (xem/đặt) trong khung giờ
  8:30 - 17:30 mỗi ngày** — khớp với `startBookingTime`/`endBookingTime` (epoch ms, decode
  ra giờ-trong-ngày chứ không phải mốc ngày cụ thể — cần double-check khi có thêm dữ liệu).
  → Đây KHÔNG phải kiểu "sniper giành slot lúc 0h" như giả định ban đầu, mà là **cửa sổ
  cho phép thao tác trong ngày**. Cần làm rõ thêm: có phải "đặt được cho ngày mai, nhưng
  chỉ trong khung 8:30-17:30 hôm nay" (giống mẫu `maxNumberOfDaysReservation: 1`)?

### B2. Lấy khung giờ/slot cụ thể của sân cầu lông — ⏳ CHƯA BẮT ĐƯỢC
Chưa có vì mới xem danh sách, chưa bấm vào chi tiết sân CL để xem lịch/slot.
**CẦN LÀM TIẾP:** trong app, bấm vào ô "Cầu lông" → xem danh sách khung giờ theo ngày →
báo lại để bắt tiếp request này (khả năng cao dạng
`GET /utility/v0/utility/{utilityId}/schedule?date=...` hoặc tương tự).

---

## 3. Luồng C — ĐẶT SÂN ✅ ĐÃ BẮT ĐẦY ĐỦ — ⚠️ CÓ CHỮ KÝ (xem mục 4)

Luồng đầy đủ để tới bước đặt (đều chỉ cần `x-vinhome-token`, không cần `cs`):
```
GET /utility/v0/utility/{id}/booking-time?bookingDate=<epoch ms>
    -> data[]: {id (=timeConstraintId), utilityId, fromTime, toTime (epoch ms, 2h/khung), isFull}

GET /utility/v0/utility/{id}/classifies?timeConstraintId=<>&monthlyTicket=false&fromTime=<>
    -> data[]: {id (=classifyId), placeUtilityId, name (khu vực, vd "Tonkin"), isFull}

GET /utility/v0/utility/{id}/places?classifyId=<>&fromTime=<>&timeConstraintId=<>&monthlyTicket=false
    -> data[]: {id (=placeId, dùng để đặt), placeUtilityId, code (vd "VHSMC_CL03"), name, isFull}

GET /utility/v0/utility/ticket-info?bookingDate=<>&placeUtilityId=<>&timeConstraintId=<>
    -> data: {maxTicket, minTicket, utilityFee, ...} (thông tin phí, không bắt buộc phải gọi)
```

**Request đặt sân — RAW BODY THẬT (đã đặt thành công "Sân cầu lông Tonkin"):**
```
POST https://vh.vinhomes.vn/api/vhr/utility/v0/customer-utility/booking
Content-Type: application/json; charset=UTF-8
x-vinhome-token: <accessToken>
device-id: <như mọi request>
(+ header nền mục 0)

{
  "bookingRequests": [
    {
      "bookingDate": 1783565451641,        // epoch ms — cùng giá trị dùng ở booking-time
      "placeId": 829,                       // = "id" lấy từ GET .../places
      "timeConstraintId": 589,              // = "id" lấy từ GET .../booking-time
      "utilityId": 78,                      // id tiện ích (CL = 78)
      "residentTicket": 1,
      "residentChildTicket": null,
      "guestTicket": null,
      "guestChildTicket": null
    }
  ],
  "paymentMethod": null,
  "vinClubPoint": null,
  "deviceType": "ANDROID",
  "cs": "229dcac0e6253e643cf2f1fb6ed3fa7d0da90871373c18aa5eb35c4cd6d2f3ab"   // ⚠️ CHỮ KÝ — xem mục 4
}
```

**Response thành công (200):**
```json
{
  "message": null, "code": null,
  "data": {
    "transactionId": 4829594,
    "customerUtilityId": 0,
    "transAmount": 0, "vinClubPoint": 0, "vinClubPointAmount": 0,
    "userId": 32301, "vinid": null,
    "onepay": null, "hdbank": null, "tcb": null, "bidv": null, "vsfPaymentInfo": null
  }
}
```

**Xác nhận kết quả:**
```
GET /utility/v0/customer-utility/get-by-transaction?transactionId=<transactionId>
    -> data[0]: {place: "Sân cầu lông Tonkin", status: "R", startTime, endTime, ...}
```

### Refresh token (bắt được, nhưng có vẻ luôn fail)
```
POST /iam/v0/security/refresh-token
{"refreshToken": "<refreshToken>"}
```
→ Quan sát được trả **400**: `{"code":1319,"message":"Phiên đăng nhập của bạn đã hết hạn. Vui lòng đăng nhập lại.","error":"INVALID_INPUT"}`
→ App tự **login lại bằng username/password** khi refresh fail (không rõ refresh-token có
bao giờ thành công không, hay chỉ dùng làm bước thử trước khi login lại). `auth.py` hiện
đang xử lý đúng theo hướng này (refresh fail → login lại).

---

## 4·0. ✅ NGUYÊN NHÂN 1321 — ĐÃ GIẢI (2026-10-27) — THIẾU "PHỄU" TRƯỚC KHI ĐẶT

**Nguyên nhân gốc:** server yêu cầu phiên phải gọi **`ticket-info` + `total-point`** cho slot
NGAY TRƯỚC khi POST đặt (giống app thật). POST đặt mà chưa qua phễu này → **code=1321 "thao
tác bất thường"**. Tool trước đây bỏ 2 call này để chạy nhanh → dính 1321.

**Cách chứng minh (A/B sạch, cùng slot/session/mọi thứ — 2026-10-27):**
- Bắt được request đặt THẮNG của app thật qua proxy (ép IPv6→IPv4, DNAT) → request của app
  **GIỐNG HỆT tool**: cùng header (Dart UA/app-version/device-inf/x-vinhome-token/device-id/
  Content-Type), **KHÔNG cookie, KHÔNG appCheckToken, KHÔNG recaptcha** (cả header lẫn body),
  body y hệt, và **`cs` khớp byte** với công thức tool.
- Tool làm `booking-time→classifies→places→book` (KHÔNG phễu) → **1321**.
- Tool làm `…→ticket-info→total-point→book` (CÓ phễu) → **200, đặt được** (txn 5604068,
  5604120 — xác minh get-by-transaction).

→ **Đã LOẠI dứt khoát:** `cs` (khớp app), fingerprint TLS (JA3 khớp vẫn 1321), reCAPTCHA/App
Check (app KHÔNG gửi), login/session (request giống hệt). Thủ phạm DUY NHẤT: thiếu phễu.

**Fix (thuần API, không cần app/Frida/token):**
- `catalog.ticket_info(bookingDate, placeUtilityId, timeConstraintId)` gọi NGAY TRƯỚC `book()`
  trong `make_resolve_book_attempt`. `BookingOption.place_utility_id` lấy từ `places`.

**Phễu tối thiểu (đo 2026-10-27) — BẮT BUỘC vs BỎ được:**
- ✅ Đặt được: `booking-time → places → ticket-info → book` (classifies bỏ qua KNOWN_CLASSIFY_IDS;
  **total-point BỎ được** — app có gọi nhưng server không bắt buộc, đã kiểm).
- ❌ Bỏ `booking-time`/`places` (đi thẳng ticket-info từ ID hardcode = "fast-path") → **1321**:
  server coi GET đầu chuỗi là "bằng chứng đã xem slot". `SniperSettings.fast_path` MẶC ĐỊNH TẮT
  (bật thì có live-fallback, chỉ phí phát đầu).
- ❌ **Bỏ RIÊNG LẺ `booking-time` HOẶC `places` cũng KHÔNG được** (dò 2026-10-27, login mới +
  slot khác nhau mỗi biến thể để cô lập): `ticket-info` TỰ NÓ trả **HTTP 400** nếu phiên chưa gọi
  ĐỦ cả hai, rồi book → **1321**. Đo thật, cùng điều kiện:
  - `booking-time + places + ticket-info` → ticket-info 200 → **book SUCCESS** (txn 5604548, đã hủy).
  - `places + ticket-info` (thiếu booking-time) → **ticket-info 400** → book 1321.
  - `booking-time + ticket-info` (thiếu places) → **ticket-info 400** → book 1321.
  ⇒ `ticket-info` bị **gate bởi CẢ booking-time VÀ places** trong cùng phiên. Chuỗi
  `booking-time → places → ticket-info → book` là **TỐI GIẢN tuyệt đối**, không cắt thêm bước nào.
- ❌ ticket-info + total-point gọi SONG SONG (asyncio.gather) → **1321** (không giống app). Tuần tự.
- ⇒ ~2,5s (resolve ~1,4 + ticket-info ~0,6 + book ~0,4) gần như không cắt thêm được mà không
  dính 1321 — giá của việc "giống app". Lever an toàn đã áp dụng: bỏ total-point (−1 round-trip).

**⚠️ Lưu ý rate-limit (quan trọng):** giữ target HẸP. `resolve_options` duyệt HẾT
want_hours × khu; target rộng (nhiều giờ / mọi khu) → gọi `places`/`classifies` quá
3 lần/60s → **trip rate-limit → ticket-info/book bị 1321 oan**. Config mặc định (1 giờ +
khu cụ thể như Tonkin/S1, có KNOWN_CLASSIFY_IDS nên bỏ classifies → chỉ 1-2 places) là AN TOÀN.

ticket-info/total-point có nằm trong file endpoint, cách gọi: xem capture
`.analysis/capture.jsonl` (app funnel thật) và [api-investigation.md](api-investigation.md).

### Hủy sân đã đặt (2026-10-27) — KHÔNG cần OTP cho sân 0đ
- `POST /utility/v0/customer-utility/cancel-booking-with-otp` body **`{"id": <bookingId>}`**
  (bookingId = field `id` trong get-by-transaction, KHÔNG phải transactionId).
  → `{"code":"200","message":"Huỷ tiện ích thành công","data":"<bookingId>"}`.
- App gọi `GET /utility/v0/customer-utility/{bookingId}` (xem chi tiết) ngay trước khi hủy;
  tool mô phỏng theo (Booking.cancel). Tên endpoint có "otp" nhưng sân miễn phí KHÔNG hỏi OTP
  (xác nhận bằng capture app thật 2026-10-27).
- Code tool: `Booking.cancel(bookingId)`, route `POST /api/cancel` (nhận transaction_id →
  get-by-transaction → bookingId → hủy), nút "Hủy sân đã đặt" trên web (hiện sau khi đặt
  thành công). Xác minh end-to-end: đặt txn 5604189 → hủy → status `C`.

## 4. ⚠️ Hai câu quyết định — ĐÃ CÓ CÂU TRẢ LỜI CUỐI (đảo ngược so với nhận định ban đầu)

1. **Request có chữ ký/signature không?**
   **⚠️ CÓ!** Field `"cs"` trong body request đặt sân (mục 3) là chuỗi hex 64 ký tự
   (= SHA-256, hoặc HMAC-SHA256). Các GET (list/schedule) đều KHÔNG cần `cs`, chỉ riêng
   **request đặt sân (POST booking)** mới có.
   - Đã thử các giả thuyết đơn giản (SHA256 của bookingDate+placeId+timeConstraintId+
     utilityId theo nhiều thứ tự khác nhau, có/không kèm deviceType) — **KHÔNG khớp**.
   - App là **Flutter**, code tính `cs` nằm trong `libapp.so` (Dart AOT biên dịch thẳng ra
     máy ARM) — **jadx không đọc được** (chỉ decompile Java/Kotlin bytecode). Muốn tìm ra
     công thức cần dịch ngược binary ARM (Ghidra/IDA) hoặc hook runtime (Frida) — tốn nhiều
     giờ, không chắc thành công.
   → Cập nhật 2026-10-26: đã dịch ngược được `cs`, triển khai tại `app/checksum.py`.
   Phần nhận định về độ khó phía trên là ghi chép trước khi có kết quả này.

2. **Có OTP/captcha khi đặt sân?**
   `"requireCaptcha": false` và **đặt thành công không bị chặn OTP/captcha** trong lần test
   thật — xác nhận KHÔNG có.

---

## 4c. ⚠️⚠️ RATE LIMIT — phát hiện 2026-07-09 (thay đổi chiến thuật sniper!)

- Trước 8:30 mọi endpoint đặt sân trả **code=1059 "Bạn đăng ký tiện ích ngoài khung giờ
  cho phép"** → API chỉ mở đúng 8:30.
- **Sau ~3-4 request nhanh** (kể cả GET booking-time bị 1059), server trả:
  **"Hệ thống giới hạn chỉ được đặt một tiện ích trong vòng 60s. Vui lòng thử lại sau"**
  → có **rate limit ~vài request / 60s** trên nhóm endpoint tiện ích.
- **Điều tra (2026-07-09):** ngưỡng = **đúng 3 request/60s cho MỖI ENDPOINT** (bộ đếm
  riêng từng path); phát thứ 4 tới cùng endpoint bị chặn. 1059 (GET ngoài giờ) CŨNG tính.
  Nhưng bắn 4 endpoint KHÁC nhau liên tiếp → KHÔNG bị chặn (mỗi endpoint chỉ 1 lần).
- **HỆ QUẢ / CHIẾN THUẬT ĐÚNG:**
  - 1 chuỗi resolve+book đầy đủ (booking-time ×1, classifies ×1, places ×1, book ×1 — mỗi
    endpoint 1 lần) là AN TOÀN, không trip rate limit.
  - KHÔNG retry cùng 1 endpoint quá 3 lần/60s. `make_resolve_book_attempt` **cache** options
    sau resolve đầu tiên → các phát retry chỉ gọi endpoint `book` (không gọi lại booking-time)
    → hợp lệ. book budget 3 → thử tối đa ~3 sân.
  - **Rủi ro pre-open:** nếu bắn TRƯỚC 8:30, booking-time bị 1059 và tiêu budget (3). Bắn
    >3 lần trước khi API mở → khi mở thì booking-time đã bị khoá. → Phải bắn sát/ngay sau
    8:30:00, giãn cách ~0.8-0.9s, tối đa ~4-5 phát, để booking-time không bị gọi >3 lần
    trước khi mở.
  - **Đồng hồ:** header HTTP Date chỉ có độ chính xác GIÂY (±1s) → không sync sub-giây được.
    Bù bằng cách bắn nhiều phát giãn ~0.9s "bao vây" mốc 8:30:00 ±1s; phát booking-time đầu
    tiên trúng lúc API mở sẽ resolve được ngay.

## 4d. ⚠️ THẤT BẠI LẦN CHẠY THẬT ĐẦU TIÊN (2026-07-10 08:30) — nguyên nhân & đã sửa

**Log thật lúc bắn:**
```
🚀 BẮN! (T-0 = 08:30:01)
  • Phát 1 (10458 ms): 18:00-20:00 · VHSMC_CL06: Tiện ích đã hết chỗ... (code=930)
  • Phát 2 (3572 ms): chưa có sân trống khớp tiêu chí
⌛ Hết cửa sổ bắn (15000 ms)
```

**Nguyên nhân:** không phải lỗi code/crash — tool đăng nhập, canh giờ, bắn đúng T-0 hoàn
toàn chính xác. Vấn đề là **chuỗi resolve quá chậm**: `booking-time → classifies → places →
book` gọi tuần tự 4 API, **riêng phát 1 mất 10.4 giây** (lúc 8:30 server đông, độ trễ cao).
Trong 10 giây đó, sân đã bị người khác giành mất → nhận lỗi 930 "hết chỗ". Phát 2 không còn
lựa chọn nào trong cache → hết cửa sổ 15s, thua.

→ **Bài học: thắng/thua quyết định bởi TỐC ĐỘ chuỗi resolve, không phải tốc độ canh giờ.**

**Đã sửa:** phát hiện `classifyId` (khu vực) là **CỐ ĐỊNH**, không đổi theo ngày/giờ (xác
nhận qua nhiều khung giờ khác nhau — Tonkin luôn là `131`, S1=`129`, S2=`130`, Masteri=`306`,
MIK=`262`). Hardcode mapping này trong `catalog.py` (`KNOWN_CLASSIFY_IDS`) để **bỏ hẳn bước
gọi `classifies`** khi đã biết khu, đi thẳng `booking-time → places → book` (3 lệnh thay vì
4). Đo thật: giảm từ 793ms xuống 331ms cho 2 lệnh đầu (**giảm 58%**).

⚠️ Vẫn còn rủi ro: 58% nhanh hơn chưa chắc đủ thắng nếu server rush giờ vẫn chậm hoặc đối
thủ (người thật thao tác tay/app khác) nhanh hơn. Cải thiện thêm có thể cân nhắc sau: chạy
song song `places` cho nhiều khung giờ (asyncio.gather) thay vì tuần tự.

**Đã kiểm tra lại — sửa nhận định:** ban đầu nghi ngờ 10.4s là do thử NHIỀU sân tuần tự
trong 1 khu, nhưng kiểm tra thật (2026-07-10) thì **khu Tonkin chỉ có ĐÚNG 1 sân
(`VHSMC_CL06`)** — không có sân thứ 2 để thử. Vậy 10.4s hoàn toàn do độ trễ mạng/server lúc
rush, KHÔNG phải do lặp nhiều lần đặt. Số sân theo từng khu (đo 2026-07-10, `classifyId`
cố định):
```
Tonkin (131):  1 sân — VHSMC_CL06
S1     (129):  2 sân — VHSMC_CL09, VHSMC_CL10
S2     (130):  2 sân — VHSMC_CL07, VHSMC_CL08
Masteri(306):  2 sân — VHSMC_CL03, VHSMC_CL04
MIK    (262):  1 sân — VHSMC_CL05
```
→ Với khu có 2 sân (S1/S2/Masteri), việc thử tuần tự nhiều sân **thật sự có thể xảy ra** và
gây chậm thêm — đã thêm `target.court_codes` để lọc CỨNG chỉ 1 sân cụ thể nếu cần (xem
`booking.py::make_resolve_book_attempt`), và log timing chi tiết từng bước (`resolve Xms`,
`book <sân> Xms`) để chẩn đoán chính xác lần sau.

## 4e. 🚀 TĂNG TỐC TIẾP: bỏ HẲN cả 3 lệnh GET, chỉ còn 1 lệnh (2026-07-10 chiều)

Kiểm tra thêm (đo thật, 2 ngày khác nhau) thì phát hiện **`timeConstraintId` VÀ `placeId`
đều CỐ ĐỊNH** theo giờ-trong-ngày / theo sân — giống hệt `classifyId`:

```
timeConstraintId theo giờ:  06:00→586 08:00→587 10:00→588 14:00→589 16:00→590 18:00→591 20:00→592
placeId theo khu (cố định, không đổi theo ngày):
  Tonkin(131):  829=CL06
  S1(129):      825=CL10, 826=CL09
  S2(130):      827=CL08, 828=CL07
  Masteri(306): 1453=CL04, 1454=CL03
  MIK(262):     1370=CL05
```

→ Thêm `Catalog.resolve_options_fast()` — **KHÔNG gọi API nào cả**, dựng thẳng
`BookingOption` từ mapping cố định (đo: 0.05ms, so với gọi API thật ~300-800ms/lệnh lúc
bình thường, hàng giây lúc rush). `booking.py::make_resolve_book_attempt` ưu tiên dùng
đường này, chỉ fallback về `resolve_options()` (gọi API đầy đủ) nếu gặp giờ/khu ngoài
mapping đã biết (an toàn nếu Vinhomes đổi/thêm mới).

**Đánh đổi:** không biết trước sân còn trống hay không (mất bước kiểm tra qua `places`) —
nhưng không sao vì bản thân lệnh **đặt** cũng trả lỗi tương đương nếu hết chỗ.

**⚠️ Phát hiện phụ quan trọng khi test:** lặp lại NHIỀU LẦN đúng 1 request đặt (placeId
thật, đã biết hết chỗ) → nhận `code=1321 "Hệ thống phát hiện thao tác bất thường"` thay vì
`930 "hết chỗ"` bình thường. Test chéo bằng placeId giả ngay sau đó vẫn trả lỗi sạch (930)
→ Đây là quan sát lịch sử, chưa chứng minh 1321 chỉ do lặp request. Ngày 2026-10-26,
request chữ ký đúng vẫn nhận 1321. Tool hiện dừng khi gặp mã này để đối chiếu app thật.

## 4f. ⛔ THẤT BẠI LẦN 2 (2026-07-11 08:30) — đút mã cứng bị 930 "hết chỗ" OAN

**Log thật (`sniper_runs.log`):** bắn 08:30:00.7 cho play-date 07-12, khung 18:00 Tonkin.
Fast-path (0 API) → 5 phát POST placeId=829 + `timeConstraintId=591` đều nhận
`code=930 "Tiện ích đã hết chỗ"`. POST rất nhanh (130–235ms) — KHÔNG phải lỗi chậm.

**Bằng chứng quyết định:** ngay sau khi tool báo hết chỗ, người dùng **đặt được đúng 18:00
Tonkin (07-12) bằng tay qua app** trong cùng buổi sáng. Tonkin chỉ 1 sân (CL06). → Slot
CÒN TRỐNG, KHÔNG bị tranh tốc độ (người bấm tay không thể nhanh hơn POST 130ms). Vậy 930 là
**OAN** — request của tool sai, không phải thua cuộc đua.

**Nguyên nhân:** đường `resolve_options_fast` (mục 4e) đút mã cứng `18:00 → tcId 591` (CHƯA
TỪNG kiểm chứng bằng lần đặt thành công nào — lần thành công thật duy nhất ở mục 3 là
`tcId 589` = **14:00**) và **bỏ hẳn bước `places`** nên không lấy ID/tình trạng trống thật từ
server. App luôn gọi live nên dùng đúng ID.

**Đã sửa:** thêm cờ `SniperSettings.live_resolve` (MẶC ĐỊNH True). Khi bật, lúc bắn tool gọi
`booking-time + places` LIVE để lấy đúng `timeConstraintId`/`placeId` + trạng thái trống thật
rồi mới POST (giống app). Đường mã cứng chỉ dùng khi `live_resolve=False`. Vì 18:00 không bị
tranh tốc độ, thêm ~400ms resolve không ảnh hưởng. Xem `booking.py::make_resolve_book_attempt`.

> **Sửa lại 2026-12-02 (docs/reviews/2026-12-02-peak-0830-latency.md):** cách giải thích "tcId 591
> sai" ở trên đã bị bác bỏ. Lúc 08:30 ngày 30/10 và 31/10, `booking-time` thật trả đúng 591 cho
> 18:00 (code chỉ in "places … (song song)" khi ID đoán khớp). Lần đó tool cũng không đi phễu mà
> vẫn nhận 930 chứ không phải 1321, nên có thể server xét 930 TRƯỚC khi xét phễu. Vụ 930 rồi đặt
> tay được ngày 11/07 là **mâu thuẫn chưa có lời giải** (xem A12 trong docs/decisions.md).

## 4g. ⏱️ THUA LÚC 08:30 NGÀY 2026-10-29 — 11s, chậm ở máy chủ chứ không ở mạng

Log thật (VPS, 18:00 Tonkin cho 30/10): bắn 08:30:00,7 → `resolve LIVE` (booking-time +
places) **6479ms** → `ticket-info` **3826ms** → `book` 431ms → **930 hết chỗ** (lúc 08:30:07
còn trống, 08:30:11 đã mất). Phát 2 lại resolve ĐÚNG sân vừa mất (1899 + 1162 + 1131ms) → 930.
Cùng chuỗi lúc vắng (08:39): 855 + 380ms. → Thời gian nằm ở HÀNG CHỜ máy chủ lúc cao điểm
(các bước *xem*), không phải ở mạng VPS; `book` vẫn nhanh.

Đã sửa (không đổi phễu bắt buộc mục 4·0):
- **Vào hàng chờ sớm hơn:** `timesync.measure_offset_precise` giao các khoảng chặn từ header
  Date (canh mẫu vào ranh giới giây) → sai số ≈ độ trễ 1 chiều thay vì ±1s; `fire_bias_ms`
  700 → 50 (config cũ 700 tự chuyển). Lỡ sớm → 1059 → thử lại sau 0,15s (không phải 0,85s).
- **Không phí phát:** `booking-time` gọi 1 lần/phiên và giữ lại; 930 → bỏ hẳn sân đó, sang
  sân/nhóm (giờ × khu) dự phòng chỉ bằng `places → ticket-info → book`; đếm riêng 3 lệnh/60s
  cho từng endpoint. Hết lựa chọn → dừng (không bắn lại vô ích).
- ❌ KHÔNG gọi song song các bước xem/phễu trong cùng phiên (mục 4·0: ticket-info cần cả
  booking-time và places đã xong; song song → 1321).

## 4h. 🧪 THỬ SONG SONG TRÊN SERVER THẬT (2026-10-29 12:34–12:40, giờ vắng)

Script `.analysis/probe_parallel.py`. Mọi lần đặt được đều HỦY NGAY, đã xác nhận "Huỷ tiện
ích thành công": txn 5614861/#2473232, 5614865/#2473234, 5614870/#2473237, 5614874/#2473239,
5614878/#2473242, 5614879/#2473243 (tất cả cho 30/10).

- ❌ **2 phiên song song KHÔNG thể:** mỗi tài khoản chỉ 1 phiên sống. Đăng nhập lần 2 làm
  token lần 1 → 401, kể cả khi lần 2 dùng device-id KHÁC. (Hệ quả: đăng nhập ở máy này đá
  phiên trên VPS / app điện thoại; tool tự đăng nhập lại lúc bắn.)
- ✅ **`booking-time` ∥ `places` (cùng phiên) → ticket-info 200 → book THÀNH CÔNG**, 2 lần, đo
  được 2 request chồng nhau thật (0→297ms ∥ 2→584ms). Thứ tự NGƯỢC (places xong hẳn rồi mới
  booking-time) cũng thành công → gate của ticket-info chỉ cần CẢ HAI đã xong, không cần thứ
  tự. places gọi bằng ID cố định (timeConstraintId + fromTime tự tính) khớp booking-time.
  → Đã đưa vào `make_resolve_book_attempt` (nhóm đầu), chạy thật bằng code tool: thành công;
  khung #1 đầy → bỏ kết quả song song, đi tuần tự: thành công.
- ✅ **Gửi trùng (cùng phiên):** 2× booking-time + 2× places lệch 0,5s, ticket-info chạy khi
  places#2 còn bay → book thành công, không 1321. CHƯA bật trong tool: tốn 2/3 ngân sách mỗi
  endpoint (ít chỗ cho retry 1059 và nhóm dự phòng), và nếu hàng chờ server là FIFO thì bản gửi
  sau không về sớm hơn. Cân nhắc lại khi có log cao điểm.
- Ghi chú: 2 lần đặt cách nhau ~43s vẫn được (giới hạn "1 tiện ích/60s" không chặn ở đây).

## 4i. 🧪 TICKET-INFO "ĐÓN ĐẦU" (2026-10-29 13:54–14:00, giờ vắng)

`ticket-info` gửi bằng ID cố định (KNOWN_PLACE_UTILITY_IDS + timeConstraintId) sau `d` ms kể
từ lúc gửi booking-time + places, KHÔNG chờ chúng về. Đặt được đều HỦY NGAY: 5615297/#2473338,
5615304/#2473341, 5615306/#2473343, 5615313/#2473347, 5615320/#2473352 (cho 30/10).

- d=250ms, d=400ms (booking-time còn bay tới 1097ms phía mình) → ticket-info **200** → book
  **thành công**. ⇒ Gate của ticket-info xét lúc SERVER XỬ LÝ nó: 2 lệnh xem chỉ cần đã được
  server xử lý xong, không cần mình nhận phản hồi.
- d=0 → ticket-info **400 code=1321** (server xử lý nó trước 2 lệnh xem). Chờ xem xong, gửi
  lại → 200 → book **thành công**, kể cả ĐÚNG sân đó (CL06 Tonkin). ⇒ Lần 1321 ở ticket-info
  KHÔNG làm hỏng phiên; đường dự phòng chậm bằng cách tuần tự cũ, không tệ hơn.
- Đã đưa vào `make_resolve_book_attempt` (EARLY_TICKET_DELAY=0,2s, chỉ lần thử đầu). Chạy thật
  bằng code tool: book gửi trước cả khi phản hồi booking-time/places về; cả chuỗi 1605ms.
- Ghi chú: 5 lần ticket-info trong ~60s (13:56:36→13:57:13) không bị chặn — giới hạn 3/60s ở
  mục 4c có thể không áp cho ticket-info; tool vẫn giữ ngưỡng 3 cho an toàn.
- Làm ấm 3 kết nối (HTTP/1.1, 3 lệnh chạy chồng) từ T-2s, quá T-0,1s thì bỏ dở để không bao
  giờ làm trễ phát bắn.

## 4j. 🔍 RÀ SOÁT 2026-10-29 chiều — lỗi đã sửa trong đường bắn

- Token chỉ được kiểm hạn JWT cục bộ trước giờ bắn; mà mỗi tài khoản chỉ 1 phiên sống (4h)
  → mở app điện thoại trước 08:30 là token tool chết, 08:30 ăn 401 (lỗi dừng) → mất lượt.
  Nay: hỏi máy chủ (user/me) lúc bắt đầu, T-3 phút, và ngay sau đo giờ (~T-5s); token phải
  còn hạn qua hết cửa sổ bắn +60s; bị 401 giữa lúc đặt → đăng nhập lại, bắn lại 1 lần.
  `/api/login` và sửa cấu hình bị chặn (409) khi đang hẹn giờ.
- ticket-info lỗi vẫn book → chắc chắn 1321 (dừng hẳn). Nay không bao giờ book khi ticket-info
  chưa 200; ticket-info đón đầu rải mốc 0,2/2/4s, 2 lệnh xem về trước thì đi phễu ngay.
- Sai số đo giờ không được dùng → nay lùi giờ bắn khi sai số > fire_bias; đo giờ có hạn chót.
- POST đặt không rõ kết quả rồi 1102 → báo "rất có thể đã đặt được", không báo thua.
- Mã sân ưu tiên so khớp thống nhất (`catalog.court_rank`, không phân biệt hoa/thường, nhận
  viết tắt "CL06"); bỏ `fast_path`/`resolve_options_fast` (luôn 1321); mã lỗi dạng chuỗi → số;
  chặn "Kiểm tra sân trống" trong 08:25–08:31.
- Chạy thật `main._run_one` (giờ bắn = bây giờ + 25s) → đặt được sau 1,1s → đã hủy
  (txn 5615388/#2473383).

## 4k. 🧪 "PHỄU" NHỚ GÌ, BAO LÂU (2026-10-29 17:04–17:31, script `.analysis/probe_preview*.py`,
`probe_book*.py`). Đặt được đều HỦY: 5617014/#2473708, 5617196/#2473721.

- **Khung mở đặt: 08:30–17:30.** 17:30:49 mọi lệnh xem trả 1059 (trước 8:30 cũng vậy).
- Gate của ticket-info nhớ **theo TÀI KHOẢN** (phiên A xem, phiên B đăng nhập mới — A đã 401 —
  B ticket-info không xem vẫn 200) và **theo KHUNG GIỜ (ngày + giờ), không theo khu** (xem
  16:00 S1 → ticket-info 16:00 S2 = 200, 14:00 Tonkin = 1321; xem ngày 29/10 → ticket-info
  30/10 = 1321).
- Nhớ **≥ 10 phút** (xem, chờ 600s, ticket-info 200). Qua đêm: CHƯA biết.
- Ngày CHƯA mở (31/10): xem trả 200 bình thường; ticket-info trả 200 kể cả KHÔNG xem (gate
  không áp). `book` cho ngày chưa mở: KHÔNG thử (lách `maxNumberOfDaysReservation`).
- `book` bị 1321 **KHÔNG hỏng phiên**: ngay sau đó ticket-info 200 → book thành công.
- `book` thẳng 30s sau ticket-info (không gọi gì giữa) → **thành công**. 90s sau, có xem khung
  khác ở giữa → 1321 (chưa tách được: hết hạn hay bị lượt xem khác đè).
- ⇒ "ticket-info tối hôm trước, 08:30 chỉ book" gần như không được. Hướng còn mở: xem khung
  trước 17:30 hôm trước, 08:30:00 bắn ticket-info → book ngay (bỏ chờ 2 lệnh xem). Cần biết:
  (1) gate nhớ ~15h không; (2) lượt xem lúc ngày chưa mở có tính sau khi mở không. Mồi sẵn
  cho sáng 30/10: đã xem 30/10 20:00 S1 (17:27) và 31/10 16:00 S1 (17:29) — sau cuộc đua,
  ticket-info 2 khung này (không xem lại) sẽ trả lời (1) và (2).
- **Đã áp dụng (A):** khung đã "xem" (places OK hoặc ticket-info 200) -> các khu còn lại của
  khung đó KHÔNG gọi places: dựng sân từ ID cố định, ticket-info -> book luôn. Đón đầu bị 930
  -> thử ngay sân khác cùng khung, không chờ 2 lệnh xem về. Đánh đổi: sân đã kín vẫn tốn 1
  lượt book (ngân sách 3). Test: `tests/test_booking.py` SameFrameJumpTests.

## 5. Cơ chế giờ/quota đặt sân (đã xác nhận qua test thật)

- Khung giờ thao tác trong ngày: **8:30 - 17:30** (app chặn UI ngoài giờ; endpoint
  `booking-time` vẫn đọc được bất cứ lúc nào, nhưng `classifies`/`places`/`booking` bị chặn).
- **Quota: 1 sân/ngày** (`ctLimitTicketNumber: 1`, `ctLimitTicketUnit: "DAY"`). Đã đặt 1
  sân → `classifies` trả **HTTP 400 code=1102 "Căn hộ đã hết hạn mức đăng ký tiện ích cho
  phép."** (lỗi cấp tài khoản, không riêng khung giờ). `catalog.ApiError` + resolve_options
  xử lý mã 1102 này gọn gàng.
- Đặt trước tối đa **1 ngày** (`maxNumberOfDaysReservation: 1`).
- `booking-time` trả 7 khung/ngày cho sân CL (id=78): 06-08, 08-10, 10-12, 14-16, 16-18,
  18-20 (thường full sớm), 20-21. Mỗi khung có `timeConstraintId` + `fromTime`/`toTime` +
  `isFull`.
- ✅ **ĐÃ XÁC NHẬN (2026-07-23):** slot ngày mai **mở đúng 08:30 sáng** — dùng làm `fire_at`
  (tool để mặc định `open_time=08:30` + bias 700ms là đúng).

---

## 4b. Thử nghiệm lịch sử với `cs` (2026-07-05; kết luận được sửa 2026-10-26)

Đã tấn công `cs` theo nhiều mũi:
- Brute-force 99.412 chuỗi literal trong `libapp.so` × 216 định dạng dữ liệu (SHA256 +
  HMAC, salt trước/sau) → **không khớp**.
- Tìm được 1 secret key trong `libnativelib.so`
  (`SECRET-KEY':'Yp3s6v9y$B?E(H+M'`, kèm `VINHOMES_ENDPOINT`) — thử làm HMAC key/salt →
  **không khớp** (đây là khoá của SDK thanh toán HDBank, không phải cho `cs`).

Rồi thử một hướng rẻ hơn: **kiểm tra server có thực sự verify `cs` không.**
Gửi request đặt với **placeId giả (999999)** kèm 4 biến thể `cs`:
| Biến thể cs | Kết quả |
|---|---|
| `cs = "0"*64` | HTTP 400, code 930, "Không tìm thấy thông tin vị trí tiện ích" |
| `cs = "deadbeef"*8` | y hệt |
| **KHÔNG có field cs** | y hệt |
| `cs = "x"` | y hệt |

Các biến thể cùng trả lỗi sân giả chỉ chứng minh server có thể kiểm tra sân trước
chữ ký. Chúng không xác nhận server bỏ qua `cs` trên request hợp lệ.

Đã thay `cs` ngẫu nhiên bằng thuật toán khôi phục từ APK; không tiếp tục dùng các
request có chữ ký rác để kết luận khả năng đặt sân. Bằng chứng hiện tại ở
[apk-analysis.md](apk-analysis.md).

---

## 7. (Đã giải quyết) Hướng đi do có chữ ký `cs`

Vì không forge được `cs` bằng HTTP thuần, có 2 hướng khả thi:

**A. Dịch ngược `cs` (Ghidra/IDA trên `libapp.so` hoặc Frida hook runtime)**
   Nếu thành công → giữ được kiến trúc sniper HTTP thuần tốc độ cao như kế hoạch ban đầu.
   Rủi ro: tốn nhiều giờ/ngày, không chắc ra kết quả (Dart AOT khó dịch ngược hơn Java).

**B. Chuyển sang "UI-automation sniper" — dùng `adb shell input tap` điều khiển app thật**
   Vì mọi bước ĐỌC (list sân/khung giờ) không cần `cs`, sniper vẫn có thể tự động
   điều hướng bằng `adb shell input tap/text` tới đúng màn hình đặt sân (dùng toạ độ nút
   bấm), rồi bắn phát tap cuối cùng ("Đặt") đúng T-0 — để chính app thật tự tính `cs`
   đúng, không cần biết công thức. `adb shell input tap` chạy rất nhanh (dưới ~50ms).
   Đánh đổi: cần Genymotion/emulator chạy sẵn & đăng nhập sẵn tại thời điểm bắn (không
   phải bot headless thuần), điều hướng UI chậm hơn HTTP nhưng bước bắn cuối vẫn nhanh.
   → Tái dùng được toàn bộ hạ tầng đã dựng (Genymotion + houdini + root) — khả thi ngay.

---

## 6. Hạ tầng dùng để bắt được (ghi lại để tái sử dụng)

- **Máy ảo:** Genymotion Desktop (Custom Phone, Android 11/API 30) chạy trên VirtualBox.
  ⚠️ Phải **tắt Hyper-V** (`bcdedit /set hypervisorlaunchtype off` + restart) để
  VirtualBox chạy tăng tốc phần cứng — nếu không houdini/emulator sẽ cực chậm hoặc treo.
- **Root:** có sẵn trên Genymotion (không cần thao tác gì thêm).
- **ARM translation:** app là Flutter (`libflutter.so`, `libapp.so` biên dịch ARM) nên
  **bắt buộc cần houdini** mới chạy trên máy ảo x86_64. Dùng repo
  `niizam/Genymotion_A11_libhoudini`, push file vào `/system/bin`, `/system/lib`,
  `/system/lib64` + sửa `build.prop` (`ro.product.cpu.abilist`,
  `ro.dalvik.vm.native.bridge=libhoudini.so`, ...) rồi **restart máy ảo qua Genymotion
  player** (KHÔNG dùng `adb reboot` — hay gây kẹt boot).
- **Cert mitmproxy:** đẩy vào system store
  (`/system/etc/security/cacerts/<hash>.0`, cần `adb root` + `adb remount`).
- **⚠️ QUAN TRỌNG NHẤT — Flutter bỏ qua proxy hệ thống Android:** set
  `settings put global http_proxy` chỉ bắt được traffic Java/Firebase, KHÔNG bắt được
  traffic Dart (API thật của Vinhomes). Phải thêm **iptables DNAT** trên device (có root):
  ```
  iptables -t nat -A OUTPUT -p tcp --dport 443 -j DNAT --to-destination <IP_HOST>:8080
  ```
  Sau đó restart app để nó gọi lại API — traffic sẽ đi qua mitmproxy bất kể app có "biết"
  proxy hay không.
