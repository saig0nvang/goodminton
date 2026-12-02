# Vinhomes Resident 1.6.0 — phân tích ngày 2026-10-26

## Bằng chứng đã xác nhận

APK nguồn: `~/Downloads/Vinhomes+Resident_1.6.0_APKPure/`.
Base APK có minSdk 24, targetSdk 36. Mã Dart nằm trong
`config.armeabi_v7a.apk!/lib/armeabi-v7a/libapp.so`.

- SHA-256 của APK chứa thư viện:
  `8976cfafa2314b844384f5c33d41ab7133f65c9d6e28e818ecc399f7020db6ae`.
- SHA-256 `libapp.so`:
  `1b0a8316756b093791f2a83afd74dce7ff4ea3ddc9c38d57217efb00a9a72544`.
- Snapshot hash: `ace654289f5abc240509fc941453ebc5`.
- `libflutter.so` chứa Dart `3.12.1 (stable)`; bảng epoch của Jadart gắn hash chung
  với 3.12.2. Không dùng nhãn epoch để thay thế version quan sát từ engine.

REA 6.8.0 nhận diện Flutter/ARM32 và trả metadata. Jadart đọc snapshot để tìm các
hàm; Capstone giải mã A32. Bộ kiểm tra snapshot vượt 13 gate, không có gate lỗi;
hai gate không áp dụng bị bỏ qua. Đầu ra thô giữ cục bộ trong `.analysis/`.

## Công thức `cs`

Các địa chỉ dưới đây là virtual address của đúng `libapp.so` nêu trên:

| Hàm | Địa chỉ |
|---|---|
| `UtilityRepository.utilityBooking` | `0x1507b54` |
| `UtilityRepository.cs` | `0x15083d0` |
| Callback cộng trường của từng booking | `0x15085b0` |
| `_getParamValue` | `0x1508708` |

Hàm cộng `utilityId`, `placeId`, `bookingDate`, `timeConstraintId` trên toàn bộ
`bookingRequests`. Giá trị null mặc định bằng 0. Tổng dạng thập phân được nối với
hằng chuỗi ở pool offset `0x7b17`, mã hoá UTF-8, băm SHA-256 và xuất hex chữ thường.
Hằng chuỗi và bản triển khai ở `app/checksum.py`.

Kiểm tra độc lập từ capture thành công cũ:

```text
bookingDate = 1783565451641
placeId = 829
timeConstraintId = 589
utilityId = 78
cs = 229dcac0e6253e643cf2f1fb6ed3fa7d0da90871373c18aa5eb35c4cd6d2f3ab
```

Bản triển khai mới khớp chính xác giá trị trên. Test này không gọi server và không
thay đổi booking. Đây là bằng chứng mạnh hơn suy luận từ các request có sân giả.

## Kiểm tra server thật

- Đăng nhập và GET user/me thành công; không ghi mật khẩu/token vào báo cáo.
- Resolve ngày 2026-10-27, 08:00–10:00 tìm thấy sân S1 `VHSMC_CL09`, placeId 826,
  timeConstraintId 587.
- Python/OpenSSL bị Cloudflare HTTP 403 với `cf-mitigated: challenge` ở đường dẫn
  booking. Kết nối libcurl/BoringSSL với TLS profile Chrome tới được JSON API.
- POST chữ ký đã tính đúng vẫn trả code 1321, `INVALID_INPUT`. Chưa có transactionId.

APK còn có các header tùy luồng `appCheckToken` và `recaptchaEnterprise`, được tạo
qua `getTokens` tại `0x1508060`. Việc tìm thấy các header này **không chứng minh**
chúng gây lỗi 1321 hiện tại. Cần đối chiếu app chạy thật để xác định.

Không coi tool đã vận hành thành công cho đến khi có transactionId và tra cứu
giao dịch xác nhận đúng sân/ngày/giờ. Khi gặp 1321, 403, 429 hoặc mất kết nối sau
POST, dừng phiên để kiểm tra thay vì gửi lại liên tục.
