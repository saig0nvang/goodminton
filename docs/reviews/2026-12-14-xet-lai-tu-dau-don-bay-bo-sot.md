# Review 2026-12-14 — Xét lại từ đầu: còn cách / đòn bẩy nào bị bỏ sót? (#016 và toàn bộ hướng)

**Lý do gọi:** owner yêu cầu xét lại, không phải signal số. Nguyên văn owner 14/12: "nghiên cứu lại từ đầu, còn cách nào mà ta có thể bỏ sót không?"

**Đã tự kiểm (không gọi API Vinhomes, không đăng nhập, không ssh, không sửa code):**
- Đọc `docs/decisions.md` (Owner brief, Assumptions, #001–#016, các memo), `docs/api_notes.md`, `docs/STATE.md`, 5 review cũ.
- Đọc log thật: `.analysis/vps-sniper_runs-2026-12-14.log` (5/12, 6–7/12), `…-2026-12-04.log`, `vps-peak-runs-2026-10-29_31.log`, `peak-experiment-2026-12-03.log`, `probes-2026-12-03.log` (gồm 4 lần chạy khô 14/12).
- Đọc capture app thật `.analysis/capture.jsonl` (27/10), chi tiết vé `.analysis/detail-2555594.json`, danh sách hàm/chuỗi của app (`utility-functions.json`, `strings.txt`), tính lại giờ tạo vé từ `history-2026-12-03.json`.
- Đọc `app/booking.py::make_single_shot_attempt`, `app/catalog.py`, `app/client.py`, `app/sniper.py`, `app/main.py`, `app/config.py`.
- Chạy `.venv/bin/python -m unittest discover -s tests` → 165 test, OK.
- Mô phỏng cục bộ (không mạng): code thật `make_single_shot_attempt` + server giả có độ trễ kiểu 5/12 (trước T+19: places 1,8s, ticket-info 4,5s; sau đó 0,35/0,4s; book 0,35s; sân luôn trống, book luôn 930), cấu hình như phát 15/12.

Brief của agent chính chỉ nêu nơi có bằng chứng và ràng buộc vận hành; không mâu thuẫn dòng `[owner]` nào.

## Verdict: **fix-implementation**

- **Hướng #016 (bấm lại như owner bấm tay) đứng được.** Nó khớp mọi bằng chứng cao điểm đang có và khớp lời owner 14/12. Không có bằng chứng nào cho thấy một hướng khác rõ ràng tốt hơn; **không đổi hướng trước khi có log phát 15/12**.
- **Nhưng cấu hình đã cài cho phát 15/12 không làm đúng điều nó tự nêu** (mục 1): trần 30 lệnh book hết ở ~T+42…T+50, sớm hơn mọi mốc muộn đã đo được là sân còn đặt được (T+53,5; ≥T+57,6; T+75,6). Và vòng lặp không bao giờ đụng tới MIK chừng nào Tonkin còn báo trống (mục 2).
- **Câu owner hỏi — có bỏ sót gì không:** có 11 đòn bẩy / giả thuyết chưa thử hoặc chưa kiểm bằng probe thật (mục 5). Hai cái đáng giá nhất không cần đổi hướng: sức bền + phủ cả hai sân (mục 1–2), và giả thuyết "giữ chỗ theo ticket-info" chưa từng kiểm (mục 3). Phần còn lại phần lớn cần owner quyết.

## Lý do (bằng chứng)

### 1. Implementation bug — trần 30 lệnh hết trước lúc sân còn đặt được

Ý định ghi trong #016 (bổ sung 14/12 chiều): nâng 8/T+90 lên 30/T+180 vì "trần 8 lệnh có thể hết TRƯỚC lúc sân còn trống mà đặt được (5/12 Tonkin trống tới T+57+; 3/12 đặt được T+75,6)", và "điều kiện dừng chính vẫn là đặt được hoặc mọi sân đã chọn kín".

Đo được:
- Nhịp thật giờ vắng (`.analysis/probes-2026-12-03.log`): 14:53 `fast_rebooks=0` → 20 lệnh book trong 22s (1,1s/lệnh); 14:55 `fast_rebooks=3` → 12 lệnh trong 11,5s (1,0s/lệnh).
- Mô phỏng với độ trễ 5/12, `max_books=30`, `retry_until_s=180`:
  - `fast_rebooks=3` (cấu hình phát 15/12): lệnh book ở T+6,3 / 7,3 / 8,3 / 9,3 / 16,0 … rồi 1 lệnh/giây; **lệnh thứ 30 ở T+41,6**, dừng "đã gửi đủ 30 lệnh book".
  - `fast_rebooks=0`: lệnh thứ 30 ở **T+49,4**.
  - Cho server giả bắt đầu nhận ở T+57,6 hoặc T+75: cả hai trường hợp tool **thua** dù sân còn trống suốt.
- Mốc muộn đã đo lúc 08:30: 31/10 owner đặt được Tonkin ở T+53,5; 5/12 Tonkin còn trống tới ≥T+57,6 (chưa ai được nhận); 3/12 tool đặt được Tonkin ở T+75,6.

Hệ quả:
- Hạn T+180 không bao giờ là điều kiện dừng. Trần 30 lệnh mới là cái dừng, ở ~T+42…50.
- Sau khi hết trần, code chỉ còn theo dõi tới T+60 (`booking.py` dòng 1192), không có lệnh book muộn nào (`late_waves` không chạy ở chế độ `single_shot`, `main.py` dòng 797).
- Trần 30 là lựa chọn `[agent]`. Dòng `[owner]` 14/12 là bấm lại "tới khi đặt được hoặc sân kín hẳn". Khi trần hết mà sân còn trống thì lựa chọn `[agent]` đang thắng dòng `[owner]`.
- Kill criteria #016 ("3 phát liền không lệnh nào được nhận trước khi sân kín → báo owner") sẽ đọc sai: 3 phát thua vì hết lệnh sớm trông giống hệt "bấm lại không giúp" hoặc A27.

Test không chạm tới: `test_stops_at_max_books` chỉ kiểm dừng đúng số lệnh, không test nào kiểm "30 lệnh phủ được tới mốc nào với độ trễ lúc đông".

### 2. Vòng bấm lại chỉ đánh một sân

- `_look_again` (dòng 992–1008) xem theo thứ tự ưu tiên và dừng ở khu đầu tiên còn sân trống. Tonkin còn báo trống thì mọi lệnh book đều vào Tonkin; MIK không được xem lại, không được book. Mô phỏng: CL05 chỉ có 1 lần xem (T+0) trong cả phiên.
- 5/12: MIK được người khác đặt ở T+34,6…37,6, trong khi Tonkin tới ≥T+57,6 vẫn chưa ai được. Với vòng lặp hiện tại, cả 30 lệnh vào Tonkin và hết ở ~T+42; cơ hội MIK ở ~T+35 bị bỏ qua.
- Quyền book giữ được song song cho 2 sân (đo lúc đông 4/12: ticket-info CL05 rồi CL06, book CL05 vẫn qua cổng — #015). Xen kẽ Tonkin/MIK trong các lệnh "book lại ngay" không tốn thêm lệnh xem.
- Dòng `[owner]` 4/12 "Tonkin trước, MIK sau" là trả lời cho thứ tự của **một** lệnh book. Dòng goal 2/12: "mục đích chính chỉ mik + tonkin". Diễn giải "không đụng MIK chừng nào Tonkin còn trống" trong vòng bấm lại là của agent, chưa hỏi owner.
- Phụ: vì vòng lặp không xem MIK, log 15/12 sẽ không cho biết MIK kín lúc nào trong lúc đang bấm Tonkin (chỉ biết từ lúc hết trần tới T+60).

### 3. Giả thuyết chưa từng kiểm: "giữ chỗ" gắn với ticket-info hoặc lệnh book của người khác (H3)

- H3 được nhắc ở kill criteria #010 và trong ô A12 ("chưa loại được: có người giữ chỗ"), nhưng **không có dòng trong bảng Assumptions và không có probe nào**. Với một tài khoản thì không kiểm được: tài khoản không tự tranh với chính nó.
- Vì sao đáng để ý:
  - Lệnh book 930 lúc đông trả về rất nhanh (4/12: 0,30s; 5/12: 0,36s) trong khi cùng lúc ticket-info mất 3,7–5,7s. Kiểu "từ chối nhanh" hợp với khoá / giữ chỗ hơn là một giao dịch đặt chỗ đầy đủ.
  - Sân duy nhất của Tonkin, khung hot, trống 53–75s trong 3 ngày đo. Nếu mỗi lệnh có xác suất được nhận ngẫu nhiên thì với nhiều người cùng bấm, sân không thể trống lâu vậy. Hợp hơn với "có một thời điểm sân bắt đầu nhận, ai gửi ngay sau đó thì được".
  - Cách owner thắng tay luôn là vòng đủ: trở lại → vào lại bước cuối (ticket-info) → đặt.
- Hệ quả nếu H3 đúng: thứ cần dày là **vòng ticket-info → book**, không phải lệnh book trên quyền cũ. `single_fast_rebooks=3` khi đó làm 3/4 số lệnh book vô ích và ăn 3/4 trần 30 lệnh.
- Số liệu đã có về `fast_rebooks`: sau khi hết nghẽn, vòng đủ 1,1s/lệnh, book lại ngay 1,0s/lệnh (hai lần chạy khô 14/12). Tức sau ~T+19 nó gần như không tăng mật độ, chỉ bỏ 3/4 số lần xem + ticket-info. Lợi thật chỉ nằm ở đoạn nghẽn (T+5…T+19).
- `[owner]` 14/12 "bật luôn" là dòng owner, giữ nguyên cho phát 15/12. Nhưng câu hỏi agent đưa owner lúc đó chỉ nêu "một vòng đủ mất 2–6s lúc đông", chưa nêu hai điểm trên.

### 4. Các điểm khác tự kiểm được

- **Số liệu #016 khớp log.** 14:38 book Tonkin 930 → xem → MIK → ticket-info → book lần 2 đặt được, đã hủy. 14:40 / 14:53 / 14:55: 6 / 20 / 12 lệnh book đều 930, không 1321. Đúng như decisions ghi.
- **Thân ticket-info không báo trước được 930.** 3/12 lúc đông: thân ticket-info ở T+9,9 (ngay trước 930) và ở T+75,1 (ngay trước lệnh đặt được) giống nhau từng trường (`peak-experiment-2026-12-03.log`).
- **"Thêm giờ" (extra booking) đã loại được bằng dữ liệu có sẵn:** app có `utilityExtraBooking`, `/extra-booking`, nhưng vé cầu lông trả `enableExtraOrder: false` (`detail-2555594.json`, `capture.jsonl` dòng 40, 59). Không phải đường đi.
- **Khác biệt request tool/app chưa ghi ở A27:** app gửi `bookingDate` = giờ mở màn hình + 24h (capture 27/10: mở 10:05:09, gửi `…10:05:07` hôm sau); tool gửi 12:00 trưa ngày chơi, cố định (`catalog.booking_date_ms`). Giờ vắng không ảnh hưởng (hàng chục lần đặt được). Lúc đông chưa có dữ liệu. Ngoài ra tool gửi `device-inf` của máy ảo (`sdk_gphone_x86_64`) và `app-version-name: 1.6.0` (A10b chưa kiểm app đã ra bản mới chưa). Câu "request giống hệt từng byte" trong STATE/decisions đúng về cấu trúc và `cs`, không đúng về giá trị `bookingDate`.
- **VPS ở châu Âu.** Log ghi giờ máy 02:30 cho 08:30 VN, cf-ray qua HAM/FRA. Mỗi lệnh ~0,35–0,5s khi server không nghẽn. A14 vẫn unverified.
- **403 Cloudflare 7/12 chưa rõ nguyên nhân.** Sau 4/12 và 5/12 chạy bình thường, 7/12 08:27 bị 403 trang HTML; tối 6/12 tool đã gửi 44 lệnh đăng nhập (36 lệnh đầu cách ~3s) vào máy chủ đang 503, sáng 7/12 gửi thêm 59 lệnh. 14/12 14:25 hết chặn. Chưa có lần nào chạy lúc 08:30 từ sau đó. Phát 15/12 là phép thử đầu tiên; bản sửa #016 chỉ ngừng dội lệnh đăng nhập, không có đường dự phòng nếu IP vẫn bị chặn lúc 08:30.
- **7 sáng không đo (8–14/12).** Mỗi ngày chỉ có một cơ hội đo lúc đông (A8). Probe P của review 6/12 chưa chạy lần nào.

### 5. Các hướng / đòn bẩy chưa thử hoặc chưa kiểm bằng probe thật

| # | Đòn bẩy | Trạng thái | Bằng chứng là chưa thử | Giá trị kỳ vọng | Ai quyết |
|---|---|---|---|---|---|
| L1 | Sức bền: bấm lại phủ tới ≥T+90…180 | chưa có (trần hết ~T+42–50) | mục 1 | cao — 3/3 ngày đo muộn, sân còn đặt được sau T+50 | agent (cấu hình), báo owner |
| L2 | Phủ cả Tonkin và MIK trong vòng bấm lại (xen kẽ) | chưa có | mục 2; mô phỏng CL05 1 lần xem | cao nếu mỗi sân "mở" ở mốc riêng (5/12: MIK ~T+35, Tonkin >T+57) | hỏi owner (chạm "Tonkin trước, MIK sau") |
| L3 | Kiểm H3 "giữ chỗ theo ticket-info / khoá" | unverified, không có trong bảng | không probe nào trong `.analysis/`; cần 2 tài khoản | cao về thông tin: quyết định nên dày lệnh book hay dày vòng ticket-info | đọc log 15/12 trước (miễn phí); probe 2 tài khoản thì hỏi owner |
| L4 | Probe cơ chế lúc 08:30 trên khung không ai tranh, ngày owner không chơi (P của review 6/12) | chưa chạy | 8–14/12 không có phát nào; bước 5 của #014 chưa hẹn | cao về thông tin: mốc "bắt đầu nhận" có tồn tại không, chung hay theo sân | hỏi owner (xin phép thường trực cho sáng không chơi) |
| L5 | Hai lệnh book song song vào 2 sân (A22) | real-probe vắng 1/1, lúc đông chưa | ô A22: "Owner muốn một phát → KHÔNG dùng"; dòng owner đó đã được thay 14/12 | vừa; có thể ra 2 vé, phải hủy 1 (sân hủy không trống lại ngay — A15, thiệt cho cư dân khác) | hỏi owner |
| L6 | Tài khoản cư dân phụ cùng căn hộ | chưa xét | cấu hình sân: `allowSecondaryResident: true`, `ctLimitTicketByResidents: false` (`capture.jsonl` dòng 22); decisions chỉ có "tài khoản người quen" bị bác | vừa: 2 phiên độc lập (hết cảnh app điện thoại đá token), 2 luồng song song, và là điều kiện để probe L3. Chưa biết gate / giới hạn tần suất theo tài khoản hay căn hộ | hỏi owner (khác "người quen", nhưng vẫn là owner quyết) |
| L7 | Hàng chờ của app (`enableQueue`, `customer-utility-queue`) có bật cho sân cầu lông không | chưa đọc được | 3/12 09:47 gọi `app-detail-by-code` sai tên tham số (`code` thay vì `utilityCode`) → 400, không gọi lại; `enableQueue` không xuất hiện trong phản hồi nào đã lưu | thấp–vừa (owner chưa từng thấy màn hình hàng chờ); 1 lệnh chỉ đọc là biết | agent (giờ vắng, sau phát bắn) |
| L8 | Book cho ngày chưa mở (D+2) | chưa thử | api_notes §4k: "KHÔNG thử (lách `maxNumberOfDaysReservation`)"; booking-time của D+2 trả 200 (3/12 09:42); §4k: xem ngày chưa mở trả 200 | chưa biết. Có giá trị chẩn đoán: mã lỗi trả về là gì (nếu cũng là 930 thì 930 lúc 08:30 có thể là "chưa mở xong phía server"). Nếu đặt được thì đó là **lách luật đặt trước**, khác bản chất với tự động hoá thao tác hợp lệ | **phải hỏi owner**; reviewer không khuyến nghị dùng làm đường đặt chính |
| L9 | Chạy từ IP Việt Nam | unverified (A14) | VPS qua colo HAM/FRA; 403 ngày 7/12 chưa rõ | thấp cho tốc độ (nhịp đang bị chặn bởi khoảng cách 1s, không phải RTT); **cao nếu 403 lặp lại lúc 08:30** | hỏi owner (hạ tầng, chi phí) |
| L10 | Gửi request giống app hơn (`bookingDate` = giờ hiện tại + 24h, `device-inf` máy thật, phiên bản app hiện hành, thêm `classifies` / `total-point`) | chưa thử lúc đông | mục 4; A27 đóng bằng lời owner, không bằng probe | thấp (giờ vắng không khác); chi phí gần 0 | agent, sau khi có log 15/12; không đổi trước phát bắn |
| L11 | Canh sân nhả trong ngày, tool tự làm sau khi phát 08:30 thua | chưa đo tần suất nhả | A15: "độ trễ nhả chưa đo"; history: owner từng đặt tay được 18:00 MIK lúc 08:55 (30/8) | chưa biết | **owner đã bác 2/12** ("canh sân nhả"); chỉ mở lại nếu owner muốn — nêu ở đây vì bản tool-tự-làm không cần bấm điện thoại |

Đã xét và loại: thêm giờ vào vé có sẵn (`enableExtraOrder: false`); vé tháng (`monthlyTicket: false`); đăng ký từ khu khác (`allowRegisterFromOtherArea: false`); mồi hôm trước A18 (chỉ có ích nếu thua vì tốc độ, mà A12 đã bác); dời mốc lệnh đầu (mọi lệnh của tool ở T+0,7…T+17 đều 930).

### 6. Lựa chọn `[agent]` đang bị đối xử như constraint

1. `single_max_books=30` — "trần an toàn" của agent, đang là điều kiện dừng thực tế, trái lời owner "tới khi đặt được hoặc sân kín hẳn".
2. "Tonkin còn trống thì không đụng MIK" trong vòng bấm lại — suy từ dòng owner 4/12 vốn nói về một lệnh book.
3. A22 "KHÔNG dùng" — dựa vào dòng owner "Chỉ một phát duy nhất" đã được thay ngày 14/12; cần hỏi lại, không kế thừa.
4. `SINGLE_RETRY_GAP_S=1,0` — nhịp "như người bấm" là lựa chọn của agent. A21 mới đo tới 20 lệnh/22s lúc vắng.
5. "Book cho ngày chưa mở: KHÔNG thử" — agent tự kiềm chế, chưa từng đưa owner quyết.
6. VPS đặt ở châu Âu — lựa chọn hạ tầng cũ, chưa từng được xét lại sau 403.
7. "Mỗi phát cần owner hẹn" → 7 sáng không đo. Owner brief ghi "chỉ cài một lần".

A27 ("server xử lệnh tool và app như nhau") là dòng `[owner]`, reviewer giữ nguyên. Nó là nhận định về hệ thống ngoài, khớp capture giờ vắng 27/10, chưa có probe lúc đông. Phát 15/12 sẽ cho dữ liệu đầu tiên: có lệnh nào của tool được nhận trong T+5…T+60 hay không.

## Giả định rủi ro

| # | Giả định | Trạng thái | Ghi chú |
|---|---|---|---|
| mới | 30 lệnh book đủ phủ tới lúc sân còn đặt được | **bác bỏ bằng mô phỏng + nhịp thật giờ vắng** | hết ở T+42–50; mốc muộn đã đo: 53,5 / ≥57,6 / 75,6 |
| H3 | 930 lúc đông không phải do giữ chỗ / khoá gắn với ticket-info của người khác | **unverified, chưa có trong bảng** | nếu sai: `fast_rebooks` vô ích, cần dày vòng ticket-info |
| A20 | Quyền book sống qua lệnh 930 | real-probe **vắng** | nền của `fast_rebooks=3`; lúc đông chưa đo; code có chốt 1321 |
| A21 | Book 930 không bị tính vào giới hạn tần suất | real-probe **vắng** (20 lệnh/22s) | lúc đông chưa đo; nâng trần thì phụ thuộc mạnh hơn |
| A24 | Xem lại → ticket-info → book qua được | real-probe **vắng** | lúc đông chưa đo |
| A26 | Sau ~T+60 không còn 930 giả | unverified (n=1) | với trần hiện tại tool không bao giờ tới được mốc này |
| mới | IP của vps2 không bị Cloudflare chặn lúc 08:30 | **unverified** | 4/12, 5/12 được; 7/12 bị 403; 8–14/12 không có dữ liệu |
| mới | Mỗi sân có "mốc bắt đầu nhận" riêng, ai gửi ngay sau đó thì được | unverified (khớp 5/12, 31/10, 3/12) | đối lập: xác suất thấp theo từng lệnh. Log 15/12 phân biệt được một phần |
| A27 | Server xử lệnh tool như app lúc đông | dòng `[owner]`; chưa có probe lúc đông | khác biệt đã biết: `bookingDate`, `device-inf`, bỏ `classifies` / `total-point`, đường mạng |
| A14 | Mạng VPS chiếm đáng kể RTT | unverified | chỉ quan trọng nếu 403 lặp lại hoặc cần mật độ >1 lệnh/s |
| A10b | `cs` và header còn đúng với bản app hiện hành | unverified | owner xem số phiên bản trong app là biết, không tốn lệnh nào |

## Options

### Cho phát 15/12 (trần lệnh book) — cần trả lời trước 08:30

- **O1. Nâng `single_max_books` để hạn giờ hoặc "sân kín" mới là điều kiện dừng.** Khoảng 80 lệnh phủ tới ~T+90 (qua mọi mốc muộn đã đo); khoảng 170 phủ tới T+180.
  - Đáp ứng goal: đúng lời owner "tới khi đặt được hoặc sân kín hẳn".
  - Chi phí: đổi một số trong cấu hình trên vps2, phải hẹn lại phát (đăng nhập từ chính vps2). Không đổi code.
  - Rủi ro: A21 mới đo tới 20 lệnh lúc vắng. Nhiều POST hơn từ một IP vừa bị Cloudflare chặn hôm 7/12 chưa rõ lý do. Code đã có chốt dừng (2 lệnh 1321 liền, 3 mã lạ, 403/429). Đụng vào lịch đã hẹn ngay tối trước phát bắn.
  - Đảo ngược: có.
- **O2. Giữ 30 lệnh, ghi rõ giới hạn.** Phát 15/12 chỉ đo được tới ~T+42–50. Thua mà sân còn trống ở lần xem cuối thì **không** tính vào kill criteria "3 phát liền".
  - Chi phí: không. Rủi ro: mất thêm một buổi nếu hôm đó sân mở muộn, như 3/3 ngày đã đo muộn.
- **O3. Sửa code để giãn nhịp (dày lúc đầu, thưa dần) trước 08:30.** Không khuyến nghị: code chưa chạy khô thật mà đưa vào phát bắn.

### Sau phát 15/12 (theo log)

- **A. Giữ #016, sửa sức bền và phủ 2 sân (L1 + L2), đọc log để phân biệt H3.** Chi phí nhỏ, trong một module, đảo ngược được. Đây là đường mặc định.
- **B. Thêm một buổi probe cơ chế (L4) và/hoặc probe 2 tài khoản giờ vắng (L3 + L6).** Tốn một sáng owner không chơi hoặc một tài khoản phụ. Trả lời dứt câu "dày lệnh book hay dày vòng ticket-info", thay vì đoán thêm nhiều buổi.
- **C. Các đòn bẩy cần owner chọn (L5, L8, L9, L11).** Đưa owner một lần, kèm rủi ro từng cái. Không cái nào thay #016; chỉ cộng thêm.

## Khuyến nghị

1. **Trước 08:30 ngày 15/12:** trả lời O1 hay O2. Reviewer nghiêng **O1 với ~80 lệnh** nếu agent chính hẹn lại được an toàn và kiểm được cấu hình sau khi hẹn; nếu không chắc thì O2 và ghi rõ. Theo CLAUDE.md đây là thay đổi cấu hình gọn, đảo ngược được → **agent chính tự quyết**, ghi memo, báo owner trong tóm tắt. Không đổi gì khác trước phát bắn (giữ `fast_rebooks=3` theo lời owner).
2. **Ghi trước cách đọc log 15/12** (trước khi có kết quả): lệnh được nhận là lệnh vòng đủ hay lệnh book lại ngay; mốc; lệnh book lại ngay có bị 1321 không; lệnh thứ 30 ở mốc nào và sân lúc đó còn trống không; có 403 không.
3. **Sau phát:** làm phương án A. Riêng việc xen kẽ MIK thì hỏi owner một câu, vì chạm dòng "Tonkin trước, MIK sau".
4. **Hỏi owner một lượt** các mục L4, L5, L6, L8, L9, L11 (bảng mục 5), mỗi mục một dòng kèm rủi ro. L8 nêu rõ là lách luật đặt trước. Báo owner hai điều chưa được nêu khi họ chọn "bật luôn": `fast_rebooks` ăn trần lệnh, và sau khi hết nghẽn nó không tăng mật độ.
5. **Agent tự làm, giờ vắng, sau phát bắn:** L7 (1 lệnh đọc `app-detail-by-code?utilityCode=…` từ phiên đang có trên vps2); thêm H3, "30 lệnh đủ dài", "IP không bị chặn lúc 08:30" vào bảng Assumptions; sửa câu "giống hệt từng byte".
6. **Không khuyến nghị:** đổi hướng trước khi có log 15/12; thêm đòn bẩy tốc độ cho lệnh đầu; tăng mật độ quá 1 lệnh/s khi chưa biết cơ chế.

## Điểm phải trả lời

1. **Trần 30 lệnh (trước 08:30 15/12):** O1 hay O2? Nếu giữ 30: ghi vào decisions rằng phát này dừng ở ~T+42–50, và thua kiểu đó có tính vào kill criteria "3 phát liền" không.
2. **Sau khi hết trần mà sân còn trống:** tool làm gì? Hiện chỉ xem tới T+60. Có thêm lệnh muộn không, hay để trần đủ lớn cho hạn giờ quyết định?
3. **MIK trong vòng bấm lại:** hỏi owner có cho xen kẽ Tonkin / MIK khi cả hai còn trống không, hay giữ "hết Tonkin mới sang MIK". Kèm số liệu 5/12 (MIK ~T+35, Tonkin >T+57).
4. **H3 (giữ chỗ / khoá):** thêm vào bảng Assumptions với trạng thái unverified. Kế hoạch kiểm là gì — đọc log 15/12 theo tiêu chí ghi trước, hay probe 2 tài khoản?
5. **`fast_rebooks=3`:** báo owner hai hệ quả chưa nêu (ăn 3/4 trần; sau ~T+19 không tăng mật độ). Sau phát 15/12 giữ, tắt, hay chỉ bật trong đoạn nghẽn — dựa trên số liệu nào?
6. **403 Cloudflare:** nếu 15/12 lại bị 403 quanh 08:27–08:30 thì kết luận gì và làm gì (L9)? Ghi kill criteria trước.
7. **Các sáng không chơi:** xin owner phép thường trực để chạy probe cơ chế (L4), hay ghi lý do không xin. Từ 8/12 tới 14/12 đã bỏ 7 sáng.
8. **A22 / L5:** hỏi lại owner, vì lý do "KHÔNG dùng" dựa trên dòng owner đã được thay. Nêu rõ chi phí cho cư dân khác khi hủy vé thừa.
9. **L8 (book ngày chưa mở):** đưa owner quyết có chạy probe hay không, nói rõ đây là lách luật đặt trước; hoặc ghi lý do không đưa.
10. **L6 (tài khoản cư dân phụ cùng căn hộ):** hỏi owner; nêu rõ khác "tài khoản người quen" đã bị bác ở chỗ nào.
11. **L7 (hàng chờ):** chạy lệnh đọc đúng tham số, ghi kết quả vào api_notes.
12. **A27 / L10:** ghi các khác biệt đã biết (`bookingDate`, `device-inf`, phiên bản app) vào A27. Điều kiện nào thì mở lại (đề xuất: sau 2 phát đủ sức bền mà không lệnh nào của tool được nhận trong khi sân có người khác lấy).
13. **Tóm tắt cuối feature #016** có mục "Đã dựa vào / phải bù" ghi rõ: A20, A21, A24 chỉ đo lúc vắng; trần 30 lệnh; chỉ một sân.
