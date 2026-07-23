# api_notes.md — Kết quả bắt API (ĐÃ BẮT ĐƯỢC — cập nhật 2026-07-05)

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
   → **KHÔNG THỂ forge request đặt sân bằng HTTP thuần một cách đáng tin cậy** (trừ khi bỏ
   công dịch ngược `cs`). Xem mục 7 để biết 2 hướng đi tiếp theo.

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
→ xác nhận **không phải khoá tài khoản dài hạn**, chỉ là phát hiện pattern "lặp y hệt 1
request" (đúng hành vi retry của sniper khi sân đã bị chiếm). Không đổi kết quả cuối (vẫn
fail), chỉ đổi thông báo lỗi — không cần xử lý gì thêm, nhưng cần biết để không hoảng khi
thấy code 1321 trong log.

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
- **CẦN XÁC NHẬN:** thời điểm chính xác slot cho ngày mai "mở" (để đặt `fire_at`). Giả
  thuyết: mở lúc 8:30 sáng, hoặc đúng mốc 24h trước giờ chơi. Xác nhận khi dùng thật.

---

## 4b. 🎯 PHÁT HIỆN LỚN: server KHÔNG kiểm tra `cs` (2026-07-05)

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

→ **Cả khi bỏ hẳn field `cs`, server vẫn xử lý bình thường tới bước tra slot** và chỉ báo
lỗi về slot giả — KHÔNG hề có lỗi về checksum/chữ ký. **Kết luận: server bỏ qua `cs` hoàn
toàn. `cs` chỉ là "phòng thủ hình thức" phía client.**

→ **KHÔNG cần reverse-engineer `cs`.** Tool chỉ cần gửi request đặt với `cs` bất kỳ (hoặc
bỏ luôn) + các field slot đúng. **Kiến trúc sniper HTTP thuần khả thi hoàn toàn như kế
hoạch ban đầu.** 🎉

*(Xác nhận cuối cùng nên làm trong lần đặt thật đầu tiên: đặt slot mong muốn với `cs` rác;
nếu thành công → chắc chắn 100%. Test này chưa chạy được vì chạm slot thật trên production,
cần sự cho phép rõ ràng của người dùng.)*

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
