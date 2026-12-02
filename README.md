# Goodminton 🏸

Tool "sniper" đặt sân cầu lông trên app **Vinhomes Resident** (`com.vinhomes.resident`).
Cấu hình sẵn tài khoản / sân / khung giờ, backend tự động **bắn request đặt sân đúng thời
điểm mở slot** để giành khung giờ đẹp.

> ⚠️ Dùng cho **tài khoản cá nhân của bạn**. Không dựng để đặt hộ / bán lại hàng loạt.

---

## Trạng thái kiểm chứng — 2026-10-26

Đăng nhập và đọc sân trống trên server thật chạy được. Đã khôi phục chữ ký `cs`
từ APK 1.6.0 và khớp mẫu request đặt thành công đã bắt trước đây. Lần thử HTTP trước
nhận **1321**; bản mới còn cần kiểm chứng đặt thật trong giờ đăng ký.
App chính thức trên emulator đã đặt thành công S1-02 ngày 27/10, nhưng chưa chứng minh
được đường HTTP của tool. Đã thêm nhánh HTTP lấy token SDK nền, không bấm UI;
nhánh này còn cần kiểm chứng server trong giờ đăng ký.
Đã dựng `transport="dart"` khớp fingerprint TLS đo từ APK; chưa xác nhận hết lỗi 1321.
Chi tiết mới nhất: [docs/api-investigation.md](docs/api-investigation.md).

API thật đã bắt được và code đã chạy end-to-end với server Vinhomes:

| Thành phần | Trạng thái |
|-----------|-----------|
| `auth.py` — login `iam/v0/security/oauth-login` | ✅ test thật OK |
| `catalog.py` — utility / booking-time / classifies / places | ✅ test thật OK |
| `booking.py` — POST `customer-utility/booking` | Tính đúng `cs`; đang điều tra lỗi 1321 trên server thật |
| `sniper.py` — canh giờ server + bắn burst | ✅ dry-run T-0 OK |
| Web UI + WebSocket log | ✅ |

Chi tiết API đầy đủ: [docs/api_notes.md](docs/api_notes.md).

**Còn lại:**
- Đối chiếu app chính thức với tool để xử lý lỗi 1321, sau đó xác nhận một booking thật.
- ✅ Giờ mở slot **đã xác nhận = 08:30** (2026-07-23) — trùng mặc định của tool, không cần chỉnh.

**Đã bổ sung (2026-07-23):**
- Ngân sách rate-limit: tổng số POST `/booking` mỗi phiên bị chặn ở **3/60s** (khớp giới
  hạn thật ở docs mục 4c) — không còn bắn thừa làm dính "1 tiện ích/60s".
- Hết quota (code 1102) -> **dừng ngay**, không retry vô ích.
- Chặn START khi **chưa chọn giờ chơi**.
- **Lịch bền qua restart**: bấm START ghi cờ `armed` xuống `config.json`; nếu tiến trình/máy
  bị khởi động lại trước giờ bắn, tool tự khôi phục phiên. STOP hoặc kết thúc phiên sẽ gỡ cờ.
- UI thêm ô **Mã sân ưu tiên** (lọc cứng đúng sân cần — giảm số lệnh đặt).
- 🔑 **Resolve LIVE (mặc định bật):** lúc bắn gọi `booking-time + places` để lấy đúng
  `timeConstraintId`/`placeId` + tình trạng trống THẬT rồi mới đặt — sửa lỗi lần chạy
  2026-07-11 bị 930 "hết chỗ" oan do đút mã cứng `18:00→591` chưa kiểm chứng (chi tiết:
  api_notes.md mục 4f).

---

## Cài đặt & chạy

```bash
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
# Mở http://127.0.0.1:8000
```

## Cách dùng

1. **Tài khoản:** nhập SĐT + mật khẩu Vinhomes → Lưu (mật khẩu mã hoá cục bộ trong
   `config.json`, không gửi đi đâu ngoài server Vinhomes).
2. **Mục tiêu:**
   - *Tiện ích:* `78` = sân cầu lông (CL) tại Vinhomes Smart City.
   - *Ngày:* ngày muốn đặt (YYYY-MM-DD).
   - *Giờ ưu tiên:* vd `18:00,16:00` — thử lần lượt tới khi được.
   - *Mã sân ưu tiên (tuỳ chọn):* vd `VHSMC_CL03` — để trống = nhận sân trống bất kỳ.
3. **Giờ bắn:** thời điểm slot của ngày đó mở đăng ký (xem "Kiểm chứng cuối").
4. Bấm **START** → xem đồng hồ đếm ngược + log realtime. Backend tự: đăng nhập → đo lệch
   đồng hồ server → resolve sân trống ngay trước T-0 → bắn burst POST đặt đúng T-0.

---

## Cơ chế đặt sân (quan trọng để hiểu "sniper")

- Mỗi tài khoản chỉ đặt được **1 sân/ngày** (`ctLimitTicketNumber: 1`).
- Đặt trước tối đa **1 ngày** (`maxNumberOfDaysReservation: 1`).
- Khung giờ thao tác trong ngày: ~**8:30–17:30** (app chặn UI ngoài giờ này).
- Slot đẹp (tối) cho ngày mai bị giành nhanh khi mở → tool bắn đúng thời điểm mở để giành.

## Kiểm chứng cuối (cần bạn làm khi còn quota)

Chỉ xác nhận tool đặt được khi POST trả `data.transactionId` và tra cứu giao dịch
cho thấy đúng sân/ngày/giờ. Các thử nghiệm với vị trí giả không chứng minh server bỏ
qua `cs`. Tool hiện đã thay chữ ký ngẫu nhiên bằng công thức lấy từ APK.

Trong Web UI, mục Nâng cao có **Kiểm tra sân trống**: chỉ đọc sân theo cấu hình,
không gửi lệnh đặt. Phiên đăng nhập được mã hoá trong `.session.enc` để dùng lại sau
khi backend khởi động lại.

---

## Cấu trúc

```
app/
  main.py       FastAPI + WebSocket log realtime
  config.py     tài khoản (mã hoá) + mục tiêu + cấu hình bắn + device-id
  client.py     httpx client (base URL + header nền Dart/Vinhomes)
  auth.py       login, giữ x-vinhome-token
  catalog.py    utility/booking-time/classifies/places + resolve_options
  booking.py    POST đặt sân + make_attempt cho sniper
  sniper.py     canh giờ server + bắn burst
  timesync.py   đo lệch đồng hồ server
web/index.html  UI điều khiển
docs/
  api_notes.md       toàn bộ API thật đã bắt + hạ tầng dựng lại
  discovery-guide.md hướng dẫn bắt API (đã thực hiện xong)
scripts/            các script test/trích xuất (không phần của tool chính)
```

> 🔒 KHÔNG commit `config.json`, `.secret.key` (đã có trong .gitignore).
