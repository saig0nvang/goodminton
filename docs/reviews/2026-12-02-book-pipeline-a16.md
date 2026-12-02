# Review 2026-12-02 (chiều): "book nối đuôi" sau khi probe 14:45 bác bỏ một phần A16

Người viết: path-reviewer (độc lập). Phạm vi: đòn bẩy "book nối đuôi" (`BOOK_PIPELINE_DELAY`,
`_pipelined`, tham số `pipeline`) trong `app/booking.py::make_resolve_book_attempt`, và cách nó dựa vào A16.
Đã đọc: `docs/decisions.md`, `.analysis/probe-pipeline-2026-12-02.log`, `.analysis/probe_book_pipeline.py`,
`.analysis/probe_fixed_early.py`, `.analysis/vps-peak-runs-2026-10-29_31.log`, review sáng nay
`docs/reviews/2026-12-02-peak-0830-latency.md`, `docs/api_notes.md` (§4·0, 4e, 4f, 4i, 4k), `app/booking.py`,
`app/main.py` (đường bắn, prewarm), `app/client.py`, `app/transport.py`, `app/booking_tokens.py`, `tests/test_booking.py`.
Đã chạy: `.venv/bin/python -m unittest discover -s tests` → 78/78 OK. Đã chạy 2 script tái hiện, chỉ dùng mock, không
gọi mạng (trong scratchpad của phiên, ngoài repo). Không gọi API Vinhomes, không ssh, không chạy gì trong `.analysis/`.

## Verdict: **fix-implementation**

Hướng tổng thể (#003: đi phễu live, ticket-info đón đầu, book ngay khi ticket-info 200) vẫn đứng. Riêng đòn bẩy
"book nối đuôi" thì cơ sở bằng chứng yếu hơn mô tả trong code và trong A16:

- Bằng chứng "đặt được" (14:32, 3/3) chỉ phủ trường hợp ticket-info gửi **sau khi** 2 lệnh xem đã về (gọi là **R2**).
  Phát đầu tiên của lần bắn thật lại chạy trường hợp **R1**: ticket-info đón đầu gửi ở T+0,2s khi 2 lệnh xem còn
  đang bay. Ở R1, lần thử duy nhất có kết quả phân biệt được (14:45) cho **1321**.
- Có một mô hình đơn giản khớp mọi quan sát lúc vắng. Đem số liệu cao điểm 29–31/10 vào mô hình này thì nó dự đoán
  book nối đuôi bị 1321 ở **7/8** cặp ticket-info→book. Kết luận: lúc 08:30, khả năng đòn bẩy này giúp được là thấp.
- Code đã có đường lùi khi gặp 1321, và đường lùi chạy đúng (14:45 đặt lại được ở T+1155ms). Với cấu hình mục tiêu
  hiện tại (MIK + Tonkin, mỗi khu 1 sân, `book_budget` 3) thì cái giá gần như bằng 0. Vì vậy đây **không** phải lý do
  để đổi hướng. Tuy vậy vẫn còn lỗi cài đặt, tài liệu nói quá, và một quyết định chưa được ghi lại. Các mục này cần
  sửa trước lần bắn 08:30 kế tiếp.

## Lý do (bằng chứng)

### 1. 14:45 bác bỏ A16 ở đúng trường hợp phát bắn thật dùng (R1)

Dựng lại thời điểm gửi/nhận từ `.analysis/probe-pipeline-2026-12-02.log` (gửi = mốc về − thời lượng in trong log):

| Lần | Trường hợp | ticket-info gửi → về | book gửi → về | Book về sau ticket-info? | Kết quả book |
|---|---|---|---|---|---|
| 14:32 δ=0 CL10 | R2 | 0 → 359 | 1 → 716 | có | ĐẶT ĐƯỢC |
| 14:32 δ=100 CL09 | R2 | 0 → 410 | 100 → 575 | có | ĐẶT ĐƯỢC |
| 14:32 δ=250 CL08 | R2 | 0 → 382 | 251 → 787 | có | ĐẶT ĐƯỢC |
| 14:44 CL10 | R1 (lệnh xem về T+903) | 202 → 704 | 303 → 905 | có | 930 (places: S1 kín) |
| 14:44 CL09 | R2 | 905 → 1219 | 1005 → 1489 | có | 930 |
| 14:44 CL08 | R2 | 1489 → 1796 | 1591 → 1974 | có | 930 |
| **14:45 CL08** | **R1 (lệnh xem về T+493)** | **201 → 729** | **301 → 539** | **không** | **1321** |

- Mô hình "book qua được gate ⇔ phản hồi book về sau phản hồi ticket-info" khớp cả 7 dòng. 4 dòng phân biệt được
  (3 lần đặt được, 1 lần 1321). 3 dòng còn lại trả 930 nên chỉ "không mâu thuẫn" (xem mục 4, thứ tự xét 930/1321).
- Ở 14:45, ticket-info gửi lúc 2 lệnh xem còn bay mất 528ms, còn lệnh book bị từ chối về chỉ sau 238ms. Lúc vắng,
  phản hồi 1321 nhanh hơn hẳn 930 hay đặt được (383–787ms). Điều này hợp với giả thuyết gate được xét sớm khi xử lý
  book. Nếu đúng vậy, book gửi sớm δ thì gần như chắc chắn tới gate trước khi ticket-info kịp được ghi nhận.
- Ghi chú trong code (`BOOK_PIPELINE_DELAY`, dòng 40–43) viết "Server xử lý ticket-info trước book". Câu này là khái
  quát hoá từ R2 sang R1, và 14:45 cho thấy nó sai ở R1. Dòng A16 trong decisions.md có ghi "bác bỏ một phần", nhưng
  hằng số và docstring (dòng 191–193) vẫn khẳng định như cũ.

### 2. Số liệu cao điểm dự đoán book nối đuôi đa số bị 1321

Lúc 08:30, ticket-info luôn chậm hơn book đi sau nó (log VPS). Áp mô hình ở mục 1 với δ=0,1s: dự đoán 1321 khi
`0,1 + RTT_book < RTT_ticket`.

| Ngày | RTT ticket-info | RTT book (cùng phiên) | 0,1 + book < ticket? |
|---|---|---|---|
| 29/10 | 3826 | 431 | có → 1321 |
| 29/10 | 1162 | 1131 | không (lệch 69ms, coi như hoà) |
| 30/10 (đón đầu) | 1289 | 623 | có → 1321 |
| 30/10 | 3594 | 623 | có → 1321 |
| 30/10 | 4083 | 1691 | có → 1321 |
| 31/10 (đón đầu) | 1029 | 722 | có → 1321 |
| 31/10 | 2161 | 722 | có → 1321 |
| 31/10 | 2865 | 1259 | có → 1321 |

Có 3 lý do mô hình có thể sai. (a) RTT book lúc cao điểm đo trên phản hồi 930; phản hồi 1321 còn nhanh hơn, nên sai số
này nghiêng về phía **nhiều** 1321 hơn. (b) Gửi chồng 2 lệnh thì hàng chờ có thể khác lúc gửi tuần tự. (c) Thời điểm
phản hồi về chỉ là ước lượng cho thứ tự server xử lý. Trạng thái: **mô hình, chưa kiểm ở cao điểm**. Dù vậy, chưa có
bằng chứng nào cho thấy đòn bẩy này qua được gate lúc 08:30. Ghi chú trong code nói "lúc nghẽn book mất ~0,6–0,7s →
chồng lên lúc chờ ticket-info". Nhưng chính việc book nhanh hơn ticket-info mới làm book tới server trước.

### 3. Cái giá của đường lùi khi gặp 1321 (Compensation)

Đường lùi trong `_pipelined` đúng về logic: gặp 1321 thì tắt nối đuôi cả phiên, chờ ticket-info rồi book lại. Đã thấy
nó chạy thật ở 14:45. Chi phí của nó:

- **1 lượt book.** Với MIK + Tonkin (2 sân, ngân sách 3) thì lượt này vốn để thừa: 1321 → book lại MIK → Tonkin.
  Nếu mở rộng sang S1/S2/Masteri (review sáng nay, điểm 6) thì mất đúng một sân được thử.
- **Không chậm hơn** khi mô hình đúng: 1321 về trước ticket-info nên lệnh book lại đi ngay khi ticket-info 200 về.
  Chỉ chậm hơn khi phản hồi 1321 về **sau** ticket-info 200: `_pipelined` chờ book xong mới xét (dòng 367). Câu
  "không chậm hơn cách cũ" trong docstring chỉ đúng trong điều kiện này.
- **Đường 1059 (bắn sớm) chậm hơn.** Implementation bug nhỏ, xem 5b.
- **Thêm 1 lần 1321 đúng lúc 08:30.** Lúc vắng, 1321 không làm hỏng phiên (§4k, 14:45). Ở cao điểm, chưa ai biết hệ
  thống chống lạm dụng có đếm các lần 1321 hay không (§4e). Rủi ro thấp nhưng nếu xảy ra thì hậu quả lệch hẳn về một
  phía: bị khoá tài khoản.

### 4. Chưa biết server xét 930 hay 1321 trước

14:44 (CL10, R1, sân đã kín) trả 930. 14:45 (CL08, R1, sân trống) trả 1321. Cả hai thứ tự "gate trước rồi tới chỗ
trống" và "chỗ trống trước rồi tới gate" đều giải thích được hai kết quả này. Câu hỏi này quyết định cách đọc mọi
lần 930 lúc 08:30. (a) Một book nối đuôi trả 930 ở cao điểm có chứng minh A16 qua được không. (b) A7 (nhảy mù qua
được phễu): 930 ngày 30–31/10 có chứng minh không. (c) Vụ 930 ngày 11/07 (A12). Lần đối chứng 14:33 book trên sân
**trống**, nên không phân biệt được hai thứ tự. Probe P-order bên dưới tách được với chi phí gần bằng 0.

### 5. Implementation bugs

**5a. Sau 930 ở đường đón đầu, danh sách nhảy mù bỏ qua kết quả places đã có** (`_early_book`, dòng 458–469). Lỗi này
không do nối đuôi gây ra, nhưng log 14:44 vừa làm lộ ra. Lúc T+903, places S1 trả "0 sân trống thật". 2ms sau, CL10
trả 930, và code dựng danh sách nhảy mù cho **mọi** khu: CL09 (S1, places vừa báo kín), CL08, CL07, CL04, CL03. Kết
quả của task `views` (S2: CL08, CL07) không được đọc vì `state["options"]` đã có giá trị. Book [2/3] bị đốt vào CL09
(biết trước là kín), book [3/3] vào CL08. CL07, sân trống lúc 14:33, không tới lượt. Tái hiện bằng mock (độ trễ như
14:44, S1 kín, chỉ CL07 trống): `book CL10 → book CL09 → book CL08 → hết ngân sách`, CL07 không được thử. Với MIK +
Tonkin thì lỗi chưa gây hại (mỗi khu 1 sân). Mở rộng khu thì có hại. Cách sửa: nếu `views` đã xong thì lấy kết quả
places của khu đầu thay cho danh sách dựng từ ID cố định, chỉ nhảy mù các khu chưa xem.

**5b. Đường 1059 + nối đuôi chờ ticket-info dù 2 lệnh xem đã lỗi.** booking-time trả 1059 sau mốc 0,2s thì ticket-info
đón đầu và book nối đuôi đã đi. Book bị 1321 → `_pipelined` `await ticket` (dòng 375), tức phải chờ ticket-info về
(cũng 1321) rồi mới tới đường xử lý 1059. Nhánh không nối đuôi thì chờ `{ticket, views}` theo FIRST_COMPLETED.
Tái hiện bằng mock (lệnh xem 0,5s, ticket-info 0,5s): phát lại bắt đầu ở 0,70s thay vì 0,50s và tốn thêm 1 lượt book.
Lúc cao điểm, ticket-info đón đầu mất 1,0–1,3s, nên phần chậm thêm khoảng 0,5–0,8s. Nếu book nhận **1059** thay vì 1321
thì `attempt` trả kết quả với `retry_after=None` → sniper chờ `burst_interval` 0,85s thay vì 0,3s. Cách sửa: sau 1321
trong `_pipelined`, chờ ticket-info theo kiểu FIRST_COMPLETED với `views`, nếu `views` lỗi thì trả None ngay. Book
nối đuôi trả 1059 thì đặt `retry_after` giống đường 1059.

**5c. Prewarm còn tính 3 kết nối.** `main.py` dòng 670–676 hâm nóng 3 kết nối HTTP/1.1 cho "3 lệnh chạy chồng". Ở R1
nay có 4 lệnh: booking-time, places, ticket-info, book. Lệnh book nối đuôi phải bắt tay TLS mới đúng lúc bắn. Tác động
nhỏ (book đi trễ thì lại dễ qua gate hơn), nhưng ghi chú đã sai. Nếu giữ nối đuôi thì hâm nóng 4 kết nối.

**5d. Test mặc định mô phỏng theo kiểu đã bị bác bỏ.** `PeakCatalog(ticket_server_delay=0.0)` ghi nhận ticket-info
ngay lúc gửi, nên `test_pipelined_book_leaves_right_after_early_ticket` chạy "đường đẹp" mà 14:45 vừa bác bỏ. Test
không sai về hành vi code. Nhưng giá trị mặc định của mô hình server nên theo quan sát thật (ghi nhận ≈ lúc phản hồi
về), và kiểu lạc quan nên được đặt tên rõ là giả định.

**5e. Tài liệu và quyết định mâu thuẫn với code.**
- #003 (status active) ghi "**Không bao giờ book khi ticket-info chưa 200**". Code nối đuôi làm đúng điều ngược lại.
  Chưa có mục quyết định nào cho nối đuôi, chưa có kill criteria.
- Pivot memo sáng nay ghi "Hoãn đòn bẩy 4, 5, 6 tới khi có A12". Đòn bẩy 5 chính là nối đuôi, và A12 vẫn unverified.
  Nếu owner đã chỉ thị thì chỉ thị đó thay memo, nhưng phải được ghi lại.

### 6. Lựa chọn `[agent]` / chỉ thị chưa ghi lại

- Brief nói "owner đã yêu cầu áp dụng book nối đuôi vào code bắn thật". `docs/decisions.md` **không có dòng `[owner]`
  nào** về việc này. Chỉ có docstring của `probe_book_pipeline.py` ghi "owner yêu cầu **thử**". A16 đang mang nhãn
  `[agent]`. Theo quy ước của file, khi chưa ghi thì đây là lựa chọn của agent. Nếu owner thật sự chỉ thị đưa vào lần
  bắn thật, cần ghi nguyên văn vào Owner brief, vì từ đó mọi việc tắt hay thu hẹp nối đuôi đều phải hỏi owner.
- Ghi đúng signal: chưa có kill criteria nào cho nối đuôi, nên đây không phải signal 5 theo nghĩa đen. Đây là trường
  hợp một giả định `[agent]` mà code đã chạy dựa vào bị probe thật bác bỏ. Memo nên ghi đúng như vậy.
- Không phải constraint giả: phễu bắt buộc (A2, đối chứng 14:33 cho thêm 1 lần 1321) và ngân sách 3 lệnh/60s.

## Giả định rủi ro

| # | Giả định | Trạng thái | Ghi chú |
|---|---|---|---|
| A16-R2 | Ticket-info gửi khi 2 lệnh xem đã xong, book δ=0–250ms sau đó qua gate | real-probe* (vắng, 3/3 + 2 không mâu thuẫn) | Ở cao điểm, mô hình dự đoán không (7/8) |
| A16-R1 | Book nối đuôi lệnh đón đầu (2 lệnh xem còn bay) qua gate | **bị bác bỏ lúc vắng (1/1)**; cao điểm: mô hình dự đoán không | Đây là phát đầu tiên của lần bắn thật |
| M1 (mới) | "Book qua gate ⇔ phản hồi book về sau ticket-info" | mô hình, khớp 7/7 lúc vắng, **chưa kiểm ở cao điểm** | Căn cứ cho dự đoán ở mục 2 |
| A17 (mới) | Server xét 930 trước hay sau gate | **unverified** | Quyết định cách đọc 930 (A7, A12, A16). Probe P-order |
| — | 1321 ở 08:30 không gây hậu quả cho tài khoản | unverified (lúc vắng: không hỏng phiên) | Nếu xảy ra thì hậu quả lệch về một phía, nên ghi lại |
| — | Code trên VPS giống working tree, cấu hình đang là MIK + Tonkin | chưa kiểm | Thay đổi chưa commit, đang ở branch `redesign-booking-ui`, không có branch `spike/` |

## Options

**A. Giữ nối đuôi cho cả R1 và R2, sửa 5a–5e, đặt kill criteria.** (khuyến nghị nếu owner muốn giữ)
- Đáp ứng goal: nếu mô hình sai và server ghi nhận ticket-info sớm, book đi sớm hơn ~0,4–1,7s. Lần bắn kế tiếp là
  probe A16 ở cao điểm, và với 2 sân thì gần như không tốn gì.
- Chi phí chuyển: nhỏ, gói trong `booking.py`, `main.py` (prewarm) và test.
- Rủi ro: mất 1 lượt book mỗi lần bắn (thừa ở cấu hình 2 sân), thêm 1 lần 1321 lúc 08:30.
- Đảo ngược được: có (`pipeline=False`).
- Kill criteria đề xuất: lần bắn 08:30 đầu tiên mà book nối đuôi bị 1321 → mặc định `pipeline=False`, ghi A16 =
  bác bỏ ở cao điểm. Mở rộng mục tiêu quá 2 sân → mặc định `pipeline=False`.

**B. Chỉ nối đuôi ở R2 (sau khi 2 lệnh xem đã về), tắt ở R1 (lệnh đón đầu).**
- Đáp ứng goal: dùng nối đuôi đúng chỗ có bằng chứng lúc vắng (3/3). Bỏ chỗ đã bị bác bỏ (1/1). Phát đầu giữ đường đã
  kiểm (book ngay khi ticket-info đón đầu 200, probe 14:20). Lợi ích nhỏ hơn vì chỉ còn tác dụng cho sân thứ 2, và ở
  cao điểm mô hình vẫn dự đoán R2 bị 1321.
- Chi phí: nhỏ (một điều kiện trong `_early_book`). Đường 1059 trong 5b tự hết vì không còn nối đuôi ở R1.
- Rủi ro: vẫn có thể mất 1 lượt book ở sân thứ 2.
- Đảo ngược được: có.

**C. Tắt nối đuôi mặc định (`pipeline=False`), giữ code để bật lại khi có bằng chứng cao điểm.**
- Đáp ứng goal: quay về bất biến #003, tức đường đã kiểm lúc vắng và đã sửa theo review sáng nay. Lần bắn kế tiếp đo
  sạch bản sửa trước (memo "Outcome"). Không mất lượt book, không có 1321 lúc 08:30.
- Chi phí: một dòng. Rủi ro: bỏ lỡ khoản lợi nhỏ, khả năng có thấp, nếu mô hình sai.
- Đảo ngược được: có.

Không còn phương án δ cố định nào khác đáng thử. Theo mô hình, δ chỉ dời book đi muộn hơn, mà lúc 08:30 thì δ phải
khoảng 1–4s mới qua gate. Như vậy là chậm hơn cách cũ (book ngay khi ticket-info 200 về).

## Khuyến nghị

- **Agent chính tự làm ngay** (gọn trong module, đảo ngược được): 5a (dùng kết quả places đã có sau 930 đón đầu),
  5b (đường 1059 với nối đuôi), 5c (prewarm 4 kết nối nếu giữ nối đuôi), 5d (mô hình mặc định của test), sửa
  hằng số/docstring về A16, tách A16 thành R1/R2 trong bảng Assumptions, thêm M1 và A17.
- **Ghi quyết định:** thêm mục quyết định cho nối đuôi (hoặc sửa #003). Ghi nguyên văn chỉ thị của owner vào Owner
  brief nếu có. Ghi kill criteria ở Option A.
- **Giữ hay tắt nối đuôi cho lần bắn thật → báo owner và để owner chọn A/B/C**, vì đây là chỉ thị của owner (theo
  brief) và ảnh hưởng hành vi tài khoản thật lúc 08:30. Phải nêu rõ: bằng chứng owner dựa vào (14:32) chỉ phủ R2.
  14:45 bác bỏ R1, và số liệu cao điểm dự đoán đa số bị 1321. Tôi nghiêng về **A** với cấu hình 2 sân (gần như miễn
  phí, lại đo được A16 ở cao điểm). Nếu owner mở rộng khu thì nghiêng về **C**. Nếu owner không trả lời trước lần bắn
  kế tiếp thì giữ nguyên chỉ thị cuối của owner (A), với điều kiện 5b đã sửa.
- Không đầu tư thêm vào nối đuôi (dò δ, nối đuôi nhiều tầng) cho tới khi có kết quả cao điểm. Thứ tự ưu tiên ở review
  sáng nay vẫn giữ: A12 (P0) rồi A13 (P1/P2).

### Probe đề xuất (không chạy trong review)

- **P-order (lúc vắng, rẻ nhất, giá trị cao):** chọn một sân mà `places` báo `isFull`. Book sân đó **không** gọi
  ticket-info. 1321 nghĩa là gate được xét trước: 930 lúc 08:30 chứng minh đã qua phễu (đẩy A7 lên real-probe cao điểm),
  và book nối đuôi trả 930 ở cao điểm nghĩa là A16 qua được. 930 nghĩa là chỗ trống được xét trước: 930 không chứng minh
  gì về phễu. Tốn 1 lượt book, không tạo booking nào (sân đã kín, và thiếu ticket-info thì cũng không đặt được).
- **P-R1 (lúc vắng):** lặp lại kịch bản 14:45 3–5 lần (booking-time ∥ places ở t0, ticket-info t0+0,2, book t0+0,3),
  log thời điểm gửi/nhận cả 4 lệnh. Mục đích: ước lượng tỉ lệ 1321 ở R1 và kiểm M1. Mỗi lần cách nhau ≥60s (ngân sách
  book). Đặt được thì hủy ngay.
- **P-peak (thụ động, nếu chọn A):** lần bắn 08:30 kế tiếp ghi lại dòng `book nối đuôi … (code=1321)` hoặc không, kèm
  T+ms của ticket-info. Không tốn thêm gì.
- Mọi probe: tránh 08:25–08:35. Mỗi lần đăng nhập để probe sẽ đá phiên trên VPS và trên điện thoại (A5).

## Điểm phải trả lời

1. Phát đầu của lần bắn thật chạy R1, đúng trường hợp 14:45 vừa bác bỏ. Giữ, thu hẹp (B) hay tắt (C) nối đuôi cho lần
   bắn 08:30 kế tiếp? Owner phải được báo kèm bằng chứng ở mục 1–2 trước lần bắn đó.
2. Chỉ thị "áp dụng nối đuôi vào code bắn thật" chưa có dòng `[owner]` trong decisions.md. Ghi nguyên văn vào Owner
   brief, hoặc nói rõ đây là lựa chọn của agent.
3. #003 vẫn ghi "không bao giờ book khi ticket-info chưa 200", và memo sáng nay hoãn đòn bẩy 5. Phải thêm mục quyết định
   mới (hoặc sửa #003) có kill criteria cho nối đuôi.
4. Sửa 5a: sau 930 ở đường đón đầu, đừng nhảy mù vào sân cùng khu mà places đã báo kín (14:44 mất CL07 vì lỗi này).
   Nếu không sửa, giải thích vì sao chấp nhận, và ghi rằng lỗi sẽ gây hại khi mở rộng khu.
5. Sửa 5b: đường 1059 + nối đuôi không được chờ ticket-info khi 2 lệnh xem đã lỗi. Book nối đuôi trả 1059 phải có
   `retry_after` ngắn.
6. Sửa ghi chú `BOOK_PIPELINE_DELAY`/docstring ("server xử lý ticket-info trước book", "không chậm hơn cách cũ"). Tách
   A16 thành R1/R2, thêm M1 và A17 với trạng thái đúng.
7. Mô hình test mặc định (`ticket_server_delay=0`) không được tiếp tục là "đường đẹp" ngầm định. Đổi mặc định hoặc ghi
   rõ đó là giả định lạc quan.
8. Prewarm 3 kết nối nhưng R1 có 4 lệnh chạy chồng (5c). Hâm nóng thêm 1 kết nối, hoặc giải thích vì sao bỏ qua.
9. Có chạy P-order trước lần bắn kế tiếp không? Không có nó thì không đọc được một lần 930 lúc 08:30 (A7, A12, A16).
10. Xác nhận code và cấu hình trên VPS (khu mục tiêu, `pipeline`) trước lần bắn kế tiếp. Thay đổi đang chưa commit, ở
    branch không phải `spike/`.
