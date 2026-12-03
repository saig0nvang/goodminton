# Review 2026-12-03: đọc lại thí nghiệm 08:30 ngày 3/12 (#009, ngày 1)

Người viết: path-reviewer (độc lập). Phạm vi: kết quả thí nghiệm #009 ngày 1, và hệ quả cho lần bắn đã hẹn 2026-12-04 08:30
(ngày chơi 5/12).
Đã đọc: `docs/decisions.md`, `.analysis/peak-experiment-2026-12-03.log`, `.analysis/probe-after-exp-2026-12-03.log`,
`.analysis/peak_experiment.py`, `.analysis/vps-peak-runs-2026-10-29_31.log`, `.analysis/probe-pipeline-2026-12-02.log`, hai review
ngày 2/12, `docs/api_notes.md` (§4·0, 4f–4k, 5), `app/booking.py`, `app/sniper.py`, `app/main.py` (`_run_session`, `_run_one`,
`_resume_armed_session`), `app/catalog.py` (ID cố định), `app/config.py` (SniperSettings).
Đã chạy: `.venv/bin/python -m unittest discover -s tests` → 81/81 OK. Đã giải mã các mốc giờ trong phản hồi get-by-transaction.
Không gọi API Vinhomes, không ssh, không chạy script nào trong `.analysis/`.

## Verdict: **fix-implementation**

- Hôm nay hướng đặt thuần API (#002, #003) lần đầu đặt được sân trong một phiên 08:30: vé 4/12 18:00 Tonkin, txn 5849030,
  đặt lúc 08:31:15,5 (T+75,6s). Vé đi qua đúng phễu `booking-time ∥ places → ticket-info 200 → book`. Vậy kết quả hôm nay không
  cho thấy hướng này sai.
- Nhưng vé này do **bước 4 của script thí nghiệm** đặt (đợt thử muộn ~T+65s), không phải code sản phẩm. Code đang hẹn cho 4/12
  dừng hẳn trước T+15s và không có đợt thử muộn. Sáng mai, nếu lặp lại mẫu 29–31/10 (930 trong vài giây đầu), code sẽ bỏ cuộc
  trong khi sân có thể vẫn còn, như hôm nay sân 18:00 Tonkin còn trống ở T+74,7s. Phải sửa chỗ này trước 08:30 ngày 4/12.
- Lượt 1 ("code thật") **không đo được gì về code thật**. Nhiều khả năng chính lệnh places 10:00 mà script gửi song song đã làm
  cả 3 lệnh ticket-info 18:00 bị 1321 (mục 2). Hai kết luận tự động ở cuối log ("M1 SAI → giữ nối đuôi", "H2 ỦNG HỘ") không có cơ
  sở (mục 3).

## Lý do (bằng chứng)

### 0. Dòng thời gian

T = 08:30:00,041 giờ máy. Mốc gửi = mốc về − thời lượng in trong log.

| Lệnh | Ai gửi | Gửi | Về | Kết quả |
|---|---|---|---|---|
| places 18:00 Tonkin | code thật | T+0 | T+552 (cf HAM) | CL06 trống |
| places 10:00 Tonkin | script | T+0 | T+734 (cf FRA) | CL06 trống |
| booking-time | code thật | T+0 | T+1356 | 591 = 18:00, khớp ID đoán |
| ticket-info 18:00 đón đầu | code thật | ~T+202 | T+2718 | **1321** |
| ticket-info 18:00 lần 2 (sau khi cả 2 lệnh xem đã về) | code thật | ~T+2720 | T+7065 | **1321** |
| ticket-info 18:00 lần 3 | code thật | ~T+7366 | T+8815 | **1321** |
| ticket-info 10:00 | script | ~T+9117 | T+9892 | 200 |
| book 10:00 nối đuôi | script | ~T+9218 | T+9634 (về TRƯỚC ticket-info) | 930 |
| book 10:00 sau ticket-info 200 | script | ~T+9893 | T+12129 | 930 |
| booking-time + places 18:00 Tonkin + MIK | script | ~T+74,2s | ~T+74,7s | Tonkin CL06 trống; MIK CL05 `isFull: true` |
| ticket-info 18:00 Tonkin | script | ~T+74,70s | T+75,09s | 200 |
| book 18:00 Tonkin | script | ~T+75,09s | T+75,63s | **ĐẶT ĐƯỢC**, giữ vé |

- Trong T+0…T+12s server nghẽn, mỗi lệnh mất 0,5–4,3s. Tới T+74s chỉ còn 0,4–0,5s.
- Probe lúc 08:56: places trả 1102 vì hạn mức ngày 4/12 đã dùng. get-by-transaction xác nhận vé 4/12 18:00–20:00 Tonkin
  (`startTime` 1796382000000 = 4/12 18:00 giờ VN, `createdDate` = 3/12 08:31:15,5).

### 1. Sân 18:00 còn trống ở T+74,7s, nhưng code đang hẹn không bao giờ hỏi lại ở mốc đó

- Trước hôm nay có 6 lần book 18:00 trong khoảng T+3…T+16s (29–31/10), tất cả đều 930. Chưa lần nào kiểm lại sân sau đó: P0 trong
  review sáng 2/12 chưa từng được đưa vào code sản phẩm. Ngày 11/07, tool bị 930 rồi owner đặt tay được.
- Hôm nay: lúc T+74,7s sân 18:00 Tonkin còn trống và đặt được ngay. Sân 18:00 MIK thì đã kín ở cùng mốc, nghĩa là khung 18:00 có
  người tranh và đã có người đặt được trong 75s đầu.
- Hôm nay không có lệnh book 18:00 nào trước T+75s, nên dữ liệu **không** cho biết 930 lúc đầu là giả hay thua thật. Nó chỉ cho
  biết: có ít nhất một ngày sân 18:00 còn trống sau T+60s. Cộng với ngày 11/07, A12 đã có 2 quan sát ngược chiều và chưa có quan
  sát nào ủng hộ trực tiếp.
- Code đang deploy là 22acf2d (từ đó tới HEAD chỉ đổi `docs/` và `ops/`). Hành vi của nó:
  - `make_resolve_book_attempt` gặp 930 thì bỏ sân đó. Hết sân thì trả "hết sân trống khớp tiêu chí" với `retryable=False`
    (`app/booking.py` dòng 521–525).
  - `sniper.run` dừng theo kết quả đó, rồi `_run_one` ghi `failed` (`app/main.py` dòng 683–697).
  - Cửa sổ burst 15s. Mặc định trong `app/config.py` (dòng 150–152) là tối đa 3 phát. Cấu hình thật trên vps2 lại là
    "cửa sổ 15000ms, cách 1000ms, tối đa 5 phát" (dòng 2 của log thí nghiệm, đọc từ `AppConfig.load()` trên VPS).
  - Sau T+15s không có nhánh nào gọi lại places hay book. Test `test_all_choices_sold_out_stops_instead_of_retrying` khoá hành vi
    này ở tầng attempt.
- Kết luận: **code sản phẩm không tái hiện được lần đặt được hôm nay**. Phân loại: implementation bug, nằm ở quyết định `[agent]`
  #004 ("hết lựa chọn → dừng"). Quyết định này được thiết kế dựa trên A12, mà A12 chưa từng được kiểm.

### 2. Lượt 1 bị chính thí nghiệm làm nhiễu, nên không đo được tốc độ hay đường đón đầu của code thật

- Ticket-info 18:00 lần 2 gửi **sau** khi booking-time và places 18:00 đã về (trễ hơn lần lượt 1,4s và 2,2s), vậy mà vẫn bị 1321.
  Theo A3 và §4h thì lúc đó gate phải qua. Ngày 30/10 và 31/10, ticket-info gửi trong đúng tình huống này đều trả 200.
- Khác biệt duy nhất chỉ ra được: ở T+0 script gửi thêm places **10:00** song song, và lệnh này về sau places 18:00.
- **Giả thuyết H4:** gate của ticket-info chỉ nhớ khung được xem gần nhất. Xem một khung khác sau đó thì khung cũ bị đè.
  - H4 khớp mọi dòng log hôm nay: 3 lần 1321 cho 18:00 (khung xem gần nhất là 10:00), ticket-info 10:00 trả 200, rồi bước 4 xem lại
    18:00 thì ticket-info 18:00 trả 200.
  - H4 cũng khớp ca chưa tách được ở §4k: "90s sau, có xem khung khác ở giữa → 1321 (chưa tách được: hết hạn hay bị lượt xem khác đè)".
- A6 (real-probe) chỉ chứng minh "nhớ theo khung, không theo khu" trong trường hợp xem **một** khung. Chưa ai kiểm việc nhớ hai khung
  cùng lúc. #009 lại dựa vào đúng điều đó: viết "places 10:00 ở T+0 đủ cho ticket-info 10:00" và ngầm định khung 18:00 không bị ảnh
  hưởng.
- **Giả thuyết thay thế H5:** lúc nghẽn, trạng thái gate không nhất quán giữa các node, nên ticket-info bị 1321 trong vài giây dù 2
  lệnh xem đã xong. Ghi chú thêm: places 18:00 đi qua colo Cloudflare HAM, còn mọi ticket-info đi qua FRA. Nếu H5 đúng thì sáng mai
  đường đón đầu và phễu thường của code sản phẩm cũng sẽ gặp lại. H4 giải thích được nhiều hơn mà không cần trùng hợp, nhưng cả hai
  đều chưa có probe.
- Hệ quả:
  - Mục "Outcome" của memo #003 (book gửi lúc T+?) và của #008 vẫn chưa có dữ liệu, vì lượt 1 không gửi lệnh book nào. Lần bắn 4/12
    vẫn là lần đo đầu tiên của code sản phẩm lúc 08:30.
  - Cấu hình ngày mai chỉ có 18:00 (MIK + Tonkin), mọi lệnh xem cùng một khung, nên H4 không gây hại. H4 gây hại khi target có từ 2
    giờ trở lên, hoặc khi lặp lại thí nghiệm theo kiểu #009.

### 3. Hai kết luận tự động ở cuối log không có cơ sở

- **"M1 lúc nghẽn: SAI (book nối đuôi qua cổng → giữ nối đuôi)".** Book 10:00 nối đuôi về ở T+9634, trước ticket-info (T+9892), và
  nhận **930** chứ không phải 1321. 930 chỉ có nghĩa "đã qua cổng" nếu server xét gate trước khi xét hết chỗ (A17), mà A17 vẫn
  unverified. Có một bằng chứng nghiêng về phía ngược lại: ngày 11/07, lệnh book không đi phễu lúc 08:30 nhận 930 chứ không phải 1321.
  Vậy điểm dữ liệu này không bác M1 mà cũng không xác nhận M1. Kill criteria của #008 chưa chạm, và cũng chưa được gỡ.
- **"H2: ỦNG HỘ".** Lượt 3 (ticket-info 200 rồi mới book) bị 930 ở T+12,1s, trong khi places báo trống ở T+0,7s. Nhưng trong 11s đó
  người khác hoàn toàn có thể đặt sân 10:00. Sau khi giữ vé 18:00, places trả 1102 nên không xem lại được 10:00. Vì vậy bằng chứng
  H2 từ 10:00 là **yếu**. Bằng chứng mạnh hơn trong hôm nay là mục 1 (18:00 còn trống ở T+74,7s), và script không tính tới nó.

### 4. Hôm nay xác nhận thêm được gì (real-probe lúc cao điểm)

- A1: API mở đúng 08:30. Phát đầu (đã lùi 166ms để bù sai số đo giờ) không dính 1059.
- A11: booking-time thật trả 591 = 18:00.
- A8: sau khi đặt, places trả 1102. Hạn mức tính cho cả ngày chơi và chặn luôn các lệnh xem.
- A4 với ticket-info: gửi 4 lệnh trong ~9s, lệnh thứ 4 vẫn 200, nên ticket-info không bị giới hạn 3 lệnh/60s (khớp §4i).
- Phễu tuần tự `booking-time ∥ places → ticket-info 200 → book` ở T+74s: **real-probe cao điểm, 1/1**. Đây là chuỗi duy nhất từng đặt
  được sân trong một phiên 08:30.

### 5. Lựa chọn `[agent]` đang bị đối xử như constraint

- #004: "930 → bỏ hẳn sân" và "hết lựa chọn → dừng". Hai luật này chỉ đúng khi A12 đúng, mà A12 vẫn unverified và đã có 2 quan sát
  ngược. Đây là lựa chọn thiết kế, không phải giới hạn của API. Rate-limit 3 lệnh/60s chỉ buộc phải chờ ≥60s mới thử lại, không buộc
  phải dừng hẳn.
- `burst_window_ms = 15000` và `max_attempts` (mặc định 3, trên vps2 là 5) là cấu hình do agent chọn. Không có giới hạn bên ngoài nào buộc phiên bắn kết thúc
  ở T+15s.
- #009 coi "xem 2 khung song song thì không ảnh hưởng nhau" là hệ quả của A6. A6 chưa bao giờ kiểm trường hợp này (mục 2).

## Giả định rủi ro

| # | Giả định | Trạng thái | Ghi chú |
|---|---|---|---|
| A12 | 930 lúc 08:30 = sân vừa bị người khác đặt | unverified, **2 quan sát ngược** (11/07; 3/12 sân 18:00 trống ở T+74,7s) | Hôm nay không có book 18:00 sớm, nên chưa bác trực tiếp |
| L1 (mới) | Thử muộn ở ~T+65s (xem lại → ticket-info → book) đặt được sân 18:00 | **real-probe cao điểm 1/1** (3/12) | Chưa biết tần suất. Cùng mốc đó MIK đã kín |
| H4 (mới) | Gate ticket-info chỉ nhớ khung xem gần nhất, xem khung khác thì bị đè | unverified; khớp toàn bộ log hôm nay và §4k | Không ảnh hưởng cấu hình mai (1 khung). Ảnh hưởng target nhiều giờ và thí nghiệm kiểu #009 |
| H5 (mới) | Lúc nghẽn, ticket-info có thể bị 1321 vài giây dù 2 lệnh xem đã xong | unverified | Nếu đúng thì sáng mai cũng dính. Log cf-ray giúp đọc |
| A6 | Gate nhớ theo khung, không theo khu, ≥10 phút | real-probe cho **một** khung; hai khung **chưa kiểm** | Nên tách thành A6 và H4 |
| A3 (cao điểm) | ticket-info gửi sau khi 2 lệnh xem đã về → 200 | real-probe 30–31/10; hôm nay **không đọc được** (nhiễu H4) | Không coi hôm nay là bác bỏ A3 |
| M1 | Book qua gate ⇔ book về sau ticket-info | unverified; điểm 3/12 không phân biệt được (phụ thuộc A17) | Không ghi là "sai lúc nghẽn" |
| A17 | Server xét 1321 trước 930 | unverified; ngày 11/07 nghiêng về KHÔNG | Quyết định cách đọc mọi lần 930 |
| — | Service trên vps2 đang hẹn 4/12 với bản 22acf2d | chưa kiểm (review không ssh) | Kiểm trước và sau mọi lần deploy |

## Options (cho lần bắn 2026-12-04 08:30)

**A. Thêm đợt thử muộn vào code sản phẩm và deploy trước 08:30 ngày 4/12.** (khuyến nghị)
- Nội dung (đặt ở tầng `_run_one`, không sửa luật của `make_resolve_book_attempt` và không sửa test hiện có):
  - Điều kiện chạy: phát T+0 kết thúc không thành công vì 930, hết sân, hết ngân sách, hoặc ticket-info không qua.
  - Thời điểm: chờ tới khi đã ≥60s kể từ lệnh book và lệnh xem đầu tiên (~T+65s).
  - Chuỗi lệnh: lặp đúng bước 4 hôm nay. booking-time ∥ places 18:00 cho mọi khu, ghi `isFull` từng sân. Sân nào trống thì
    ticket-info 200 rồi mới book (tuần tự, không nối đuôi, không đón đầu). Bị 930 thì sang sân kế.
  - Dùng trạng thái mới, để sân đã bị 930 lúc T+0 được thử lại.
  - Không chạy khi: đã đặt được, gặp 1102, gặp 401 mà không đăng nhập lại được, hoặc đã có một POST không rõ kết quả.
  - Tuỳ chọn: thêm đợt 2 ở ~T+130s, nếu places vẫn báo trống mà book bị 930.
  - Gia hạn `need_until` của token để phủ hết đợt muộn. Log cf-ray, Date và body của mọi lệnh.
- Đáp ứng goal thế nào: tái hiện đúng chuỗi duy nhất từng đặt được sân lúc 08:30. Phần T+0 (nối đuôi, theo yêu cầu owner cho ngày 2)
  giữ nguyên, nên phép thử nối đuôi của ngày 2 vẫn giữ nguyên giá trị.
- Chi phí chuyển: nhỏ.
  - Sửa `main.py`, có thể thêm một hàm nhỏ trong `booking.py`.
  - Viết 2–3 test mock: (1) T+0 toàn 930, đợt muộn còn sân trống → đặt được; (2) đợt muộn `isFull` → không book.
  - Deploy bằng `ops/deploy.sh` (lệnh này restart service), rồi kiểm `_resume_armed_session` đã khôi phục lịch: ngày chơi 5/12, giờ
    bắn 08:30:00,05.
- Rủi ro: deploy lỗi thì hỏng luôn lần bắn đã hẹn. Giảm rủi ro bằng cách:
  - chạy đủ test,
  - chạy khô `_run_one` với server giả,
  - đặt hạn chốt (ví dụ 07:30 ngày 4/12); quá hạn mà chưa kiểm xong thì không deploy.
  - Chi phí thêm lên server: 3–5 lệnh GET và 1–2 lệnh book lúc ~08:31, vẫn trong khung giờ cho phép.
- Đảo ngược được: có (bản cũ là 22acf2d).

**B. Giữ nguyên service, chạy một tiến trình riêng một lần lúc ~08:31:05 ngày 4/12 (chỉ bước 4 của script hôm nay).**
- Đáp ứng goal thế nào: giống A nhưng chỉ cho ngày mai, và không đụng vào service đã hẹn.
- Chi phí chuyển: rất nhỏ, vì script đã có và đã chạy thật.
- Rủi ro:
  - Tiến trình riêng phải đăng nhập, mà đăng nhập sẽ đá phiên của service (A5). Chỉ an toàn khi service đã xong: cửa sổ 15s, thêm
    15s nếu đi nhánh 401.
  - Đây là lớp bù nằm ngoài sản phẩm (giữ lâu thì thành signal 7).
  - Nó thao tác trên tài khoản thật bằng code chưa qua quy trình của sản phẩm.
- Đảo ngược được: có. Chỉ dùng làm dự phòng một lần, khi A không kịp.

**C. Không đổi gì cho 4/12; làm đợt thử muộn cho các ngày sau.**
- Đáp ứng goal thế nào: ngày 2 chạy đúng như owner đã hẹn, không có rủi ro deploy.
- Chi phí: nếu sáng mai lặp lại mẫu "930 lúc đầu nhưng sân còn trống về sau" thì mất sân 5/12.
- Đảo ngược được: có.

## Khuyến nghị

- Chọn **A**. Theo CLAUDE.md, đây là thay đổi thuật toán gọn trong một module, đảo ngược được, không đụng hard constraint. Owner cũng
  đã chọn đúng bước này trong thí nghiệm #009, và review 2/12 đã xếp P0 vào mức agent tự quyết. Vì vậy **agent chính tự quyết**:
  ghi memo, làm, rồi báo trong tóm tắt cuối. Trong tóm tắt phải nói rõ với owner hai điều: phần T+0 (nối đuôi) không đổi, và đợt muộn
  chỉ chạy khi phát T+0 thất bại.
- Nếu tới hạn chốt mà A chưa kiểm xong thì mặc định là **C**. **B** chỉ làm khi owner đồng ý, vì đó là một tiến trình ngoài sản phẩm
  đăng nhập vào tài khoản thật ngay sau giờ bắn.
- Giới hạn đợt muộn ở mức vài phút (1–2 đợt). Canh sân nhả kéo dài là hướng owner đã bác ngày 2/12; muốn kéo dài hơn thì phải hỏi owner.
- Chưa đầu tư thêm vào đòn bẩy tốc độ T+0 cho tới khi lần bắn 4/12 có log sạch: book gửi lúc T+?, và trả về mã gì.

### Probe đề xuất (không chạy trong review)

- **P-H4 (lúc vắng, không tạo vé):**
  - Chuỗi: đăng nhập → booking-time + places khung F1 → places khung F2 → ticket-info F1 (1321 ⇒ H4 đúng) → ticket-info F2 (kỳ vọng
    200) → places F1 → ticket-info F1 (đối chứng, kỳ vọng 200).
  - Điều kiện: cần một ngày chơi đang mở mà hạn mức còn trống. Ngày 4/12 đã hết (1102). Có thể thử ngày 3/12 với các khung còn lại
    trong hôm nay, nếu places không trả 1102; nếu không được thì chờ tới ngày có hạn mức trống.
  - Tránh 08:20–08:40. Đăng nhập sẽ đá phiên của service trên VPS. Service sẽ đăng nhập lại ở T-3 phút (#006), nên phải kiểm log
    lúc đó.
- **P-order (A17, lúc vắng, không tạo vé):** book một sân đang kín mà không gọi ticket-info. Trả 1321 ⇒ server xét gate trước; trả
  930 ⇒ server xét hết chỗ trước. Điều kiện hạn mức giống P-H4.
- **P-peak (thụ động, sáng 4/12):** log mọi lệnh kèm cf-ray, Date và body (như hook của script). Đợt muộn ghi `isFull` của từng sân.
  Phần T+0 ghi book nối đuôi trả mã gì và được gửi lúc T+?.

## Điểm phải trả lời

1. Code đang hẹn cho 4/12 dừng trước T+15s và không có đợt thử muộn. Trong khi đó, lần đặt được duy nhất lúc 08:30 tới nay đến từ
   một đợt thử muộn ở T+75s. Phải thêm đợt thử muộn trước 08:30 ngày 4/12 (Option A), hoặc ghi lý do không thêm và báo owner.
2. Không ghi kết luận "M1 SAI lúc nghẽn → giữ nối đuôi" của script. Book nối đuôi trả 930, và 930 chỉ đọc được khi đã biết A17. M1
   giữ trạng thái unverified. Kill criteria #008 chưa chạm và cũng chưa được gỡ.
3. Lượt 1 bị nhiễu (H4/H5). Phải ghi vào #009 rằng lượt 1 không đo được code thật, và mục "Outcome" của memo #003/#008 vẫn trống.
   Thêm H4 và H5 vào bảng Assumptions với trạng thái unverified. Ghi rõ A6 chỉ là real-probe cho trường hợp một khung.
4. Cập nhật A12 bằng quan sát 3/12: lúc T+74,7s sân 18:00 Tonkin còn trống, sân 18:00 MIK đã kín. Ghi rõ bằng chứng H2 từ khung
   10:00 là yếu, vì 1102 không cho xem lại.
5. Đợt thử muộn phải:
   - dùng trạng thái mới, để thử lại cả sân đã bị 930;
   - đi phễu tuần tự, không nối đuôi, không đón đầu (vì M1 chưa kiểm);
   - gia hạn `need_until`;
   - không chạy khi đã đặt được, gặp 1102, hoặc có POST không rõ kết quả;
   - nằm ở tầng `_run_one`. Không sửa hay nới `test_all_choices_sold_out_stops_instead_of_retrying` (signal 6).
6. Nếu deploy: đặt hạn chốt, chạy khô với server giả trước. Sau khi restart, kiểm log khôi phục lịch: ngày chơi 5/12, đúng giờ bắn,
   MIK + Tonkin, nối đuôi bật. Quá hạn mà chưa xong thì giữ bản đang hẹn.
7. Đợt muộn chỉ kéo dài vài phút. Muốn canh lâu hơn thì phải hỏi owner, vì ngày 2/12 owner đã bác "canh sân nhả" khi nó được đưa ra
   như một hướng thay thế.
8. Báo owner:
   - vé 4/12 18:00–20:00 Tonkin (txn 5849030) đang được GIỮ;
   - vé này do bước thử muộn của script đặt, không phải code sản phẩm, nên không được hiểu là "tool đã chạy được lúc 08:30";
   - hạn mức ngày 4/12 đã dùng, nên mọi probe cần ngày 4/12 đều bị chặn.
9. (Ghi chú, không chặn) Nếu owner bật thêm giờ khác ngoài 18:00 thì target nhiều khung sẽ bị H4 đe doạ. Cần chạy P-H4 trước, hoặc
   hiện cảnh báo cho owner.
