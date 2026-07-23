# Goodminton 🏸

Tool "sniper" đặt sân cầu lông trên app **Vinhomes Resident** (`com.vinhomes.resident`).
Cấu hình sẵn tài khoản / sân / khung giờ, backend tự động **bắn request đặt sân đúng thời
điểm mở slot** để giành khung giờ đẹp.

> ⚠️ Dùng cho **tài khoản cá nhân của bạn**. Không dựng để đặt hộ / bán lại hàng loạt.

---

## Trạng thái: ĐÃ HOÀN THIỆN & TEST THẬT ✅

API thật đã bắt được và code đã chạy end-to-end với server Vinhomes:

| Thành phần | Trạng thái |
|-----------|-----------|
| `auth.py` — login `iam/v0/security/oauth-login` | ✅ test thật OK |
| `catalog.py` — utility / booking-time / classifies / places | ✅ test thật OK |
| `booking.py` — POST `customer-utility/booking` | ✅ endpoint xác minh (server bỏ qua chữ ký `cs`) |
| `sniper.py` — canh giờ server + bắn burst | ✅ dry-run T-0 OK |
| Web UI + WebSocket log | ✅ |

Chi tiết API đầy đủ: [docs/api_notes.md](docs/api_notes.md).

**Còn lại:** 1 lần test đặt thật khi tài khoản còn quota (mỗi ngày chỉ đặt được 1 sân) —
xem mục "Kiểm chứng cuối".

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

Vì hôm nay tài khoản đã đặt 1 sân (hết quota), chưa chạy được phát đặt thật cuối cùng.
Khi có quota (ngày chưa đặt sân nào), cấu hình mục tiêu + giờ bắn rồi bấm START để xác nhận
tool đặt được thật. (Đã chứng minh: server chấp nhận `cs` bất kỳ, và mọi bước đọc/đăng nhập
đều chạy đúng — nên xác suất thành công rất cao.)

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
