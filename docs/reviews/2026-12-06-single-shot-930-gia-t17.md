# Review 2026-12-06 — Phát một lệnh nhận 930 ở T+17 khi sân còn trống (#012 / #013 / #014)

**Signal:** 5 — probe thật 5/12 bác A12 và chạm kill criteria của #012 ("930 và lần xem sau đó cho thấy sân vẫn trống").

**Đã tự kiểm (không gọi API Vinhomes, không ssh, không sửa code):**
- Đọc `docs/decisions.md` (Owner brief, bảng Assumptions, #010–#014, các memo).
- Đọc log `.analysis/vps-sniper_runs-2026-12-05.log`, `…-2026-12-04.log`, `.analysis/peak-experiment-2026-12-03.log`, `.analysis/vps-peak-runs-2026-10-29_31.log`, phần cuối `.analysis/probes-2026-12-03.log`.
- Tính lại giờ tạo vé từ `.analysis/history-2026-12-03.json` (50 vé khác nhau).
- Đọc `app/booking.py::make_single_shot_attempt`, `app/config.py`, `tests/test_single_shot.py`.
- Chạy `.venv/bin/python -m unittest discover -s tests -t .` → 122 test, OK.

Brief của agent chính chỉ nêu signal và nơi có bằng chứng, không mâu thuẫn với dòng `[owner]` nào.

## Verdict: **pivot**

Phạm vi pivot là **luật chọn mốc bắn** (lựa chọn `[agent]`): mốc đồng hồ cố định của #012 và luật "mỗi ngày dời 2s" ở bước 4 của #014. Phần "đúng một lệnh book" là dòng `[owner]`, giữ nguyên cho tới khi owner trả lời; nhưng bằng chứng 5/12 cho thấy nó đang xung đột với goal, nên phải đưa lại cho owner kèm số liệu.

Tóm tắt lý do:
- Tiền đề của #012 ("cửa sổ 930 giả kết thúc ~T+13") đã bị đo trực tiếp bác bỏ.
- Dữ liệu cho thấy tool đang bắn **quá sớm**, không phải quá muộn. Kế hoạch #014 ("tìm mốc sớm nhất") và kill criteria của nó chỉ phòng trường hợp quá muộn.
- Mốc "server bắt đầu nhận" không phải hằng số giữa các ngày. Dò nó bằng một mẫu/ngày, bước 2s, là không hội tụ; mỗi bước hỏng mất một buổi chơi của owner.

## Lý do (bằng chứng)

### 1. Số liệu trong decisions.md khớp log, trừ một chỗ nhỏ

Phát 5/12 (log dòng 26–87):
- places Tonkin T+0,21→0,96 trống; ticket-info đón đầu T+1,37→5,28 (3,9s); xem lại T+9,50→11,27; ticket-info T+11,27→16,95 (5,7s).
- Book CL06 gửi T+16,95, về T+17,31: **930**.
- Sau đó 42 lệnh xem tới T+60, đều 200, không lệnh nào 1321.
- CL06 trống ở mọi lần xem tới T+57,6. MIK CL05 trống T+34,6 → kín T+37,6. S1 CL09 trống T+47,6 → kín T+56,6. Sáu sân còn lại trống tới lần xem cuối (T+53,6–59,6).

Chỗ lệch: decisions ghi "16 lần xem từ T+17,3 tới T+57,6". Đúng ra là **14 lần xem sau lệnh book**; 16 là tính cả hai lần xem trước book (T+0,21 và T+9,50). Không đổi kết luận.

Phát 4/12 khớp: book CL05 T+13,00→13,30, 930; không có lần xem sau book.

### 2. A12 nay là bị bác bỏ, không còn là "unverified"

Số ngày có 930 trên sân sau đó chứng minh được là chưa mất:

| Ngày | 930 ở | Bằng chứng sân chưa mất | Mức mạnh |
|---|---|---|---|
| 11/07 | T+0,7…5 (5 lệnh) | owner đặt tay được cùng sân cùng buổi sáng | vừa |
| 31/10 | ~T+6 (CL06) | cùng tài khoản tạo vé CL06 lúc T+53,5 | mạnh |
| 3/12 | T+9,6 và T+12,1 (10:00 CL06) | 10:19 vẫn trống, đặt được rồi hủy | mạnh |
| 5/12 | T+17,0 (CL06) | 14 lần xem sau đó tới T+57,6 đều trống | mạnh, với điều kiện ở mục 4 |

Trạng thái đúng của A12: **bác bỏ bằng real-probe trên ≥3 ngày**. Bảng Assumptions vẫn ghi "unverified".

### 3. Tool chưa từng gửi lệnh book nào trong khoảng T+17…T+75

Gộp mọi lệnh book lúc 08:30 của tool:
- 15 lệnh trong T+0,7…T+17,0 (11/07, 29–31/10, 3/12, 4/12, 5/12): **15/15 là 930**.
- 1 lệnh ở T+75,1 (3/12, đợt muộn): **đặt được**.
- Không có lệnh nào ở giữa.

Cùng tài khoản, owner bấm tay (tính lại từ history, 15 vé 18:00 tạo lúc 08:30):
- Giờ tạo T+11,7…T+53,5. 10/15 vé nằm trong T+11,7…T+17,8. 11 vé Tonkin, 4 vé MIK.
- Owner xác nhận: "Bấm tay, có lần bấm lại được" — tức cách thắng của owner có bao gồm bấm lại sau khi app báo hết chỗ.

Hai điều rút ra:
- Server **có** nhận book ở T+12…T+18 vào một số ngày (10 vé của owner). Nhưng ở 3 ngày tool bắn trong T+13…T+17 (29/10, 4/12, 5/12) thì đều 930. Mốc "bắt đầu nhận" vì vậy không cố định giữa các ngày, hoặc việc được nhận là ngẫu nhiên theo từng lệnh, hoặc lệnh của tool bị đối xử khác lệnh của app. Dữ liệu hiện có không tách được ba khả năng này.
- Mốc duy nhất tool từng thắng lúc cao điểm là ~T+75, và toàn bộ khoảng T+17…T+75 chưa có mẫu nào.

### 4. Hai chỗ A25 đang bị đọc quá tay

- **"Không sân nào kín trước T+34,6" không chứng minh "server chưa nhận ai trước T+34,6".** Sân chuyển kín cần hai điều kiện: server nhận, và có người gửi lệnh. Sáng 5/12 server nghẽn (ticket-info 3,9s và 5,7s, places 1,8–2,3s tới ~T+19); người bấm app cũng bị chậm theo. Nên "không ai kín trước T+35" có thể chỉ là người chậm.
- **Độ trễ của `isFull` lúc đông chưa đo** (decisions có ghi). Nếu places lúc đông trả trạng thái cũ thì "CL06 trống tới T+57,6" yếu đi. Hiện chỉ có một điểm tựa gián tiếp: 3/12 places báo trống ở T+74,7 rồi book được ở T+75,6.

Hệ quả: nhánh 1 của luật dời mốc ("có sân chuyển kín trước mốc book → dời sớm hơn") và mọi thiết kế "bắn khi thấy sân khác chuyển kín" đều dựa trên một suy diễn chéo giữa các sân chưa kiểm.

### 5. Luật dời mốc của #014 (bước 4) không dùng được như đang viết

**Implementation bug — mốc danh nghĩa khác mốc thực:**
- Luật ghi "930 giả → lùi 2s", tức `single_book_at_s` 13 → 15.
- Lệnh book 5/12 thực gửi ở **T+16,95**, vì ticket-info sau xem lại mất 5,7s. Mốc 15 sớm hơn mốc đã thất bại.
- Giữ `single_refresh_at_s=9,5` thì lệnh book vẫn bị ticket-info kéo tới ~T+17. Phát kế sẽ lặp lại đúng thí nghiệm 5/12.
- Trong khoảng nghẽn, mốc thực lệch ±4s, lớn hơn bước dò 2s.

**Approach mismatch — một mẫu/ngày không dò được mốc thay đổi theo ngày:**
- Cận dưới đo được của "cửa sổ giả" ngày 5/12 là >T+17. Bằng chứng sớm nhất có người được nhận hôm đó là T+34,6–37,6. Vé của owner trải từ 11,7 tới 53,5.
- Khoảng chưa biết rộng ~40s, bước 2s/ngày. Kể cả khi mốc cố định cũng cần ~9 buổi; mà mốc không cố định (mục 3).
- Mỗi bước hỏng là một buổi không có sân. Từ #012 đã mất 2/2 buổi (5/12 và 6/12; history lấy tối 6/12: từ 4/12 tới nay chỉ có hai vé probe đã hủy).

**Thiếu kill criteria cho đúng kiểu thất bại đang xảy ra:**
- #014 chỉ có "sau 5 phát mà sân bị lấy sớm hơn sàn phễu ~T+3". Đó là trường hợp quá muộn.
- Trường hợp quá sớm (930 giả lặp lại) thì luật cứ lùi 2s vô hạn, không có điểm dừng.

### 6. Suýt không bắn được lệnh nào ngày 5/12

- Lệnh xem lại ở T+9,5 xoá gate (A23). Ticket-info gửi lại ở T+11,27 phải về trước `book_at_s + 5s` = T+18.
- Nó về ở T+16,95. Chậm thêm 1,05s nữa thì `_choice()` trả None và phát đó kết thúc bằng "không book: không sân nào qua được ticket-info".
- Nguyên nhân là bước xem lại nằm trong khoảng nghẽn (T+9,5–17). Từ T+19 mỗi lệnh xem chỉ ~0,35s.
- Kill criteria #013 ghi "ticket-info chưa về tới T+13+5 → dời xem lại **sớm hơn**". Dời sớm hơn là đưa nó vào sâu khoảng nghẽn hơn và làm kết quả xem lại cũ hơn. Hướng hợp dữ liệu là đưa cả cụm xem lại → ticket-info → book ra sau khoảng nghẽn.

### 7. Test không chạm tới giả định đang hỏng

- 122/122 pass (tự chạy lại).
- Server giả nhận `book_code` làm tham số cố định. Test chứng minh: đúng 1 lệnh book, thứ tự phễu theo A23, theo dõi không thêm lệnh book.
- Không test nào mô phỏng "server nhận book từ lúc nào". Mọi giả định về mốc đều chỉ có dữ liệu từ 2 phát thật.

### 8. Lựa chọn `[agent]` đang bị đối xử như constraint

1. **"Nhanh nhất có thể" được dịch thành "tìm mốc sớm nhất, dò 2s/ngày".** Dòng owner 4/12 là "tôi vẫn chỉ muốn đặt 1 lần, nhanh nhất có thể thôi". Mốc T+13, bước 2s và hướng dò đều là của agent. Với một lệnh duy nhất, "sớm nhất" và "trúng" đang kéo ngược nhau; goal của owner là đặt được sân.
2. **"Mỗi ngày chỉ có một lệnh book nên phải đo bằng thứ khác"** (#014, mục Vì sao). Dòng owner "Chỉ một phát duy nhất" là câu trả lời cho câu hỏi "tool tự thử lại trong 2–3 phút đầu". Dòng owner 3/12 trao "toàn quyền để kiểm thử mọi khả năng, giả thuyết", và owner tự đề ra cách thử H2 là "đặt bất kì sân nào khác không hot". Việc áp "một lệnh" lên cả phép đo là diễn giải của agent, chưa hỏi owner.
3. **"Phép kiểm dứt điểm cần một ngày owner không chơi"** (#014 bước 5). Sáng nào không có phát hẹn thì đã là ngày như vậy. A8 (real-probe): hủy thì hạn mức hoàn ngay. Phép kiểm đã lên kế hoạch từ 4/12 mà chưa hẹn; theo decisions, sau 5/12 chưa có phát nào được hẹn, tức các sáng trống đang bị bỏ.
4. **Bước xem lại ở T+9,5** là mốc `[agent]`. Owner chọn (b) "xem lại sân ưu tiên ở khoảng T+10s" trong ngữ cảnh mốc book T+13. Đổi mốc book thì mốc xem lại đi theo, không phải constraint riêng.

## Giả định rủi ro

| # | Giả định | Trạng thái | Ghi chú |
|---|---|---|---|
| A12 | 930 lúc 08:30 = sân đã mất | **bác bỏ (real-probe, ≥3 ngày)** | Cần sửa trạng thái trong bảng |
| #012 | Cửa sổ 930 giả kết thúc ~T+12–13 | **bác bỏ (real-probe 5/12)** | 930 giả ở T+17 |
| #014 b4 | Có một mốc "server bắt đầu nhận" đủ ổn định để dò 2s/ngày | unverified, **có bằng chứng ngược** | Owner được nhận ở T+11,7…17,8 trong 10 ngày; tool 930 ở T+13…17 trong 3 ngày |
| mới | 930 giả phụ thuộc thời điểm, không phụ thuộc request của tool | unverified, **rủi ro cao** | Tool 0/15 trong T+0,7…17; chưa từng thử T+17…75. Khác biệt đã biết với app: bỏ `classifies`, bỏ `total-point`, nhịp giữa các bước, đường mạng (VPS qua colo HAM/FRA). Một lệnh/ngày không tách được |
| mới | Sau ~T+60 không còn 930 giả | unverified (khớp mọi dữ liệu, n=1 trực tiếp) | Vé muộn nhất của owner T+53,5; tool được ở T+75,6. Chưa có lần nào thử ở T+55–70 |
| A25 | Sân chuyển kín = lúc server nhận book của người khác | real-probe một phần | Xem dày lúc đông không bị chặn (1 ngày, từ T+17). Độ trễ `isFull` lúc đông chưa đo. "Không sân nào kín" không có nghĩa "server chưa nhận" |
| A4 mới | places không bị chặn 3/60s | real-probe lúc đông từ T+17 (1 ngày) | T+0…17 (đúng lúc nghẽn) chưa đo; đường bắn vẫn giữ trần 3 |
| A17 | Gate (1321) xét trước hết chỗ (930) | real-probe lúc vắng, **có điểm ngược lúc 08:30** (11/07) | Chưa đúng lúc đông thì 930 ở phát 5/12 không chứng minh phễu đã qua, và A24 lúc đông vẫn chưa kiểm |
| A21 | Book 930 không tính vào giới hạn, lặp không sinh 1321 | real-probe lúc vắng | Điều kiện của mọi phương án gửi lại lệnh book. 11/07: 5 lệnh/4s đều 930, khớp |
| A23 phạm vi | Lệnh xem khu KHÁC cùng khung có xoá gate của sân đang giữ không | unverified | Code đang coi là có. Quyết định độ trễ từ tín hiệu tới lệnh book nếu bắn theo sự kiện |
| #014 b2 | `single_poll_before` chạy đúng với server thật | **chưa chạy** (chỉ có mock) | Phải giữ TẮT cho tới khi chạy khô thật |

## Options

Chưa có phát nào được hẹn nên không có hạn chốt ép chọn vội.

### B. Cho phép gửi lại lệnh book vào cùng sân khi 930 mà sân còn trống (cần owner)

- **Cách làm:** giữ phễu hiện tại. Sau 930: nếu sân còn trống thì gửi lại lệnh book vào chính sân đó, giãn 2–3s, tới khi được / sân kín / hết hạn (ví dụ T+75) / gặp 1321. Trần số lệnh rõ ràng. Đây là việc owner làm bằng tay ("bấm lại được").
- **Đáp ứng goal:** cao nhất trong các phương án. Ngày 5/12 sân còn trống ≥40s sau lệnh 930. Đồng thời một buổi là biết được mốc được nhận (thay cho cả kế hoạch dò #014) và biết luôn request của tool có bị đối xử khác app không.
- **Chi phí chuyển:** nhỏ–vừa (một vòng lặp trong `make_single_shot_attempt`, test mới; test `test_930_is_final_no_second_book` đổi như một quyết định mới, không phải nới test).
- **Rủi ro:** A21 lúc đông chưa kiểm (lặp có thể sinh 1321, hoặc bị tính vào giới hạn). Chưa có bằng chứng trực tiếp rằng lệnh gửi lại của tool sẽ được nhận. Rủi ro tài khoản: owner đã ghi "chấp nhận mọi rủi ro".
- **Đảo ngược:** có (cờ cấu hình).
- **Vướng:** trái nguyên văn dòng `[owner]` "Chỉ một phát duy nhất". Agent không tự quyết.

### A. Giữ đúng một lệnh book, bắn theo tín hiệu và có hạn chót

- **Cách làm:** đưa cả cụm xem → ticket-info → book ra sau khoảng nghẽn. Theo dõi các sân; bắn khi thấy sân đầu tiên trong khung chuyển kín (dấu hiệu server đang nhận), hoặc khi tới hạn chót (ví dụ T+55–60), tuỳ cái nào tới trước. Ticket-info là lệnh cuối trước book. Biến thể A' = chỉ dùng hạn chót, tức một lệnh ở ~T+60; chỉ cần đổi cấu hình.
- **Đáp ứng goal:** không trái dòng owner nào về số lệnh. 5/12 lẽ ra bắn ở ~T+38–39 (A) hoặc ~T+60 (A'), khi Tonkin còn trống. A' có nhiều dữ liệu đỡ hơn: 3/12 được ở T+75,6; 31/10 và 5/12 Tonkin còn trống tới ≥T+53.
- **Chi phí chuyển:** A' gần như không (đổi `single_book_at_s`, `single_refresh_at_s`). A nhỏ–vừa (code theo dõi đã có, đổi thứ tự; cần chạy khô thật).
- **Rủi ro:** A dựa trên suy diễn chéo giữa các sân (mục 4). A' có nguy cơ sân bị lấy thật trước T+60 (MIK 5/12 mất ở ~T+36; 4/12 không rõ). Vẫn chỉ một mẫu/ngày, nên nếu 930 là ngẫu nhiên theo lệnh hoặc do request của tool thì vẫn thua mà không biết vì sao. A' lệch với "nhanh nhất có thể" và có thể bị owner coi là "check lại sau".
- **Đảo ngược:** có.

### C. Giữ #014 như hiện tại (lùi 2s/ngày)

- **Chi phí:** không.
- **Hạn chế:** mục 5. Phát kế lặp lại thí nghiệm đã hỏng; ước lượng nhiều buổi mất; không có điểm dừng. Không khuyến nghị.

### P. Probe cơ chế lúc 08:30 trên sân không phải mục tiêu (bổ sung cho A hoặc B, không thay thế)

- **Cách làm:** đúng bước 5 của #014, hẹn vào sáng gần nhất không có phát. Trên một khung không ai tranh: book mỗi 2–3s từ ~T+1 tới khi được (trần ~T+70), xem lại sau mỗi 930, được thì hủy ngay. Lặp ở sân/khung khác vào ngày khác để biết mốc là chung hay theo từng sân.
- **Trả lời được:** mốc được nhận có tồn tại không, ổn định không, chung hay riêng từng sân; lệnh của tool có bao giờ được nhận trong 60s đầu không; A21 lúc đông.
- **Chi phí / rủi ro:** một script hẹn giờ kiểu `peak_experiment.py`; đá phiên app của owner lúc T-3 phút; vé đặt được phải hủy (hard constraint, A9 real-probe).
- **Vướng:** nhiều lệnh book trong một buổi. Dòng owner 3/12 cho phép kiểm thử; dòng 4/12 nói "chỉ muốn đặt 1 lần". Hỏi kèm, không tự suy diễn.

## Khuyến nghị

1. **Dừng luật dời 2s/ngày. Không hẹn phát ở mốc T+15.** Đây là lựa chọn `[agent]`, gọn trong một module, đảo ngược được → agent chính tự quyết, ghi memo và báo trong tóm tắt.
2. **Hỏi owner trước khi hẹn phát kế**, vì cả B và P chạm dòng `[owner]`, và A' chạm "nhanh nhất có thể". Đưa đúng số liệu 5/12 (930 ở T+17, sân trống thêm ≥40s; 2 buổi đã mất) và ba lựa chọn B / A / C, kèm câu hỏi về P. Ghi nguyên văn câu trả lời. Khuyến nghị của reviewer: **B**, và chạy **P** vào sáng trống gần nhất.
3. **Nếu owner giữ đúng một lệnh:** chọn A có hạn chót (A' là trường hợp tắt tín hiệu). Agent tự quyết phần thuật toán và mốc. Viết kill criteria cho cả hai chiều, gồm "2 phát 930 mà sân còn trống sau đó → dừng dò, báo owner".
4. **Trong lúc chờ owner, làm phần độc lập:** sửa trạng thái A12 và các ghi chú A25; chạy khô thật bước 2 của #014; probe giờ vắng cho phạm vi A23 (ticket-info sân X → xem khu khác cùng khung → book X); thêm log độ trễ `isFull` sau lần đặt được đầu tiên lúc đông.

## Điểm phải trả lời

1. **Luật dời mốc (#014 bước 4):** bỏ hay giữ. Nếu giữ, giải thích vì sao mốc 15 danh nghĩa không lặp lại thí nghiệm T+17 đã hỏng, và cần bao nhiêu buổi để hội tụ khi mốc được nhận thay đổi theo ngày.
2. **Hỏi owner về gửi lại lệnh book cùng sân (B)** với số liệu 5/12, hoặc ghi lý do không hỏi. Cho tới khi có câu trả lời, giữ đúng một lệnh.
3. **Probe P:** hẹn vào sáng trống gần nhất, hay ghi lý do hoãn. Hỏi owner xem "chỉ đặt 1 lần" có áp cho lệnh thử trên sân không phải mục tiêu không.
4. **Nếu vẫn một lệnh:** mốc hoặc tín hiệu bắn của phát kế là gì, dựa trên dữ liệu nào, và kill criteria cho trường hợp 930 giả lặp lại.
5. **Khả năng lệnh của tool bị đối xử khác app** (0/15 trong T+0,7…17, chưa từng thử T+17…75): kế hoạch nào loại trừ nó, và sau mấy phát thì chuyển sang so request với app (`total-point`, `classifies`, nhịp, đường mạng).
6. **Sửa bảng Assumptions:** A12 → bác bỏ; A25 thêm hai giới hạn ở mục 4; ghi giả định "sau ~T+60 không còn 930 giả" là unverified; sửa "16 lần xem từ T+17,3" thành 14.
7. **Suýt không bắn ngày 5/12 (còn 1,05s):** xử lý thế nào khi ticket-info sau xem lại quá chậm. Kill criteria #013 "dời xem lại sớm hơn" có còn đúng hướng không.
8. **`single_poll_before` và mọi lệnh xem trước book:** giữ TẮT cho tới khi chạy khô thật (bước 2 của #014 chưa làm) và có kết quả probe phạm vi A23.
9. **Báo owner chi phí thật:** 2/2 buổi mất từ #012, và ước lượng số buổi của phương án được chọn.
10. **Tóm tắt cuối feature** phải có mục "Đã dựa vào / phải bù", ghi rõ các giả định chỉ có `mock` hoặc chỉ đo lúc vắng (A17, A21, A24, phạm vi A23).
