# Decisions log

Nhãn nguồn: `[owner]` = yêu cầu của owner, agent không sửa. `[agent]` = lựa chọn của agent, có thể thay.
Status quyết định: active | under review | replaced by #N

## Owner brief
<!-- Chỉ owner sửa. Ghi nguyên văn lời owner. Phần trong ngoặc là ngữ cảnh owner đã xác nhận ngày 2026-12-02. -->
- [owner] Goal: "tôi muốn đặt sân ở khung hot là 18h"
- [owner] Hard constraints:
  - "bỏ secret đi" (repo public: không để mật khẩu/secret trong code, không deploy config.json, .secret.key)
  - "ok thử đi, đặt được thì hủy" (probe thật: đặt được sân thì hủy ngay)
- [owner] Mức tự chủ: production
- [owner] Chế độ chạy: solo
- [owner] 2026-12-02 (sau khi agent đưa ra các hướng: khu khác, giờ khác, đặt tay khi được báo, canh sân nhả, tài khoản người quen): "tôi không chấp nhận tất cả những thứ bạn nói. tôi muốn tool tự đặt được cho khung hot là 18h, mục đích chính chỉ mik + tonkin, các sân khác là optional khi tôi muốn, chỉ cài một lần, tôi không muốn bấm điện thoại vì phải thao tác UI, thường thua, chấp nhận mọi rủi ro"
- [owner] 2026-12-02, cách thử H2 (930 lúc 08:30 là "hết chỗ giả"): "để thử H2, mai cứ đặt bất kì sân nào khác không hot, ít người tranh, vào giờ vắng kiểu 10h sáng là được"
- [owner] 2026-12-14 tối: "nghiên cứu lại từ đầu, còn cách nào mà ta có thể bỏ sót không?"
- [owner] 2026-12-14 tối (đặt bằng lệnh /goal của phiên làm việc): "tôi cần đặt được sân vào giờ cao điểm, muốn đặt sân nào thì phải đặt được sân đó"
- [owner] 2026-12-14 tối (sau khi agent nêu 4 chỗ chưa thử: nhịp bấm còn thưa, máy chạy ở Đức, lệnh đặt cho ngày chưa mở "cần bạn đồng ý", tài khoản phụ cùng căn hộ): "tùy bạn, tôi sẽ dành hết tất cả slot đặt sân tuần này cho bạn để test, cứ đặt rồi hủy tùy thích"

## Assumptions
<!-- Giả định về hệ thống bên ngoài (API Vinhomes). real-probe* = chỉ thử giờ vắng, chưa ở cao điểm 08:30. -->
| # | Giả định | Nguồn | Kiểm chứng | Bằng chứng / ngày |
|---|---|---|---|---|
| A1 | Sân ngày mai mở đúng 08:30; khung thao tác 08:30–17:30, ngoài khung mọi lệnh xem/đặt trả 1059 | [agent] | real-probe | api_notes §5 (2026-07-23), §4k (17:30:49 → 1059, 2026-10-29) |
| A2 | `book` mà phiên chưa qua phễu booking-time + places → ticket-info (+ total-point) thì bị 1321 | [agent] | real-probe | api_notes §4·0, A/B cùng slot (2026-10-27) |
| A3 | booking-time và places gọi song song được; ticket-info chỉ cần server đã xử lý xong 2 lệnh xem (gửi đón đầu sau ~0,2s) | [agent] | real-probe | api_notes §4h, §4i (giờ vắng); **cao điểm**: 08:30 ngày 30/10 và 31/10, ticket-info đón đầu gửi T+0,2s đều 200 (.analysis/vps-peak-runs-2026-10-29_31.log) |
| A4 | Rate limit 3 lệnh/60s cho MỖI endpoint (1059 cũng tính) | [agent] | real-probe | api_notes §4c (2026-07-09); §4i: ticket-info có thể không bị giới hạn | · **4/12 (vắng): places KHÔNG còn bị chặn ở 3/60s** — 09:20: 5 lệnh/26s đều 200; 17:04: 8 lệnh/15s (7 lệnh cùng khu+khung, cách 2s) đều 200 (`.analysis/p_fields.py`). Lúc 08:30 chưa đo; code vẫn giữ trần 3. ticket-info không cho biết còn chỗ (`availableUtilityTicket` = 9999 kể cả sân kín)
| A5 | Mỗi tài khoản chỉ 1 phiên sống; đăng nhập nơi khác làm token cũ 401 | [agent] | real-probe | api_notes §4h (2026-10-29) |
| A6 | Gate của ticket-info nhớ theo tài khoản + khung (ngày + giờ), không theo khu, ít nhất 10 phút — **chỉ kiểm khi xem MỘT khung**, xem 2 khung xem H4 | [agent] | real-probe | api_notes §4k (giờ vắng); **cao điểm**: nhảy mù 30/10 (CL05) và 31/10 (CL06) có ticket-info 200 mà không gọi places cho khu đó |
| A6b | Gate đó còn nhớ qua đêm (~15h) | [agent] | unverified | api_notes §4k — chưa có code nào dựa vào |
| A7 | Lúc 08:30, khung đã "xem" thì sân khu khác cùng khung đi thẳng ticket-info → book không cần places (nhảy mù, quyết định #004) | [agent] | mock | tests/test_booking.py SameFrameJumpTests. Cao điểm 30–31/10: ticket-info 200 rồi book trả 930 (không 1321) — CHƯA chứng minh được vì server có thể xét 930 trước phễu (A12) |
| A8 | Quota 1 sân/ngày/căn hộ (hết → 1102); đặt trước tối đa 1 ngày | [agent] | **sửa bởi real-probe 3/12** | "Ngày" là NGÀY TẠO VÉ, không phải ngày chơi: 3/12 sau khi tạo vé 4/12 lúc 08:31, places/ticket-info cho 3/12, 4/12, 5/12 đều 1102 (vps2 `~/goodminton/.analysis/probes-2026-12-03.log` 09:44–09:47). Giữ 1 vé không chặn vé hôm sau: 20/11 08:30 tạo vé 21/11, 21/11 08:30 tạo vé 22/11 khi vé 21/11 18:00 còn hiệu lực (`.analysis/history-2026-12-03.json`). Vé đã hủy không tính. Hệ quả: đã đặt được trong ngày thì mọi probe hôm đó bị chặn |
| A9 | Hủy sân 0đ không cần OTP | [agent] | real-probe | api_notes §4h–§4k; #2566864 (2026-12-02) |
| A10 | Công thức `cs` khớp app 1.6.0 | [agent] | real-probe | app/checksum.py, STATE.md (khớp byte, 2026-10-26) |
| A10b | `cs` vẫn đúng khi app Vinhomes ra bản mới | [agent] | unverified | — |
| A11 | ID sân cố định (KNOWN_PLACE_UTILITY_IDS) + timeConstraintId/fromTime tự tính khớp server | [agent] | real-probe | api_notes §4h, §4i; cao điểm 30–31/10: booking-time thật trả đúng 591 cho 18:00. Cách giải thích "591 sai" ở §4f đã bị bác bỏ |
| A12 | 930 lúc 08:30 = sân vừa bị người khác đặt (thua tốc độ) | [agent] | **bác bỏ (real-probe 08:30: 31/10, 3/12 khung 10:00, 5/12)** | Mọi đòn bẩy tốc độ dựa vào đây. Bằng chứng ngược: 29/10 phát 2 places báo CL06 trống ở ~T+14s rồi book 930; 11/07 tool 930 nhưng owner đặt tay được. Tool chưa từng đặt được lúc 08:30 | · 3/12: không có book 18:00 sớm; 18:00 Tonkin còn trống ở T+74,7s rồi đặt được (MIK kín). Bằng chứng H2 từ khung 10:00 (places trống T+0,7s, 930 ở T+9,6/12,1s) là YẾU: 1102 không cho xem lại · 3/12 lịch sử vé: 31/10 tool 930 CL06 lúc 08:30:07 (vps2 `sniper_runs.log`) rồi CÙNG tài khoản đặt được Tonkin 18:00 1/11 lúc 08:30:53,5 (Tonkin chỉ 1 sân) · 3/12 10:19 P-10h: sân 10:00 Tonkin 4/12 (bị 930 hai lần ở ~T+10–12 sáng nay) vẫn TRỐNG, đặt được rồi hủy → 930 đó gần như chắc giả. Owner: app từng báo hết chỗ rồi bấm lại vẫn được. → **nghiêng mạnh về sai trong ~12s đầu** · **4/12 (owner hỏi lại): CHƯA đủ để kết luận.** Ủng hộ: 3/12 10:00 Tonkin (khung không ai tranh) 930 ở T+9,6/T+12,1, còn trống lúc 10:19; 31/10 Tonkin 930 ở T+7, owner đặt được cùng sân T+53,5. Chưa loại được: có người giữ chỗ/đặt rồi hủy; lệnh khác cùng tài khoản trong thí nghiệm 3/12 gây nhiễu. Ngược: owner thắng ở T+11,7/12,0/14,8–17,8 → server CÓ nhận book trong 20s đầu; câu "20s đầu trả 930 bất kể" (agent nói trong chat 4/12) là SAI, rút lại. 4/12 930 ở T+13, sân kín lúc xem lại → có thể là thật. Cách kiểm dứt điểm: book vào sân không ai tranh lúc 08:30 ở nhiều mốc, xem lại ngay sau mỗi 930 (cần ngày owner không chơi) · **5/12 08:30 (đo trực tiếp): BÁC BỎ cho lần này** — book Tonkin CL06 ở T+17 nhận 930, cùng sân vẫn trống ≥40s sau đó (14 lần xem tới T+57,6) và không sân nào trong 8 sân 18:00 kín trước T+34,6. 930 lúc đông KHÔNG có nghĩa hết chỗ. Cơ chế (thời điểm server bắt đầu nhận / tranh khoá) chưa biết; 1 ngày
| A13 | Gate của book xét theo khung, không theo sân (ticket-info sân A đủ để book sân B cùng khung) | [agent] | **bác bỏ (real-probe vắng)** | 3/12 10:15: ticket-info CL04 → book CL03 cùng khung = 1321. Gate book theo TỪNG SÂN. Nếu đúng: gửi trước ticket-info cho sân dự phòng. Probe P1/P2 trong docs/reviews/2026-12-02-peak-0830-latency.md |
| A14 | Phần mạng VPS↔server chiếm đáng kể trong RTT ~320ms | [agent] | unverified | Sai số đo giờ ±160ms. Chỉ đáng đo khi A12 đúng (probe P5) |
| A16a | Ticket-info gửi SAU khi 2 lệnh xem đã về, book gửi δ≤250ms sau đó không chờ → book qua gate | [agent] | real-probe (vắng) | 2026-12-02 14:32 (`.analysis/probe_book_pipeline.py`, 3/12 14:00): δ=0 (CL10), 100ms (CL09), 250ms (CL08) đều ĐẶT ĐƯỢC, đã hủy #2567347/#2567349/#2567350. Đối chứng 14:33: book KHÔNG ticket-info (CL07 16:00) → 1321. Log: .analysis/probe-pipeline-2026-12-02.log |
| A16b | Ticket-info đón đầu gửi khi 2 lệnh xem CÒN ĐANG BAY, book nối đuôi → book qua gate | [agent] | **bác bỏ** (1 lần, vắng) | 2026-12-02 14:45, code bắn thật (3/12 14:00 S2): ticket-info T+0,2s, book T+0,3s → book 1321 về T+539ms, ticket-info 200 về T+729ms, book lại ĐẶT ĐƯỢC T+1155ms (txn 5846547, đã hủy #2567367). Đây đúng là kiểu phát đầu lúc 08:30 |
| M1 | Mô hình: book qua gate ⇔ phản hồi book về SAU phản hồi ticket-info (server ghi nhận ticket-info lúc trả lời) | [agent] | unverified (khớp 7/7 lần đo vắng) | docs/reviews/2026-12-02-book-pipeline-a16.md. Áp vào log 29–31/10 (ticket-info 1,0–4,1s, book 0,4–1,7s) → dự đoán 7/8 cặp nối đuôi bị 1321 lúc 08:30. Test `PeakCatalog` mặc định theo M1 | · 3/12: book 10:00 nối đuôi về TRƯỚC ticket-info mà nhận 930 — không đọc được khi A17 chưa biết; KHÔNG coi là bác M1 · 3/12 lúc vắng, sân kín: ticket-info ∥ book (δ=0) → book 1321 (về trước); δ=100ms → 930 (qua gate). Khớp M1 lúc vắng
| A17 | Server xét gate (1321) TRƯỚC khi xét hết chỗ (930) | [agent] | **real-probe lúc vắng** | 3/12 10:11: book sân KÍN không qua phễu = 1321; qua phễu = 930 (4/12) / 1060 (khung trong ngày 3/12). Lúc 08:30 ngày 11/07 book không phễu lại được 930 — chưa giải. Chưa đúng thì một lần 930 lúc 08:30 không chứng minh được phễu đã qua (ảnh hưởng đọc A7, A12, A16). Probe P-order: book 1 sân đã kín, khung chưa từng ticket-info trong ngày, KHÔNG ticket-info → 1321 hay 930 |
| A15 | Sân vừa hủy KHÔNG hiện trống lại ngay trong `places` | [agent] | real-probe | 2026-12-02 14:20: CL06 10:00 (3/12) hủy 14:20:01, tới 14:20:35 vẫn không trống; CL04 hủy 14:20:24, 14:20:35 chưa trống. CL06 hủy lúc 09:27 thì 14:19 đã trống. Độ trễ nhả chưa đo. Liên quan A12 và hướng "canh sân được nhả" |
| H4 | Gate của ticket-info chỉ nhớ khung được xem GẦN NHẤT; xem khung khác thì khung cũ bị đè | [agent] | **real-probe 1/1 (vắng)** | 3/12 10:11: xem 14:00 → xem 16:00 → ticket-info 14:00 = 1321, ticket-info 16:00 = 200 (`.analysis/probes-2026-12-03.log`). 3/12 08:30: places 10:00 (script) về sau places 18:00 → 3 ticket-info 18:00 đều 1321 kể cả sau khi xem xong; ticket-info 10:00 = 200; xem lại 18:00 ở T+74s → 200. Khớp §4k "90s sau, có xem khung khác ở giữa → 1321". Probe P-H4 (reviews/2026-12-03) cần ngày còn hạn mức. Đe doạ target nhiều giờ |
| H5 | Lúc nghẽn ticket-info có thể bị 1321 vài giây dù 2 lệnh xem đã xong (gate không nhất quán giữa các node) | [agent] | unverified | Phương án thay cho H4 cùng dữ liệu 3/12; places 18:00 qua colo HAM, ticket-info qua FRA |
| L1 | Thử muộn ~T+65s (xem lại → ticket-info 200 → book) đặt được 18:00 | [agent] | real-probe cao điểm 1/1 | 3/12: Tonkin CL06 trống ở T+74,7s, đặt được T+75,6s (txn 5849030, GIỮ); MIK CL05 đã kín cùng mốc. Chưa biết tần suất |
| A18 | Lượt xem/ticket-info gửi khi ngày CHƯA mở (hôm trước) vẫn tính cho gate sau khi ngày mở lúc 08:30 | [agent] | unverified | api_notes §4k: ngày chưa mở xem trả 200, ticket-info 200 không cần xem. Thí nghiệm mồi 30/10 chưa từng đọc kết quả. Đúng → 08:30 bỏ được bước xem |
| A19 | 15 vé 18:00 owner bấm tay thắng lúc 08:30 có giờ tạo T+11,7s…T+53,5s (phân bố là tốc độ người bấm, không chứng minh cơ chế); tool chưa từng thắng lúc cao điểm trừ T+75,6s ngày 3/12. Book trong ~10–16s đầu có thể nhận 930 dù sân chưa bị lấy hẳn | [agent] | unverified (cơ chế) | 15 vé thắng 29/08–28/11 (API bỏ qua `page`, 50 vé khác nhau) (`.analysis/history-2026-12-03.json`, giờ tạo 11,7 / 12,0 / 14,8 / 15,0 / 15,5 / 15,7 / 17,0 / 17,3 / 17,4 / 17,8 / 20,7 / 22,5 / 24,5 / 31,1 / 53,5s); tool 930 ở T+1…T+16 các ngày 11/07, 29/10, 30/10, 31/10 (`sniper_runs.log` laptop; vps2 `~/goodminton/sniper_runs.log`); 29/10 places báo trống ~T+14 rồi 930 (api_notes §4g). App có tính năng hàng chờ (`BOOKING_QUEUE_UTILITY`, `customer-utility-queue/app/{id}`, accept/reject có đếm ngược) — chưa rõ có liên quan |
| A20 | Gate của book (sau ticket-info 200) còn hiệu lực ≥90s nếu không xem khung khác, và không mất sau một lần book 930 | [agent] | real-probe (vắng) | 3/12 10:16–10:19: book lại cùng sân 15s sau 930 → 930; book 90s sau ticket-info → 930 (sân kín: 930 = đã qua gate) |
| A21 | Book bị 930 KHÔNG tính vào giới hạn 3 lệnh/60s và lặp lại không sinh 1321 | [agent] | real-probe (vắng) | 3/12 10:20: 5 lệnh book sân kín trong 18,5s đều 930 | · **14/12 14:40 (vắng), đúng nhịp bấm lại #016:** 6 vòng xem → ticket-info → book vào sân kín trong 6,2s (lệnh book cách nhau ~1,15s) → 6 lệnh book đều 930, 7 ticket-info và 7 lệnh xem đều 200, không 1321, không bị chặn tần suất (`.analysis/p_retry_dry.py`). Lúc 08:30 chưa đo
| A22 | Hai lệnh book song song vào 2 sân cùng khung đều thành công (hạn mức không chặn lệnh đồng thời) | [agent] | real-probe (vắng) 1/1 | 3/12 10:15: CL04 ∥ CL10 4/12 14:00 → cả hai OK, đã hủy cả hai. Owner muốn một phát → KHÔNG dùng · 14/12: dòng "một phát" đã được owner thay, nhưng agent vẫn KHÔNG dùng: ra 2 vé rồi hủy 1 là vượt hạn mức nhờ lỗi tranh chấp của server, và sân bị hủy không trống lại ngay (A15) → cư dân khác mất sân đó. Chỉ làm nếu owner yêu cầu rõ |
| A23 | Gate của book mất nếu có lệnh XEM (places) sau ticket-info; ticket-info gửi chồng lúc lệnh xem đang bay vẫn có hiệu lực nếu xem về trước | [agent] | real-probe (vắng) | 3/12 10:29: places → ticket-info → places lại → book = 1321 (V1, sân kín); ticket-info ∥ places → book = đặt được (V2), đối chứng V3 đặt được (đã hủy cả hai). Giải thích A16b cũ. Chạy khô một phát bản đầu (xem lại ở T+3 sau ticket-info) → 1321 |
| A24 | Sau một lệnh xem lại (làm mất gate, A23), ticket-info lại đúng sân thì book qua được; trạng thái trống/kín trong places cập nhật ngay khi có vé | [agent] | real-probe (vắng) | 4/12 09:20: 5/12 14:00 Tonkin: places → ticket-info → places lại (T+3) → ticket-info → book T+6 = đặt được (đã hủy); places ngay sau book (T+6,5) = KÍN. Lúc 08:30 chưa đo |
| A25 | Lúc một sân chuyển KÍN trong `places` = lúc lệnh book của người khác được server nhận (đo được "server nhận book từ giây nào" mà không tốn lệnh book) | [agent] | unverified lúc 08:30 | Lúc vắng 4/12 09:20: places 0,3s sau lệnh book của chính mình đã KÍN (A24). A15: sân HỦY thì không trống lại ngay → chiều kín→trống không dùng được | · 5/12 08:30: dùng được lúc đông (41 lệnh xem/43s đều 200, ~0,35s/lệnh từ T+19). Chưa kiểm độ trễ kín sau một lệnh book thành công lúc đông · **Giới hạn (review 6/12):** "không sân nào kín trước T+34,6" KHÔNG chứng minh server chưa nhận ai — người bấm app cũng bị nghẽn; độ trễ `isFull` lúc đông chưa đo
| A26 | Sau ~T+60 không còn 930 giả (lệnh book vào sân còn trống thì được nhận) | [agent] | unverified | 1 mẫu: 3/12 tool đặt được Tonkin ở T+75,6. Chưa có lệnh book nào của tool trong T+17…T+75 |
| A27 | Lệnh book của tool được server xử như lệnh của app lúc đông | [agent] | unverified | Tool 0/15 trong T+0,7…T+17 (đều 930); owner bấm app được nhận ở T+11,7…17,8 trong 10/15 vé. Chưa loại trừ khác biệt request (`total-point`, `classifies`, nhịp, đường mạng) | · **6/12 owner khẳng định: như nhau** → ngừng theo đuổi; chỉ mở lại nếu có bằng chứng lúc đông · **Review 14/12:** khác biệt đã biết về GIÁ TRỊ (cấu trúc và `cs` thì khớp): app gửi `bookingDate` = giờ mở màn hình + 24h, tool gửi 12:00 trưa ngày chơi; tool gửi `device-inf` máy ảo và `app-version-name: 1.6.0`; tool bỏ `classifies`/`total-point`. Giờ vắng không ảnh hưởng (hàng chục lần đặt được, kể cả T+75,6 ngày 3/12). Mở lại khi: 2 phát đủ sức bền mà không lệnh nào của tool được nhận trong khi sân có người khác lấy
| H3 | 930 lúc đông KHÔNG phải do giữ chỗ / khoá gắn với ticket-info hay lệnh book của người khác | [agent] | unverified | Owner nêu 14/12 ("có người vào thẳng bước cuối, chiếm slot nhưng không xác nhận"); review 14/12 mục 3. Một tài khoản không kiểm được. Ngược: 3/12 khung 10:00 Tonkin (không ai tranh) vẫn 930 ở T+9,6/12,1; 5/12 Tonkin trống ≥40s sau 930. Nếu sai: thứ cần dày là vòng ticket-info → book, không phải lệnh book lại ngay. Cách đọc từ log: lệnh được nhận là lệnh book lại ngay (quyền cũ) hay lệnh ngay sau ticket-info mới |
| A28 | Quyền book sống qua ≥15 lệnh 930 liền (cách 1s) lúc đông, và ~1 lệnh book/giây trong 2 phút không bị chặn tần suất / Cloudflare | [agent] | unverified lúc 08:30 | Vắng 14/12: 3 lệnh 930 liền giữ quyền (14:55), 20 lệnh/22s không bị chặn (14:53); 3/12: quyền giữ 90s. **15/12 08:30: đúng tới 14 lệnh 930 liền + 42 lệnh/51s, không 1321, không bị chặn.** Cửa sổ `single_fast_until_s` và trần 120 lệnh dựa vào đây; chốt: lệnh book lại ngay bị 1321 → tắt, 3 mã lạ → dừng, 403/429 → dừng |
| A29 | `classifies` và `booking-time` KHÔNG làm mất quyền book; `places` (kể cả khu khác) làm mất; ticket-info lặp lại không cần xem lại vẫn 200 và giữ quyền; ticket-info ∥ book: book vẫn qua cổng | [agent] | real-probe (vắng) 1/1 | 15/12 10:02 `.analysis/p_keepgate.py` trên sân kín 16/12 18:00 CL06: book sau classifies = 930, sau booking-time = 930, sau places khu MIK = **1321**, sau ticket-info lặp = 930, ticket-info ∥ book = 930. Nhưng `classifies.isFull` TRỄ: 1s sau khi đặt sân cuối của khu vẫn "còn", ~60s sau mới "KÍN" → không dùng để biết sân vừa kín |
| A30 | Nhiều lệnh book/giây, gửi chồng nhau, vào cùng một sân không bị chặn và không sinh 1321 | [agent] | real-probe (vắng) | 15/12 10:03 `.analysis/p_burst.py`: 2/s ×10, 5/s ×25, 10/s ×40 vào sân kín → 75/75 đều 930, trễ 0,26–0,57s. Lúc 08:30 chưa đo (đã đo lúc đông: ~0,9 lệnh book/s + ~1,8 lệnh xem/s trong 35s không bị chặn — 15/12) |
| A31 | Sân vừa bị HỦY vẫn hiện KÍN trong `places` nhưng lệnh book qua API thì ĐƯỢC NHẬN (app không cho chọn sân "kín" nên chỉ tool đặt được) | [agent] | real-probe (vắng) 3/3 | 15/12: đặt 16/12 16:00 CL04 lúc 10:03:54, hủy 10:03:58; 10:04:55 `places` báo CL04 KÍN → ticket-info 200 → book **đặt được** (txn 5983345, đã hủy). 15/12 14:26 (`p_release.py`): đặt + hủy 16/12 16:00 CL04, xem lại 10s một lần → `places` báo KÍN tới +113s, **trống lại ở +123s** (cửa sổ chỉ tool đặt được ≈ 2 phút). 14:33 (`p_release_dry.py`, code thật `watch_released`): book 2s sau khi hủy, sân hiện KÍN → **đặt được** (txn 5984354, đã hủy). Chưa đo: 2 phút là thời gian sống của cache hay lịch làm mới cố định; tần suất người ta hủy vé 18:00 (15/12 10:16–11:46: 181 vòng, chưa lần nào) |
| A32 | Book cho ngày chưa mở trả 1060 "Khung giờ đăng ký tiện ích không hợp lệ", KHÔNG phải 930 | [agent] | real-probe | 15/12 10:04: 17/12 06:00 CL03 — xem 200, ticket-info 200, book 1060. → 930 đầu phiên không phải "ngày chưa mở"; không có đường lách đặt trước. L8 đóng |

## Missed
<!-- Owner ghi khi agent kẹt hoặc bám hướng sai mà kit KHÔNG kích hoạt.
     Một dòng: ngày — chuyện gì — lẽ ra là signal nào. -->

---

## #017 — [2026-12-15] [agent] Bấm dồn: nhiều lệnh book/giây vào đúng sân muốn, không khoảng nghỉ; canh sân nhả qua API

- [owner] 2026-12-19 ~07:44: "đổi sang ưu tiên mik trước tonkin" (thay thứ tự "Tonkin trước, MIK sau" của 4/12). Áp dụng từ phát 19/12 08:30 (ngày chơi 20/12): `area_names=["MIK","Tonkin"]`, cấu hình khác giữ nguyên; hẹn lại 07:48.

**Status:** active (phát 16/12 **đặt được** MIK 17/12 18:00; phát 17/12 và 18/12 **đặt được Tonkin** 18/12 và 19/12 18:00; đã hẹn phát 19/12 08:30 cho ngày chơi 20/12, cùng cấu hình; tuần thử 15–19/12 theo lời owner 14/12 "cứ đặt rồi hủy tùy thích")
**Vì sao:** phát 15/12 (#016): 42 lệnh book trong 51s đều 930 khi Tonkin còn trống, rồi một người khác được nhận đúng trong khe 1,6s giữa hai lệnh của tool. Goal owner 14/12: "muốn đặt sân nào thì phải đặt được sân đó" → phải áp đảo về mật độ lệnh quanh lúc server chịu nhận, và không được có đoạn "mù".
**Approach:**
1. Lệnh đầu như #015. Bị từ chối → **bấm dồn** `single_burst_rate` lệnh book/giây vào CÙNG một sân bằng quyền book đang có, gửi chồng nhau (không chờ lệnh trước về). Cùng một sân nên không thể ra hai vé; không bao giờ bắn hai sân cùng lúc (A22 không dùng).
2. Trước T+`single_fast_until_s` (20) không xem lại. Sau đó cứ 5s ngừng bắn ~0,7s: xem lại theo thứ tự ưu tiên → ticket-info sân trống đầu tiên → bắn tiếp. Tonkin kín thì chuyển MIK; cả hai kín thì dừng.
3. Lệnh đang bay được chờ tối đa 3s trước khi kết luận (lệnh được nhận có thể về muộn). 1321 ở lệnh gửi sau ticket-info gần nhất, 5 lệnh liền → ticket-info lại không cần xem (A29), 3 lần vẫn vậy → dừng. 403/429/không phải JSON → dừng ngay. 3 mã lạ liền → ngừng 5s, quá 3 lượt → dừng.
4. **Canh sân nhả (A31):** sân có người hủy vẫn hiện KÍN trong app nhưng book qua API thì được → sau phát 08:30, script `.analysis/p_tail.py` chạy trên vps2 tới 17:29: mỗi 30s xem → ticket-info → book MÙ Tonkin rồi MIK khung 18:00 dù hiện kín; đặt được thì GIỮ vé. Bị 401 (owner mở app) → chờ 10 phút rồi đăng nhập lại, tối đa 8 lần. Tuần này là phép đo tần suất nhả; có giá trị thì đưa vào dịch vụ. **Bổ sung 15/12 chiều:** đưa vào dịch vụ (`watch_released` trong `app/booking.py`, bật bằng `release_watch_until="17:29"`, mặc định tắt, `release_watch_period_s=30`): phát 08:30 không đặt được vì lý do thường (không phải 401/1102/bị chặn) thì dịch vụ tự canh tới giờ đó, cùng thứ tự sân và cùng luật dừng như script; bị chặn 403/429 thì dừng luôn để giữ IP cho phát sáng hôm sau. Lý do đưa vào sớm hơn dự định: script phải được bật từ laptop mỗi ngày, mà laptop mất đường tới vps2 (WARP giành lại ưu tiên định tuyến 3 lần trong ngày) và việc hẹn giờ trên laptop bị dừng vì hết RAM.
**Cấu hình phát 16/12:** `single_burst_rate=5`, `single_fast_until_s=20`, `single_max_books=600`, `single_retry_until_s=150`. Mỗi ngày đổi tối đa một thứ: không bị chặn mà vẫn thua → 10 lệnh/giây (đã đo lúc vắng).
**Dựa vào giả định:** A30 (gửi chồng 10 lệnh/giây không bị chặn — VẮNG; lúc đông mới đo ~1 lệnh book/s + ~2 lệnh xem/s), A28 (quyền sống qua 14 lệnh 930 — đã đo LÚC ĐÔNG 15/12), A29 (ticket-info lại không cần xem — vắng), A23/A24, A31 (1 mẫu). Chưa biết cơ chế 930 lúc đông ("tới một lúc mới nhận" hay "tranh khoá"): cả hai đều thưởng cho mật độ lệnh, nên không chờ biết mới làm.
**Kill criteria:** bị 403/429 hoặc mã chặn tần suất ngay trong loạt bấm dồn lúc đông → giảm về 2 lệnh/giây, báo owner (rủi ro IP/tài khoản bị để ý). 3 phát bấm dồn liền mà lệnh được nhận vẫn là của người khác → mật độ không phải đòn bẩy: quay lại A27 (request của tool khác app: `bookingDate`, `device-inf`, phiên bản) và xin owner một lần bấm tay có ghi hình/ghi log để so. Canh sân nhả: cả tuần không có sân 18:00 nào nhả → bỏ.
**Kiểm (15/12):** 182/182 test (11 test bấm dồn: thắng ngay sau khi server mở, không xem trong cửa sổ đầu, xem định kỳ, chuyển sân, cả hai kín, trần lệnh/giờ, bị chặn, lệnh thắng về muộn, ticket-info lại, 1321 kéo dài, tắt thì như #016). Server thật giờ vắng, code thật (`.analysis/p_retry_dry.py`):
- 10:12 — Tonkin 16/12 18:00 (kín, luôn báo trống), 5 lệnh/giây: 45 lệnh book cách đúng 0,2s, một lần xem lại + ticket-info (0,67s) ở T+6,75, đều 930, không 1321, dừng đúng trần 45.
- 10:13 — 16/12 16:00 Tonkin (kín, báo trống 2 lần) → S1: 51 lệnh vào Tonkin đều 930 → lần xem thứ ba thấy KÍN → chuyển S1 CL09 → lệnh thứ 52 **đặt được** (txn 5983402, đã hủy).
- Canh sân nhả trong dịch vụ (15/12 chiều): 202/202 test (20 test mới: lấy sân nhả khi còn hiện KÍN, mọi lệnh xem đi trước ticket-info, thứ tự ưu tiên và chỉ một vé, hết giờ, 401 trả về nơi gọi, 1102, bị chặn, 10 vòng lỗi liền, đăng nhập lại sau 10 phút tối đa 8 lần). Đổi code thử: bỏ book sân hiện KÍN → 10 test hỏng; bỏ dừng khi 401 ở lệnh book → 1 test hỏng. Server thật 14:33: đặt + hủy CL04 16/12 16:00 rồi chạy `watch_released` với thứ tự [CL03 kín thật, CL04 vừa nhả] → vòng 1 **đặt được** CL04 lúc sân hiện KÍN (đã hủy). Cài lên vps2 15/12 15:03 (md5 đầu `booking 3bf19402`, `main e7e4c52d`, `config 5e04c638` khớp laptop↔vps2; dịch vụ active; hẹn lại phát 16/12 08:30 với `release_watch_until=17:29`, bấm dồn 5 lệnh/giây, đăng nhập OK). CHƯA chạy nguyên phiên 08:30 → canh sân nhả trên dịch vụ thật (lần đầu là 16/12).
- CHƯA kiểm lúc 08:30: 5 lệnh book/giây lúc đông có bị chặn không; độ trễ khi gửi chồng lúc nghẽn.

**Đã dựa vào / phải bù:** #015/#016 (giữ nguyên, bấm dồn là nhánh riêng bật bằng cấu hình), A28 (real-probe lúc đông), A29/A30/A31 (real-probe VẮNG), A23/A24. Phải bù: không; phần canh sân nhả đang là script ngoài dịch vụ và đụng luật "một tài khoản một phiên" (A5) — owner mở app thì script bị đá, script đăng nhập lại thì app của owner bị đá.

### Kết quả (mỗi ngày một dòng)

| Ngày bắn | Ngày chơi | Bấm dồn: số lệnh, mốc | Kết quả | Canh sân nhả |
|---|---|---|---|---|
| 16/12 | 17/12 18:00 | Lệnh đầu Tonkin CL06 T+3,94 (930) → bấm dồn CL06 T+4,46…20 (79 lệnh, ~5/giây, đều 930) → xem T+20,1: CL06 **KÍN**, MIK CL05 trống → bấm dồn CL05 T+21,4…60 (xem lại 6 lần, CL05 luôn trống). **248 lệnh, 243 lệnh 930**, không 1321, không 403/429, không mã lạ; đa số trả về sau 0,3–0,5s | **ĐẶT ĐƯỢC MIK CL05 18:00–20:00 ngày 17/12, txn 5992264, GIỮ.** Lệnh thắng là lệnh 238, gửi T+58,48, về T+60,50 (chậm 2s, các lệnh quanh đó ~0,35s) | Không cần (đã trúng). Script `p_tail.py` ngày 15/12 (cho ngày chơi 16/12): 101+ vòng tới 17:29, Tonkin CL06 và MIK CL05 luôn KÍN, book mù đều 930 → không sân nào nhả. Log `.analysis/tail-2026-12-15.log`, `.analysis/vps-sniper_runs-2026-12-16.log` |
| 17/12 | 18/12 18:00 | Lệnh đầu Tonkin CL06 T+2,96 (930) → bấm dồn CL06 T+4,37…60, xem lại 7 lần từ T+20,2: CL06 **luôn trống**. **250 lệnh, 245 lệnh 930**, không 1321, không 403/429 | **ĐẶT ĐƯỢC TONKIN CL06 18:00–20:00 ngày 18/12, txn 5997137, GIỮ.** Lệnh thắng là lệnh 247, gửi T+59,70, về T+60,48 | Không cần (đã trúng). Log `.analysis/vps-sniper_runs-2026-12-17.log` |
| 18/12 | 19/12 18:00 | Lệnh đầu Tonkin CL06 ~T+3,7 (930) → bấm dồn CL06 T+4,44…60, xem lại 7 lần từ T+20: CL06 **luôn trống**. **253 lệnh, 249 lệnh 930**, không 1321, không 403/429 | **ĐẶT ĐƯỢC TONKIN CL06 18:00–20:00 ngày 19/12, txn 6001137, GIỮ.** Lệnh thắng là lệnh 250, gửi T+59,91, về T+60,56 | Không cần. Log `.analysis/vps-sniper_runs-2026-12-18.log` |

**Nhận xét [agent] 16–18/12 (3 lần thắng liền, chưa rõ cơ chế):** 18/12 lặp lại lần nữa: lệnh được nhận về T+60,56. Ba lần thắng về ở T+60,50 / 60,48 / 60,56 → nhiều khả năng server chỉ thật sự nhận vé từ khoảng 08:31:00 giờ server, mọi lệnh trước đó 930 dù sân trống; bám tới mốc đó là đủ. Chưa giải thích được Tonkin 16/12 kín trước T+20. 17/12 lặp lại: Tonkin trống suốt 60s, 245 lệnh 930, lệnh được nhận về lúc T+60,48 (16/12: T+60,50). hai ngày liền, lệnh được nhận rơi vào khoảng T+54…60 trong khi sân hiện trống suốt từ T+0 và mọi lệnh trước đó đều 930 (15/12: người khác, Tonkin, ~T+54,5…56,1; 16/12: tool, MIK, T+58,5). Có thể server chỉ bắt đầu nhận một sân sau một quãng cố định, hoặc có lệnh giữ chỗ của người khác hết hạn ở đó. Tonkin 16/12 thì kín trước T+20, nên đây không phải luật cho mọi sân. Chưa đổi gì vì nhận xét này; phát 17/12 giữ nguyên cấu hình (thắng → không đổi) để xem lặp lại không. Kill criteria "3 phát liền thua người khác" reset về 0.

## #016 — [2026-12-14] [agent] Bấm lại như owner bấm tay: 930 mà sân còn trống thì xem lại → ticket-info → book lại

- [owner] 2026-12-14 (kể lần đặt tay thứ Bảy 12/12): "tôi vào tới bước đặt sân cuối cùng của sân mik, bấm đặt thì báo hết sân, nhưng sau đó trở lại thì chưa có nhãn hết sân, vào đặt thử lại thì vẫn hết sân, tôi lại trở lại và đặt thì lại được"
- [owner] 2026-12-14 (agent hỏi: cho tool bấm lại khi bị báo hết sân mà sân vẫn trống, tới khi đặt được hoặc sân kín hẳn?): "đồng ý, tool làm như tôi"

- [owner] 2026-12-14 (agent hỏi: hẹn bắn 08:30 sáng mai 15/12 cho ngày chơi 16/12, khung 18:00, Tonkin trước rồi MIK, đặt được thì giữ vé?): "Hẹn sáng mai 15/12 (Recommended)"

- [owner] 2026-12-14 chiều (agent hỏi: sáng mai có bật "đặt lại ngay, không xem lại sân" không — agent đề nghị chưa bật; muốn bật thì nhắn "bật luôn"): "bật luôn"

**Status:** active — thay ràng buộc "Chỉ một phát duy nhất" (3/12) bằng lời owner 14/12 ở trên. Đã cài vps2 14/12 14:41 và hẹn phát 15/12 08:30 (ngày chơi 16/12).
**Vì sao:** 930 lúc đông không có nghĩa hết chỗ (5/12: Tonkin trống ≥40s sau 930; 12/12 owner bấm 3 lần cùng sân mới được). Một lệnh/ngày: 0/2 phát đã bắn (4/12, 5/12).
**Approach:** lệnh book đầu giữ nguyên #015 (book ngay khi ticket-info của sân ưu tiên xong). Nếu 930 (hoặc 1321): lặp tới khi đặt được / mọi sân đã chọn kín / hết `single_max_books` lệnh / quá T+`single_retry_until_s`:
1. Xem lại theo thứ tự ưu tiên (bỏ khu đã thấy kín) → sân trống đầu tiên. Không còn → dừng.
2. ticket-info sân đó (lệnh xem làm mất quyền book — A23/A24; cũng là việc app làm khi vào lại bước cuối).
3. book lại, cách lệnh book trước ≥ `SINGLE_RETRY_GAP_S`.
Dừng ngay khi 401/1102, hoặc 2 lệnh book 1321 liên tiếp. Sau cùng vẫn theo dõi tới T+60 (#014) nếu còn giờ.
**Dựa vào giả định:** A21 (book 930 không tính vào giới hạn 3/60s — mới đo lúc VẮNG), A4 mới (places không bị chặn, đo cả 08:30 5/12), giới hạn ticket-info lúc đông chưa rõ (§4i), A24 (xem lại → ticket-info → book qua được; vắng).
**Kill criteria:** lệnh book lại bị 1321/chặn ngay từ lần 2–3 lúc đông → giới hạn book áp cả cho 930, giảm số lệnh/giãn nhịp. Bị Cloudflare 403 trong lúc lặp → dừng, báo owner. 3 phát liền không lệnh nào được nhận trước khi sân kín → báo owner kèm số liệu.

**Cấu hình:** `single_max_books=30`, `single_retry_until_s=180` (mặc định code, ban đầu 8/90 — xem bổ sung dưới; `single_max_books=1` = một lệnh như #012–#015). `SINGLE_RETRY_GAP_S=1,0`. Lệnh xem/ticket-info của phần bấm lại không tính vào ngân sách 3/5 lệnh của phát đầu.
**Kiểm (14/12):** 154/154 test (15 test bấm lại, 5 test chặn tầng ngoài; gỡ bước xem lại → 4 test đỏ, gỡ bước ticket-info lại → 8 test đỏ). Server thật giờ vắng, code thật, `.analysis/p_retry_dry.py` (lệnh xem bị sửa để báo một sân KÍN là trống):
- 14:38 — 15/12 14:00 Tonkin (kín), MIK (trống): book Tonkin **930** → xem lại Tonkin KÍN → xem MIK trống → ticket-info → book lần 2 **đặt được** (txn 5978932, đã hủy). Lệnh book thứ hai gửi 1,55s sau lệnh đầu.
- 14:40 — Tonkin kín, luôn báo trống: 6 vòng xem → ticket-info → book trong 6,2s, 6 lệnh book đều 930, dừng đúng ở `max_books=6`. Không bị chặn tần suất (A21).
- CHƯA kiểm lúc 08:30: độ trễ mỗi vòng lúc đông (5/12 ticket-info mất 3,7–5,7s tới ~T+19), giới hạn tần suất lúc đông, và việc 930 lúc đông có phải ngẫu nhiên theo từng lệnh hay không (nếu không, bấm lại cũng không giúp).

**Bổ sung 14/12 chiều (agent, sau khi owner hỏi "còn gì cần test không? còn khả năng nào không?"):**
- Trần 8 lệnh / T+90 có thể hết TRƯỚC lúc sân còn trống mà đặt được (5/12 Tonkin trống tới T+57+; 3/12 lần duy nhất tool đặt được là T+75,6) → nâng thành trần an toàn `single_max_books=30`, `single_retry_until_s=180`. Điều kiện dừng chính vẫn là "đặt được" hoặc "mọi sân đã chọn kín" — đúng lời owner đã đồng ý.
- Lệnh book mất kết nối / thân không đọc được (chưa rõ kết quả): trước đây dừng; nay xem lại rồi bấm tiếp (sân còn trống = lệnh đó không được nhận — A24; hạn mức 1 vé/ngày chặn đặt trùng — A8). Kết thúc mà không có vé thì báo "kiểm tra vé trong app".
- Mã lỗi lạ ở lệnh book (vd giới hạn "60s", chưa biết mã): chờ 5s rồi bấm lại, 3 lần liền thì dừng. 403/429/Cloudflare: dừng ngay.
- `single_fast_rebooks` (mặc định 0 = TẮT, chờ owner quyết): sau một lệnh 930, book lại ngay cùng sân n lần bằng quyền book đang có (A20), không xem lại, rồi mới đi một vòng đủ. Lúc đông một vòng đủ mất 2–6s (ticket-info 3,7–5,7s trước ~T+19) còn một lệnh book ~0,3s.
- Server thật 14:53 (vắng): 20 vòng xem → ticket-info → book vào sân kín trong 22s — 20 lệnh book đều 930, không 1321, không bị chặn tần suất.
- Server thật 14:55 (vắng), `single_fast_rebooks=3`: 12 lệnh book trong 12s theo nhịp 1 lệnh đủ phễu + 3 lệnh book lại ngay (cách 1s) — đều 930, không 1321 → quyền book sống qua ít nhất 3 lệnh 930 liền (A20, vắng). Lúc 08:30 chưa đo.
- Đã cài vps2 14:56 và hẹn lại phát 15/12 08:30 với 30 lệnh / T+180, `single_fast_rebooks=0`. Các lần chạy khô đăng nhập từ laptop làm token trên vps2 bị 401; lần hẹn lại đã đăng nhập mới. Không chạy probe nào nữa trước phát bắn.
- Owner "bật luôn" → phát 15/12 chạy `single_fast_rebooks=3` (giá trị đã chạy khô 14:55): nhịp = 1 lệnh đủ phễu + tối đa 3 lệnh book lại ngay cách 1s, rồi xem lại → ticket-info → lặp. Thêm chốt: lệnh book lại ngay bị 1321 (quyền book không sống qua 930 lúc đông) → tắt book lại ngay cho hết phiên, quay về vòng đủ; lệnh đủ phễu kế tiếp cũng 1321 → dừng (2 lệnh 1321 liền). Kill criteria riêng: bị chặn tần suất / mã lỗi lạ ngay sau các lệnh book lại ngay → tắt, báo owner.
- Chỉ đo được lúc 08:30 (phát 15/12 sẽ ghi vào log): thời gian mỗi vòng lúc đông, có bị chặn tần suất không, có lệnh bấm lại nào được nhận khi sân còn trống không, lệnh book đầu của #015.

**Bổ sung 14/12 tối (agent; owner yêu cầu "nghiên cứu lại từ đầu", rồi đặt goal và cho cả tuần để thử — 3 dòng [owner] mới ở Owner brief):**
- **Lỗi cấu hình đã cài (agent và reviewer cùng thấy, độc lập):** bật `single_fast_rebooks=3` mà giữ trần 30 lệnh → lệnh thứ 30 ở ~T+42 (mô phỏng code thật với độ trễ 5/12), TRƯỚC các mốc muộn sân còn đặt được (T+53,5 / ≥T+57,6 / T+75,6). Hạn T+180 không bao giờ tới lượt. → `single_max_books` mặc định **120** (≈T+130 với ~1 lệnh/giây; qua mọi mốc muộn đã đo, vẫn có trần).
- **Lỗ hổng nhịp trong đoạn nghẽn:** với 3 lệnh book lại ngay rồi một vòng đủ, đoạn T+9…T+16 không có lệnh book nào (vòng xem 1,8s + ticket-info 4,5–5,7s lúc nghẽn — 5/12), đúng khoảng T+11,7…17,8 chứa 10/15 vé owner bấm tay thắng. → `single_fast_until_s` (mặc định 0 = tắt; phát 15/12 đặt **20**): trước mốc đó chỉ book lại ngay cùng sân mỗi 1s, không xem lại; lệnh đầu tiên sau mốc đi một vòng đủ.
- **Hết nghẽn thì vòng đủ không thưa hơn book lại ngay** (1,1 so với 1,0 giây/lệnh — review 14/12) mà lệnh nào cũng có ticket-info mới (phủ cả H3) → ngoài cửa sổ đầu chỉ book lại ngay khi vòng xem → ticket-info vừa rồi mất hơn `SINGLE_FAST_MIN_CYCLE_S` = 1,5s; log thêm thời gian từng vòng.
- Mô phỏng (code thật, server giả, độ trễ 5/12; `scratchpad/sim2.py`, không gọi mạng): bản cũ book ở T+6,3 7,3 8,3 9,3 **16,0** 17,0; bản mới T+6,3 rồi mỗi 1,0s tới T+20, sau đó mỗi 1,1s (mỗi lệnh một vòng đủ), 38 lệnh tới T+45,7.
- Đánh đổi của cửa sổ đầu: Tonkin bị người khác lấy trong T+6…20 thì tới ~T+21 tool mới thấy và sang MIK (bản cũ thấy ở ~T+11 nhưng vì ticket-info nghẽn cũng phải ~T+16 mới book MIK). Chấp nhận vì goal mới của owner là đúng sân mình muốn.
- 171/171 test (6 test mới; gỡ điều kiện cửa sổ → 3 test đỏ, gỡ điều kiện "vòng chậm" → 1 test đỏ). **Server thật: CHƯA chạy được** (đổi lúc 21:30, ngoài khung 08:30–17:30 mọi lệnh trả 1059) → phát 15/12 là lần chạy thật đầu tiên của hai điều kiện mới. Phần lõi "book lại ngay bằng quyền cũ" đã chạy khô thật 14:55.
- Sửa test nối dây: giá trị mong đợi (30, 180, 0) → (120, 180, 0, 0.0) vì đổi mặc định có chủ ý, không phải nới test cho qua.

**Cách đọc log phát 15/12 (ghi TRƯỚC khi có kết quả):**
1. Lệnh được nhận (nếu có) là lệnh book lại ngay hay lệnh ngay sau ticket-info mới; ở mốc nào. Book lại ngay được nhận → H3 sai với lần đó. Chỉ lệnh sau ticket-info mới được nhận, lặp lại vài ngày → nghiêng H3.
2. Lệnh book lại ngay có bị 1321 không (A20/A28 lúc đông).
3. Có mã lỗi lạ / bị chặn tần suất không, ở lệnh thứ mấy (A21/A28).
4. Thời gian mỗi vòng xem → ticket-info sau T+20 (log mới).
5. Lúc dừng: vì sân kín (kín ở mốc nào), hết 120 lệnh, hay T+180; MIK kín lúc nào.
6. 08:27–08:30 có 403 Cloudflare không.

**Kill criteria thêm:** (a) 403 Cloudflare lại xuất hiện quanh 08:27–08:30 → IP máy chủ ở Đức là nghi phạm chính: đưa owner phương án chạy từ IP Việt Nam (L9), không tự vá thêm ở tầng đăng nhập. (b) Thua vì hết lệnh/hết giờ khi sân còn trống ở lần xem cuối → KHÔNG tính vào "3 phát liền không lệnh nào được nhận"; nâng trần. (c) Lệnh book lại ngay bị 1321 ngay lần đầu lúc đông → A28 sai: tắt `single_fast_rebooks`, đi vòng đủ.

**Kế hoạch thử tuần 15–19/12 [agent] (owner cho cả tuần, "cứ đặt rồi hủy tùy thích"):**
- Mỗi sáng 08:30: một phát #016 thật vào 18:00 Tonkin → MIK; mỗi ngày đổi tối đa MỘT thứ theo log hôm trước. Đặt được thì GIỮ vé (đó chính là goal; owner muốn bỏ thì nhắn, agent hủy) — hôm đó hết hạn mức nên không probe giờ vắng.
- Hôm không đặt được (còn hạn mức), giờ vắng, đặt được thì hủy ngay: (1) lệnh nào giữ được quyền book mà vẫn biết sân kín — `classifies` / `places` khu khác / `booking-time` chen giữa ticket-info và book (sân kín: 930 = quyền còn, 1321 = mất) → nếu có, bỏ được đoạn "mù" của cửa sổ đầu; (2) ticket-info lặp lại không cần xem lại, chen giữa các lệnh book; (3) L7: đọc cấu hình hàng chờ đúng tham số `utilityCode`; (4) L8: MỘT lệnh book cho ngày chưa mở, khung không ai tranh, chỉ để biết mã lỗi (930 → "hết chỗ" đầu phiên có thể là "ngày chưa mở"); lỡ đặt được thì hủy ngay, không dùng làm đường đặt sân.
- Nếu 2 phát liền cho thấy 930 không phụ thuộc lệnh của mình (L4): một sáng bắn vào khung không ai tranh ở nhiều mốc.

**Sửa kèm (lỗi lộ ra 7/12):** `_ensure_logged_in` — 403/429/5xx mà thân không phải JSON (Cloudflare/nginx) không còn bị coi là token hỏng: giữ token, hỏi lại `user/me` mỗi 20s, tới sát giờ bắn vẫn bị chặn thì vẫn bắn bằng token đang có. Chỉ 401 / phản hồi JSON của app mới dẫn tới đăng nhập lại.

**Đã dựa vào / phải bù:** #015 (lệnh book đầu, chưa từng chạy lúc 08:30), A23/A24 (xem → ticket-info → book; real-probe vắng + 14/12), A21 (real-probe vắng, 14/12 đúng nhịp), A4 (places không bị chặn; real-probe cả 08:30 5/12), A20 + A28 (book lại bằng quyền cũ: A20 real-probe VẮNG, A28 unverified lúc 08:30 — cửa sổ T+20 và trần 120 dựa vào đây), H3 unverified. Chỉ đánh một sân tại một thời điểm (Tonkin tới khi kín mới sang MIK). Phải bù: không — nhưng ngân sách `calls`/`limits` 3/5 lệnh của phát đầu là quyết định [agent] cũ (A4 cũ) mà phần bấm lại phải đi vòng qua bằng `budget=False` và `_look` riêng; chỗ này là signal 7 mức nhẹ, ghi nhận, chưa gỡ vì ngân sách cũ vẫn bảo vệ phát đầu lúc 08:30 (chưa đo ticket-info >5/60s lúc đông).

### Pivot memo — 2026-12-14 tối

- **Date:** 2026-12-14
- **Signal:** owner yêu cầu xét lại ("nghiên cứu lại từ đầu, còn cách nào mà ta có thể bỏ sót không?")
- **Evidence:** docs/decisions.md, `.analysis/` (log 3–5/12, 14/12; dữ liệu giải mã app), mô phỏng `sim_budget.py` của reviewer
- **Review file:** docs/reviews/2026-12-14-xet-lai-tu-dau-don-bay-bo-sot.md
- **Verdict:** fix-implementation (giữ #016; trần 30 lệnh hết quá sớm; 11 đòn bẩy chưa thử)
- **Điểm reviewer nêu & cách xử lý:**
  1. Trần 30 lệnh, O1 hay O2: **O1, nâng lên 120** (reviewer đề nghị ~80; 120 để hạn dừng chính là "đặt được / sân kín" như lời owner, vẫn có trần).
  2. Hết trần mà sân còn trống: trần đủ lớn để điều kiện dừng là sân kín hoặc ~T+130; không thêm nhánh "lệnh muộn".
  3. Xen kẽ Tonkin/MIK: **không làm, không hỏi lại** — owner vừa nói "muốn đặt sân nào thì phải đặt được sân đó" → giữ "hết Tonkin mới sang MIK". Sau cửa sổ đầu mỗi lệnh đều xem lại nên sang MIK ngay khi Tonkin kín.
  4. H3: đã thêm vào bảng Assumptions (unverified) + cách đọc log ghi trước; probe 2 tài khoản chờ owner có tài khoản phụ.
  5. `fast_rebooks=3`: **làm khác reviewer** (xem dưới); báo owner hai hệ quả trong tóm tắt.
  6. 403 Cloudflare: kill criteria (a) ở trên.
  7. Các sáng không chơi: owner đã cho cả tuần 15–19/12 → kế hoạch thử ở trên.
  8. A22 (2 lệnh song song): không dùng, lý do ghi ở ô A22; báo owner.
  9. L8 (book ngày chưa mở): owner trả lời "tùy bạn" → làm MỘT lệnh giờ vắng chỉ để lấy mã lỗi, đặt được thì hủy; không dùng làm đường đặt.
  10. L6 (tài khoản phụ cùng căn hộ): đã nêu với owner 14/12 tối, nhắc lại trong tóm tắt.
  11. L7 (hàng chờ): vào kế hoạch giờ vắng.
  12. A27/L10: đã ghi khác biệt và điều kiện mở lại vào ô A27.
  13. "Đã dựa vào / phải bù": cập nhật ở dưới.
- **Đi ngược reviewer (1 điểm):** reviewer khuyên không đổi code trước phát 15/12 (O3: "code chưa chạy khô thật mà đưa vào phát bắn") và giữ nguyên `fast_rebooks=3`. Agent vẫn đổi: thêm cửa sổ `single_fast_until_s=20` và điều kiện "vòng chậm mới book lại ngay". Lý do: (i) sau review owner đặt goal mới và cho cả tuần để thử, nên phát 15/12 là phát thử — hỏng thì mất 1/5 buổi thử, không mất buổi chơi; (ii) lỗ hổng T+9…16 nằm đúng khoảng owner hay thắng tay, chờ thêm một ngày là bỏ một lần đo ở đó; (iii) thay đổi nhỏ (hai điều kiện), 171 test + mutation, và lỗi phía server đã có chốt cũ che (1321 → tắt book lại ngay). Rủi ro còn lại, nói thẳng: hai điều kiện mới chưa từng chạy với server thật; nếu máy chủ lúc đông chặn chuỗi ~15 lệnh book liền thì phát này dừng sớm hơn bản cũ.
- **Decision:** giữ #016; nâng trần 120; cửa sổ book lại ngay tới T+20; ngoài cửa sổ chỉ book lại ngay khi vòng đủ chậm — quyết bởi: agent (cấu hình + thay đổi gọn trong một module, đảo ngược được)
- **Owner đã được báo:** có (tóm tắt 14/12 tối)
- **Outcome** (15/12): code mới chạy đúng lúc đông (cửa sổ T+20, vòng nhanh thì đi vòng đủ, dừng khi sân kín); trần 120 không còn là điểm nghẽn; vẫn không đặt được → mật độ ~1 lệnh/giây không đủ, sang #017. L7 (hàng chờ): `app-detail-by-code?utilityCode=CL` không có `enableQueue` → đóng. L8: A32 → đóng.

### Kết quả (mỗi ngày một dòng)

| Ngày bắn | Ngày chơi | Số lệnh book, mốc | Kết quả | Ghi chú |
|---|---|---|---|---|
| 15/12 | 16/12 18:00 | **42 lệnh**, T+5,6 → T+56,1. T+5,6…20: 14 lệnh book lại ngay cách ~1s (quyền cũ); T+21…56: 28 lệnh, mỗi lệnh một vòng xem → ticket-info (0,8–1,3s/vòng) | **42/42 đều 930, không vé** | Tonkin CL06 TRỐNG ở mọi lần xem tới T+54,8; lệnh 41 gửi T+54,48 (930), lệnh 42 gửi T+56,11 (930), xem T+56,48 → **KÍN**: người khác được nhận trong khoảng ~T+54,5…56,1 (khe 1,6s giữa hai lệnh của tool). MIK kín lúc xem T+56,8 (trước đó chỉ xem ở T+0,2); S1 ×2 kín lúc T+59. Không 1321, không mã lạ, không 403; token OK 08:27. Dừng đúng: mọi sân đã chọn kín. Log `.analysis/vps-sniper_runs-2026-12-15.log` |

**Đọc theo tiêu chí ghi trước (15/12):** (1) không lệnh nào được nhận — cả 14 lệnh quyền cũ lẫn 28 lệnh có ticket-info mới → H3 không giải thích được (ticket-info mới cũng 930 suốt 35s). (2) Quyền book sống qua 14 lệnh 930 liền lúc đông → A28 đúng tới 14 lệnh. (3) 42 lệnh/51s + ~56 lệnh xem/ticket-info không bị chặn. (4) Sau T+20 vòng xem → ticket-info 0,8–1,3s (hết nghẽn như 5/12). (5) Dừng vì sân kín ở ~T+55,5; trần 120 không chạm. (6) Không 403.
**Hệ quả [agent]:** 50 giây liền server từ chối mọi lệnh vào sân đang trống rồi nhận đúng một lệnh của người khác rơi vào khe 1,6s của tool. Dù cơ chế là "tới một lúc mới nhận" hay "khoá/tranh chấp, mỗi lúc chỉ một lệnh lọt" thì phần thắng tỉ lệ với MẬT ĐỘ lệnh quanh lúc đó: ~0,7 lệnh/giây của tool không đủ áp đảo. → #017.

## #015 — [2026-12-06] [agent] Mồi một lần, book NGAY khi ticket-info xong (không chờ mốc giờ)

- [owner] 2026-12-06 tối: "đồng ý, book ngay, hẹn cho ngày chơi 8/12"

**Status:** active (phát 7/12 08:30, ngày chơi 8/12)
**Vì sao:** căn cứ của mốc T+12/13 đã sụp (930 không gắn với cửa sổ giờ cố định — 5/12 930 ở T+17 khi sân trống; mốc owner T+11,7 là giới hạn tay người). Dữ liệu tool: trước T+12 0/6, T+12–17 0/4 → không có bằng chứng đợi tốt hơn. Owner muốn "nhanh nhất có thể".
**Approach:** `single_refresh_at_s=0` (tắt xem lại → đúng luồng #012 đã chạy thật lúc 08:30 ngày 4/12), `single_book_at_s=0`, `single_gate_deadline_s=20`:
1. T+0: booking-time ∥ places Tonkin ∥ places MIK.
2. Xem xong: ticket-info mọi sân trống, song song (lỗi → gửi lại sau 1s, tối đa 5 lệnh).
3. Book ĐÚNG 1 lần ngay khi sân ưu tiên cao nhất còn trống có ticket-info 200. Sân ưu tiên chưa xong thì CHỜ nó (không nhảy sang sân sau chỉ vì sân sau xong trước); sân ưu tiên hết lượt/thất bại thì sang sân kế. Hạn chót T+20: chưa có sân nào qua → không book.
4. Sau lệnh book: theo dõi 5 khu tới T+60 (#014, chỉ xem).
**Thay code:** tham số `gate_deadline_s` (mặc định = mốc book + 5s như cũ); chờ theo thứ tự ưu tiên thay vì "sân nào xong trước". Mặc định code giữ nguyên #013; giá trị #015 đặt trong config trên vps2.
**Dựa vào giả định:** A2/A3 (phễu), A13 (quyền book theo sân), A20 (giữ quyền — lúc đông đo được ≥8s ngày 4/12), hai sân giữ quyền song song (4/12 lúc đông: ti CL05 rồi CL06, book CL05 vẫn qua cổng), A23 (không xem sau ticket-info). Chạy khô server thật trước phát: KHÔNG làm được (sau 17:30 6/12 → 1059; phát lúc 08:30 7/12) — luồng này = luồng 4/12 đã chạy thật lúc đông, chỉ khác mốc book và cách chờ.
**Kill criteria:** lệnh book bị 1321 → lỗi phễu khi book quá sát ticket-info lúc đông, quay về mốc có khoảng đệm. Không book được vì quá hạn T+20 → ticket-info lúc đông chậm hơn dự kiến, nới hạn/ xem log.

### Kết quả (mỗi ngày một dòng)

| Ngày bắn | Ngày chơi | Diễn biến | Kết quả | Theo dõi sau book |
|---|---|---|---|---|
| 7/12 | 8/12 18:00 | 6/12 21:10–21:28: máy chủ 503, 44 lần đăng nhập mới OK. 7/12 08:27:01 kiểm token → **403 trang HTML của Cloudflare** (không phải JSON của app); code coi là token hỏng → đăng nhập lại 59 lần cách 3s, đều 403 → 08:29:58 "Không đăng nhập được trước giờ bắn" | **KHÔNG BẮN** — #015 chưa được thử | — |

Ghi chú (đọc lại 14/12, log `.analysis/vps-sniper_runs-2026-12-14.log`): 14/12 14:25 từ vps2 gọi thử 1 lần: `/user/me` 401 JSON, đăng nhập OK → hết bị chặn. Chưa biết vì sao 403 sáng 7/12 (bị chặn do 44+ lần đăng nhập tối 6/12, hay máy chủ siết Cloudflare sau sự cố 503, hay chặn theo giờ cao điểm). Từ 8/12 tới 14/12 không có phát nào được hẹn. Lỗi code: 403 HTML ở tầng Cloudflare bị coi là "token bị từ chối" → bỏ token đang tốt và dội 59 lệnh đăng nhập.

## #014 — [2026-12-04] [agent] Kế hoạch tìm mốc sớm nhất cho MỘT lệnh book: đo lúc sân bị lấy

- [owner] 2026-12-04 ~17:50: "tôi vẫn chỉ muốn đặt 1 lần, nhanh nhất có thể thôi, lên kế hoạch test, kiểm tra các thứ đi"

**Status:** active
**Vì sao:** tốc độ phễu không phải giới hạn (30–31/10 lệnh book đã tới server ở T+3…T+7, đều 930). Cái chưa biết là server NHẬN book từ giây nào. Mỗi ngày chỉ có một lệnh book nên phải đo bằng thứ khác: lúc các sân 18:00 chuyển KÍN (A25) chính là lúc lệnh book của người khác thành công.
**Đã kiểm 4/12 (vắng):** places không bị chặn 3/60s (A4 sửa); ticket-info không cho biết còn chỗ (9999); xem lại → ticket-info → book qua được (A24).
**Approach — mỗi ngày đúng 1 lệnh book, mọi thứ khác chỉ là lệnh xem:**
1. **5/12 08:30 (ngày chơi 6/12, owner chơi, đặt được thì giữ):** phát bắn giữ nguyên #013 (Tonkin trước, xem lại T+9,5, book T+13). Thêm `single_watch_until_s=60`: sau lệnh book xem cả 5 khu ~1 lệnh/giây tới T+60 (Tonkin và MIK mỗi ~3s, khu khác mỗi ~9s). Đọc: (a) 930 thật/giả; (b) từng sân trong 8 sân kín lúc nào sau T+13; (c) xem dày lúc đông có bị chặn (1321) không. Không rủi ro cho phát bắn vì chạy sau lệnh book; lỗi xem → dừng theo dõi.
2. **5/12 ~08:40 (vắng):** chạy khô với server thật bản có `single_poll_before` (xem các khu khác từ sau T+0 tới 3,5s trước lúc xem lại), đặt được thì hủy. Qua được và (c) không bị chặn → bật cho phát kế.
3. **Phát kế (nếu owner hẹn tiếp):** bật `single_poll_before` → biết trong ~6s đầu đã có sân nào bị lấy chưa.
4. ~~**Luật dời mốc `single_book_at_s` (mỗi ngày một bước, theo dữ liệu hôm trước):**~~ **BỎ 6/12 (pivot memo bên dưới)** — mốc server nhận book đổi theo ngày, một mẫu/ngày bước 2s không dò được:
   - 930 thật + có sân chuyển KÍN trước mốc book → server nhận book sớm hơn mình bắn → dời mốc về lần "còn trống" cuối cùng trước khi sân sớm nhất kín (không dưới ~T+3, sàn của phễu).
   - 930 giả (sân còn trống sau lệnh book) → server chưa nhận ở mốc đó → lùi 2s.
   - Đặt được → giữ mốc.
5. **Phép kiểm dứt điểm (cần một ngày owner không chơi):** lúc 08:30 book sân không ai tranh ở T+1/4/7/10/13, xem lại sau mỗi 930, đặt được thì hủy.
**Dựa vào giả định:** #012/#013 + A25 (unverified lúc 08:30), A4 mới (vắng), A23/A24. Chưa dùng: A18 (mồi hôm trước) — chỉ đáng thử nếu bước 3 cho thấy sân bị lấy trong 1–2s đầu.
**Kill criteria:** lệnh book bị 1321 → tắt theo dõi trước book và xem lại. Theo dõi bị chặn lúc đông → giảm nhịp/tắt, quay về 3 mẫu của #013. Sau 5 phát mà mốc sân bị lấy luôn sớm hơn sàn phễu (~T+3) → một lệnh book không thắng được bằng tốc độ, báo owner kèm phương án.
**Kiểm:** 122/122 test (5 test mới: theo dõi không bao giờ thêm lệnh book, lỗi xem dừng theo dõi, xem trước book vẫn kết thúc bằng ticket-info). Server thật: chưa chạy (khung 08:30–17:30 đã đóng lúc viết code) → `single_poll_before` mặc định TẮT.

### Kết quả (mỗi ngày một dòng)

| Ngày bắn | Mốc book | Kết quả | 930 thật/giả | Mốc từng sân kín | Theo dõi có bị chặn? | Mốc ngày sau |
|---|---|---|---|---|---|---|
| 5/12 (chơi 6/12) | định T+13, thực tế T+16,95 (ticket-info sau xem lại mất 5,7s) | **930**, không vé | **GIẢ**: Tonkin CL06 vẫn trống ở 14 lần xem sau lệnh book, từ T+17,3 tới T+57,6 | MIK CL05 trống T+34,6 → kín T+37,6; S1 CL09 trống T+47,6 → kín T+56,6; 6 sân còn lại (Tonkin, CL10, S2 ×2, Masteri ×2) còn trống tới T+53–60. Không sân nào trong 8 sân kín trước T+34,6 | Không: 41 lệnh xem trong 43s đều 200 (A4 mới đúng cả lúc 08:30) | chờ owner hẹn; bước 2 (chạy khô `single_poll_before` ~08:40 5/12) CHƯA làm — agent không có phiên chạy lúc đó |

- [owner] 2026-12-06 tối (phản hồi nhận định "tool bắn quá sớm" của review): "không phải sớm quá đâu, tôi đặt tay có vài lần chỉ 10s đã đặt được"

**Hệ quả (agent, 6/12):** rút nhận định "bắn quá sớm" như nguyên nhân. Khớp history: vé owner tạo ở T+11,7 và T+12,0. Server CÓ nhận book quanh T+10 — nhưng không phải lệnh nào cũng được nhận. Còn hai giải thích, chưa phân biệt được: (1) lúc đông mỗi lệnh book chỉ được nhận với xác suất thấp, với mọi người (5/12: Tonkin trống ≥40s sau 930; owner: "thường thua", "có lần bấm lại được"; tool 0/15 vẫn khớp với xác suất ~10%/lệnh); (2) lệnh của tool bị xử khác app (A27). Dưới (1), một lệnh/ngày không thắng đều được ở bất kỳ mốc nào.

- [owner] 2026-12-06 tối: "chắc chắn server nhận lệnh của tool và của app như nhau"

**Hệ quả (agent, 6/12):** bỏ hướng (2)/A27 theo khẳng định của owner (khớp capture 27/10 lúc vắng: request của app giống hệt tool từng byte; lúc đông agent không có bằng chứng ngược). Còn lại (1): lúc đông mỗi lệnh book được nhận với xác suất thấp. Không cần nhánh "gọi giống app" trong probe P.

### Pivot memo — 2026-12-06 (signal 5: A12 bị bác, chạm kill criteria #012 "930 mà sân vẫn trống")

- **Signal:** 5 · **Evidence:** `.analysis/vps-sniper_runs-2026-12-05.log`, bảng Kết quả #013/#014
- **Review file:** docs/reviews/2026-12-06-single-shot-930-gia-t17.md · **Verdict:** pivot (phạm vi: luật chọn mốc bắn — lựa chọn [agent]; "đúng một lệnh book" là [owner], giữ nguyên tới khi owner trả lời)
- **Điểm reviewer nêu & cách xử lý:**
  1. Luật dời 2s/ngày: **bỏ** (gạch ở bước 4). Mốc danh nghĩa 15 sẽ lặp lại đúng thí nghiệm T+17 đã hỏng.
  2. Hỏi owner về phương án B (gửi lại lệnh book cùng sân khi 930 mà sân còn trống): **hỏi trong tóm tắt 6/12**, kèm số liệu 5/12. Tới khi có trả lời: giữ đúng một lệnh.
  3. Probe P (nhiều lệnh book lúc 08:30 vào sân không phải mục tiêu, đặt được thì hủy): **hỏi owner** "chỉ đặt 1 lần" có áp cho lệnh thử không — trước đây là diễn giải của agent.
  4. Nếu vẫn một lệnh: phương án A — đưa cả cụm xem lại → ticket-info → book ra sau khoảng nghẽn (5/12: hết nghẽn ~T+19), có hạn chót; **chưa chốt mốc, chờ owner** (không có phát nào đang hẹn). Kill criteria mới: 930 giả lặp lại 2 phát liên tiếp ở mốc mới → báo owner, không tự dời tiếp.
  5. Khả năng tool bị xử khác app: ghi **A27 (unverified)**. P trả lời được một phần (sân không ai tranh mà vẫn 930 ở mọi mốc sớm → nghi request). Sau 2 phát nữa vẫn 0 lần được nhận trước T+60 → so request với app.
  6. Sửa bảng Assumptions: **đã làm** (A12 → bác bỏ; A25 thêm giới hạn; A26, A27 mới; 16 → 14 lần xem).
  7. Suýt không bắn 5/12 (ticket-info về cách hạn chờ 1,05s): bước xem lại T+9,5 nằm trong khoảng nghẽn — kill criteria #013 "dời xem lại sớm hơn" **sai hướng**, đúng là dời ra SAU khoảng nghẽn hoặc bỏ xem lại. Xử lý cùng điểm 4.
  8. `single_poll_before` và mọi lệnh xem trước book: **giữ TẮT**; cần chạy khô thật + probe giờ vắng "xem khu khác cùng khung có xoá gate không".
  9. Báo owner chi phí thật: **làm** — từ #012 mất 2/2 buổi (4/12, 5/12).
  10. Tóm tắt cuối có "Đã dựa vào / phải bù", ghi rõ giả định chỉ đo lúc vắng (A17, A21, A24, phạm vi A23): **làm**.
- **Decision:** bỏ luật 2s (agent). Mốc/phương án phát kế: chờ owner (B, A hay P). Không đổi code, không hẹn phát nào.
- **Owner đã được báo:** có (tóm tắt 6/12 tối)
- **Outcome** (điền sau):

## #013 — [2026-12-04] [agent] Phát một lệnh có xem lại ở T+9,5 và xem sau book; Tonkin trước

**Status:** active (làm 4/12 sáng, deploy trước phát 5/12 08:30 cho ngày chơi 6/12)
**Vì sao:** owner 4/12 chọn "Tonkin trước, MIK sau" và "Làm cả (a) và (b)" (dòng [owner] ở #012). Phát 4/12 (#012) nhận 930 ở T+13 mà không biết thật hay giả vì không có lần xem ngay sau book (kill criteria #012 cần nó nhưng code thiếu — lỗi của agent).
**Approach:** giữ #012 (một lệnh book ở T+13, không thử lại), thay phần xem:
1. T+0: booking-time ∥ places khu ưu tiên #1 (khu kín hết → xem khu kế), 1 ticket-info đón đầu sân trống đầu tiên (chỉ dùng nếu lệnh xem lại lỗi).
2. T+9,5 (`single_refresh_at_s`): xem lại khu của sân ưu tiên còn trống; kín → xem khu kế (bỏ khu đã thấy kín); rồi ticket-info sân trống đầu tiên (A23/A24: ticket-info là lệnh cuối trước book; lỗi → gửi lại sau 1s).
3. T+13: book đúng 1 lần như #012.
4. `single_check_after_book`: còn ngân sách places thì xem lại khu của sân vừa book, log "930 GIẢ" (vẫn trống) hoặc "930 thật" (đã kín). Chỉ đo, không đổi kết quả.
Ngân sách places (giả định 3/60s): T+0 Tonkin, T+9,5 Tonkin, sau book Tonkin = 3. Nếu phải sang MIK ở T+9,5 thì hết ngân sách cho bước 4 (log ghi rõ).
`area_names` trên vps2 đổi thành Tonkin, MIK. Tắt: `single_refresh_at_s=0` → đúng #012.
**Kiểm:** 117/117 test (server giả áp A23: lệnh xem xoá gate; 10 test mới, test cũ không sửa). Thử phá code (bỏ ticket-info sau xem lại) → 6 test mới hỏng. Chạy khô server thật 4/12 09:20: đường chính đặt được rồi hủy (A24); 16:00 Tonkin+S1 kín cả → không book, không tốn lệnh xem lại; 20:00 Tonkin kín → xem MIK → ticket-info → xem lại MIK → ticket-info → book đặt được (đã hủy), bước xem sau book bỏ vì hết ngân sách (đúng thiết kế).
**Dựa vào giả định:** như #012 + A23 (real-probe), A24 (real-probe vắng, chưa đo lúc 08:30), giới hạn places 3/60s (chạy khô 09:20 gửi 5 lệnh places trong ~30s vẫn 200 → giới hạn có thể khác; chưa đổi code). Mốc T+9,5 là lựa chọn [agent]: chừa ~3,5s cho xem + ticket-info (4/12 lúc T+1,4 ticket-info mất 3,7s; lúc T+13 book về 0,3s).
**Kill criteria:** 1321 ở lệnh book → lỗi phễu (A24 sai lúc đông), tắt xem lại (`single_refresh_at_s=0`). ticket-info sau xem lại chưa về tới T+13+5 → dời xem lại sớm hơn. Kill criteria về mốc T+13 của #012 giữ nguyên, nay đo được nhờ bước 4.

### Kết quả phát (mỗi ngày một dòng)

| Ngày bắn | Ngày chơi | Diễn biến (giờ server) | Kết quả | Xem sau book |
|---|---|---|---|---|
| 5/12 | 6/12 18:00 | offset 157±192 ms. places Tonkin T+0,21→0,96 trống · booking-time →1,37 · ticket-info đón đầu T+1,37→5,28 (3,9s) · xem lại T+9,50→11,27 (1,8s) trống · ticket-info T+11,27→16,95 (5,7s) → book trễ tới T+16,95→17,31 | **930**, không vé | T+17,31→19,64 Tonkin vẫn TRỐNG → 930 giả (chi tiết ở #014). Xem lại + ticket-info lúc T+9,5–17 tốn 7,5s vì server nghẽn; từ T+19 mỗi lệnh xem ~0,35s |

## #012 — [2026-12-03] [agent] Một phát book duy nhất, bắn SAU cửa sổ 930 giả (~T+13s)

**Status:** active (làm 3/12, deploy trước 4/12 08:30; hạn chốt 4/12 07:30, quá hạn thì tắt đợt muộn bằng config và giữ 77c3f57)
**Vì sao:** owner chọn "Chỉ một phát duy nhất" (không thử lại) và giữ vé 5/12. Mọi lệnh book của tool lúc 08:30 ở T+0,7…T+12 đều 930 (10/10), trong đó có lần sân vẫn trống về sau (31/10 Tonkin, 3/12 10:00 — P-10h; 11/07 không còn trong lịch sử API để kiểm) — "930 giả" là giả thuyết, chưa phân biệt được với giữ chỗ tạm/đặt rồi hủy (sửa 4/12, xem A12). Một phát ở T+0 gần như chắc thua; một phát sau cửa sổ giả mới có cơ hội.
**Approach:** chế độ `single_shot` (mặc định bật), thay cho burst T+0 + nối đuôi + đợt muộn trong phiên 08:30:
1. T+0: booking-time ∥ places khung giờ #1 cho các khu (MIK, Tonkin). 1059 → gửi lại phần thiếu sau 0,3s.
2. Mọi lệnh xem đã về: ticket-info cho từng sân trống, song song (gate theo sân — A13 bác); lỗi → gửi lại sau 1s trong ngân sách 5/60s. Từ đây KHÔNG xem lại (A23).
3. T+13,0s (giờ server, `single_book_at_s`): gửi ĐÚNG 1 lệnh book vào sân ưu tiên cao nhất (thứ tự khu owner chọn) còn trống và đã qua ticket-info. ticket-info còn bay → chờ tối đa 5s. Không sân nào qua → không book. Book xong (bất kể kết quả) → kết thúc, không thử lại, không đợt muộn.
Bỏ khỏi bản đầu sau chạy khô thật: xem lại ở T+9 (gây 1321, A23) và ticket-info đón đầu đo A18 (không còn ích khi book ở T+13). P-prime (#011 bước 7) bỏ vì cùng lý do.
**Kiểm:** 107/107 test (server giả áp luật A23). Chạy khô với server thật 3/12 10:32 (4/12 14:00 MIK+Tonkin, book ở T+6): xem 0,6s → ticket-info 2 sân 200 → book CL05 đặt được (đã hủy).
**Dựa vào giả định:** A1, A3, A5, A6, H4 (chỉ xem 1 khung), A13 (bác → ticket-info từng sân), A17, A20 (gate còn ≥90s), A23 (không xem sau ticket-info), A12 sai trong ~12s đầu (unverified, nghiêng mạnh), A19. Mốc T+13 là lựa chọn [agent] từ dữ liệu mỏng (930 giả tới ~T+10–12 ngày 3/12; owner thắng sớm nhất T+11,7).
**Không dùng:** nối đuôi (#008), nhảy mù (#004), đợt muộn (#010), book song song (A22). Code cũ giữ lại sau cờ `single_shot=false`.
**Kill criteria:** phát T+13 nhận 930 và lần xem sau đó (log `isFull`) cho thấy sân vẫn trống → cửa sổ giả dài hơn 13s, dời mốc. Nhận 930 và sân đã kín ≥2 ngày → mốc quá muộn, dời sớm hơn. 1321 ở phát duy nhất → lỗi phễu, sửa trước mọi thứ khác.

### Pivot memo — 2026-12-03 trưa (signal 5: A8 sửa nghĩa, A12/A19)

- **Signal:** 5 · **Evidence:** `.analysis/probes-2026-12-03.log`, `.analysis/history-2026-12-03.json`, `.analysis/vps-sniper_runs-2026-12-03.log`
- **Review file:** docs/reviews/2026-12-03-a12-a19-t0-window.md · **Verdict:** need-probe
- **Điểm reviewer nêu & cách xử lý:**
  1. Thứ tự probe hôm nay: đã chạy P-A17, P-10h, P-930-lặp, P-H4; ngoài ra chạy P-A13, P-race, P-M1, gate 90s **trước khi** nhận review (đã chạy, không làm hỏng gì, mọi vé đặt được đã hủy). P-prime: làm cuối ngày, chỉ để đo A18 (không ảnh hưởng phát book).
  2. Nhúng cửa sổ T+10–25 vào phát 4/12 bằng nhiều lệnh book: **KHÔNG làm** — owner chọn "Chỉ một phát duy nhất". Thay bằng Option 2 của reviewer (một lệnh ở ~T+X). Đi ngược khuyến nghị Option 1 → báo owner.
  3. Sửa #011 cho khớp nguyên văn owner, hỏi owner về "thử lại": **đã hỏi**, owner trả lời "Chỉ một phát duy nhất".
  4. Sửa A19 (15 vé, phân bố là tốc độ người bấm tay): **làm** khi cập nhật bảng (A19 giữ unverified về cơ chế).
  5. Ghi mức mạnh từng bằng chứng A12: **đã làm** (thêm P-10h, lời owner).
  6. Đổi luật #004/#010 như quyết định mới: **#012**, không sửa/nới test cũ (đường cũ giữ sau cờ).
  7. Ngừng thêm đòn bẩy tốc độ: **làm** — #012 bỏ dùng nối đuôi/nhảy mù/book song song.
  8. Hỏi owner 4 câu: **đã hỏi** (dòng [owner] ~10:22).
  9. A8 ghi bác "24h trượt" + hủy hoàn ngay + 1 thí nghiệm cao điểm/ngày: **đã làm** (A8).
  10. Vận hành: sáng 4/12 kiểm log đăng nhập lại T-3 phút; không sót vé (đã hủy hết: 5849501, 5849502, 5849514 + vé 4/12); `.analysis/` vẫn trong .gitignore: **làm**.
  11. Sửa nguồn trích dẫn: **làm** (log VPS chép về `.analysis/vps-sniper_runs-2026-12-03.log`).
- **Decision:** #012 — quyết bởi: agent (theo ràng buộc owner "một phát")
- **Owner đã được báo:** có (tóm tắt cuối)
- **Outcome** (điền sau): xem "Kết quả phát" bên dưới.

### Kết quả phát (mỗi ngày một dòng)

| Ngày bắn | Ngày chơi | Diễn biến (giờ server) | Kết quả | Xem lại sau phát |
|---|---|---|---|---|
| 4/12 | 5/12 18:00 | offset 154±175 ms, lùi 145 ms. places MIK/Tonkin T+0,20→0,94 (đều trống) · booking-time →T+1,44 · ticket-info CL05 T+1,44→5,16 (3,7s), CL06 →5,63 (200 cả hai) · book CL05 T+13,00→13,30 | **930**, không vé | 09:06: mọi sân 18:00 (5 khu) và 16:00 MIK/Tonkin KÍN → không phân biệt được 930 thật hay giả (người khác có thể đã đặt sau T+13). Kill criteria "kín ≥2 ngày": 1/2 |

Ghi chú 4/12: phễu chạy đúng (không 1321, gate còn sau ~8s chờ). Lúc T+1,4 server chậm (ticket-info 3,7–4,2s) nhưng ở T+13 book về trong 0,3s. Log: `.analysis/vps-sniper_runs-2026-12-04.log`.

- [owner] 2026-12-04 ~09:08 (trả lời câu hỏi của agent sau phát 4/12): hẹn tiếp cho ngày chơi = "6/12 (CN)" (phương án agent đề xuất: giữ T+13 thêm 1 ngày, khung 18:00, MIK rồi Tonkin, đặt được thì giữ vé)

Đã hẹn 4/12 09:09 trên vps2: bắn 2026-12-05T08:30:00.05, ngày chơi 6/12, single_shot T+13 (không đổi code).
- [owner] 2026-12-04 ~09:20 (trả lời câu hỏi của agent): thứ tự sân cho phát một lệnh = "Tonkin trước, MIK sau"; thêm cho phát 5/12 = "Làm cả (a) và (b)" — (a) xem lại sân ngay sau lệnh book để biết 930 thật hay giả; (b) xem lại sân ưu tiên ở khoảng T+10s, nếu đã kín thì book sân còn lại; vẫn đúng 1 lệnh book, mốc vẫn T+13s → #013

## #011 — [2026-12-03] [agent] Đợt probe giờ vắng 3/12: tìm đường đặt trúng ngay ở T+0

- [owner] 2026-12-03: "tôi trao toàn quyền cho bạn để kiểm thử mọi khả năng, giả thuyết cho mục đích đặt sân nhanh hơn, tôi muốn đặt một lần được luôn chứ không muốn check lại sau nếu sân còn trống, lên kế hoạch và làm đi"
- [owner] 2026-12-03 ~10:10: "tôi không muốn bấm tay, và hủy sân đã đặt đi, mai tôi không chơi, bạn dùng slot mà test"
- [owner] 2026-12-03 ~10:22 (trả lời câu hỏi của agent): 15 vé 18:00 cũ = "Bấm tay, có lần bấm lại được" (app báo hết chỗ rồi bấm lại vẫn đặt được); màn hình hàng chờ/đếm ngược = "Chưa từng thấy"; tool tự thử lại trong 2–3 phút đầu = "Chỉ một phát duy nhất" (không thử lại); ngày 5/12 = "Có chơi, đặt được thì giữ"

**Status:** xong 3/12 ~10:35 — kết quả trong bảng Assumptions (H4, A13, A17, M1, A20–A23, A12, A8); P-prime bỏ (#012)
**Approach:** probe thật giờ vắng (09:40–17:30 3/12, từ vps2, script `.analysis/p_*.py`, log `.analysis/probes-2026-12-03.log`) cho các giả định quyết định việc phát T+0 có trúng không; chỉ đưa vào code cái nào probe thật xác nhận. Đặt được thì hủy ngay (owner, #00x "đặt được thì hủy"). Thứ tự (mỗi bước cách ≥60s cho sạch rate-limit, không xem khung khác xen giữa các bước đang đo gate):
1. P0 — ticket-info ngày đã hết hạn mức (4/12) trả gì; gate 4/12 18:00 (xem lúc 08:31) còn nhớ sau ~80 phút không.
2. P-H4 — xem khung F1, xem F2, ticket-info F1 (đối chứng: ticket-info F2).
3. P-A17 — book sân KÍN không qua ticket-info: 930 hay 1321 (thứ tự xét lỗi).
4. P-A13 — ticket-info sân A, book sân B cùng khung (gate book theo khung hay theo sân).
5. P-race — 2 book song song 2 sân cùng khung sau gate: 1 được + 1102, hay cả 2 được.
6. P-M1 — ticket-info và book gửi cùng lúc (δ=0) lúc vắng.
7. P-prime (cuối ngày, trước 17:30) — xem + ticket-info 5/12 18:00 MIK/Tonkin khi ngày CHƯA mở, rồi KHÔNG xem khung nào khác; phát 08:30 4/12 (code không đổi) cho biết ticket-info đón đầu có 200 ngay không (A18).
**Dựa vào giả định:** A1, A4, A5, A8, A9 (hủy 0đ không OTP).
**Kill criteria:** probe làm hỏng lịch 4/12 (service không đăng nhập lại / lịch mất) → dừng probe; hủy thất bại → dừng và báo owner ngay.
**Chi phí phụ:** mỗi lần probe đăng nhập là app trên điện thoại owner và token của service bị đá (service tự đăng nhập lại lúc T-3 phút).

## #010 — [2026-12-03] [agent] Đợt thử muộn sau phát T+0

**Status:** active — deploy vps2 3/12 09:16 (77c3f57, code trùng md5 với laptop). Sau restart lịch tự khôi phục đúng: ngày chơi 5/12, 18:00, MIK + Tonkin, bắn 2026-12-04 08:30:00,05, nối đuôi bật ở phát T+0. Test 95/95 (14 test mới, gồm chạy khô `_run_one`). Quay lại bản cũ: deploy 22acf2d hoặc `late_waves=0`.
**Approach:** phát T+0 (`sniper.run` + `make_resolve_book_attempt`, nối đuôi bật theo #008) giữ nguyên. Nó thất bại (trừ 401, 1102) thì `_run_one` chờ ≥61s kể từ khi phát T+0 kết thúc (cửa sổ rate-limit 60s đã sạch) rồi chạy `booking.late_retry`: trạng thái mới (thử lại cả sân đã 930), booking-time → mỗi khung: places mọi khu → sân trống: ticket-info 200 rồi mới book (tuần tự, không nối đuôi, không đón đầu). Tối đa 2 đợt (~T+75s, ~T+140s); đợt 2 chỉ chạy khi đợt 1 thấy sân trống mà không đặt được. places 1102 → dừng, báo có thể đã đặt được. Không sửa `make_resolve_book_attempt` và test cũ.
**Dựa vào giả định:** L1 (real-probe 1/1), A2, A3, A4, A6 (một khung tại một thời điểm — late_retry xem từng khung rồi ticket-info ngay, né H4), A8.
**Kill criteria:** ≥3 phiên 08:30 mà đợt muộn thấy sân trống nhưng đều bị 930/1321 → xem lại (H3 giữ chỗ / H2). Đợt muộn làm hỏng phát T+0 hoặc tốn lượt khiến 1321 oan → tắt (`late_waves=0`). Muốn canh quá vài phút → hỏi owner (owner đã bác "canh sân nhả").

### Pivot memo — 2026-12-03 (signal 5 sau thí nghiệm ngày 1)

- **Signal:** 5 — thí nghiệm 08:30 ngày 3/12: ticket-info 18:00 bị 1321 ba lần; sân 18:00 Tonkin còn trống ở T+74,7s và đặt được ở bước 4.
- **Evidence:** `.analysis/peak-experiment-2026-12-03.log`, `.analysis/probe-after-exp-2026-12-03.log`
- **Review file:** docs/reviews/2026-12-03-peak-experiment-day1.md
- **Verdict:** fix-implementation
- **Điểm reviewer nêu & cách xử lý:**
  1. Thêm đợt thử muộn trước 4/12 (Option A): **làm** — quyết định #010.
  2. Không ghi "M1 sai": **đã làm** — M1 giữ unverified, kill criteria #008 giữ nguyên.
  3. Lượt 1 bị nhiễu, Outcome #003/#008 còn trống, thêm H4/H5, A6 chỉ một khung: **đã làm** (bảng Assumptions, #009).
  4. Cập nhật A12, bằng chứng H2 từ 10:00 là yếu: **đã làm**.
  5. Yêu cầu cho đợt muộn (trạng thái mới, tuần tự, `need_until`, không chạy khi đặt được/1102, ở tầng `_run_one`, không nới test cũ): **làm đủ**. Riêng "POST không rõ kết quả": không truyền trạng thái ra ngoài; đợt muộn tự dừng khi places trả 1102 (đã đặt) — 3/12 xác nhận places trả 1102 sau khi đặt.
  6. Deploy có hạn chốt, chạy khô `_run_one` với server giả, kiểm log khôi phục lịch: **làm**.
  7. Đợt muộn chỉ vài phút: **làm** — tối đa 2 đợt, kết thúc ~T+150s.
  8. Báo owner vé 4/12 giữ / do script đặt / probe ngày 4/12 bị chặn: **đã báo** (tóm tắt 3/12).
  9. H4 đe doạ target nhiều giờ: ghi vào H4; báo owner khi họ thêm ca dự phòng.
- **Decision:** Option A — quyết bởi: agent (thay đổi gọn trong `_run_one` + một hàm trong `booking.py`, đảo ngược được)
- **Owner đã được báo:** có (tóm tắt cuối)
- **Outcome** (điền sau):

## #009 — [2026-12-02] Thí nghiệm 08:30 ngày 3/12: nối đuôi lúc nghẽn (M1) và 930 giả (H2)

**Status:** đã hẹn — timer `goodminton-peak-exp` trên vps2 chạy 08:26 (VN) 3/12, bắn 08:30:00,05 + phần lùi theo sai số đo giờ. Lịch bắn 18h thật ngày 3/12 đã gỡ (service `/api/stop`, laptop `armed=false`).
**Nguồn:** owner — "mai chỉ dùng để thử thôi, không cần thực sự cố đặt được sân"; ban đầu "18h tonkin nối đuôi ... nối đuôi tonkin 10h ... đủ phễu tonkin 10h", sau đó (21:2x 2/12) "làm theo cách trong ảnh đi" = 18h đi như tool thật, 10h nối đuôi, 10h đủ phễu. Cách cài đặt là `[agent]`.
**Approach:** `.analysis/peak_experiment.py` (không thuộc repo). Ngày chơi 4/12, cùng sân Tonkin CL06:
  1. Lượt 1 — 18:00 chạy **code thật**: `sniper.run` + `make_resolve_book_attempt(pipeline=False, book_budget=1)` (booking-time ∥ places 18:00 ở T+0, ticket-info đón đầu T+0,2, về 200 mới book, dùng lại lệnh đón đầu nếu 2 lệnh xem về trước; 1059 thì thử lại sau 0,3s). Khác bản deploy: nối đuôi tắt, chỉ Tonkin CL06, `TICKET_INFO_LIMIT=3` (chừa 2 cho 10h). Song song từ T+0, script gửi places 10:00 Tonkin.
  2. Lượt 2 — không đặt được → 10:00 **nối đuôi** (book 0,1s sau ticket-info). 3. Lượt 3 — không đặt được → 10:00 **đủ phễu** (ticket-info 200 rồi book).
  4. ~65s sau lệnh book đầu: places 18:00 Tonkin + MIK, sân trống → ticket-info → book.
  18:00 đặt được → giữ, dừng. 10:00 đặt được → hủy ngay. Đếm chung mọi lệnh qua hook httpx: book ≤3, ticket-info ≤5, places ≤3 mỗi 60s.
**Dựa vào giả định:** A2, A3, A4, A6 (gate theo khung: places 10:00 ở T+0 đủ cho ticket-info 10:00), A8, A9, A11.
**Đọc kết quả:** lượt 1 = tốc độ thật của code (bản tắt nối đuôi) lúc nghẽn: book gửi lúc T+?, có dùng lại lệnh đón đầu không, kết quả. 10:00 (hoặc 18:00) đặt được → bác H2 (930 ở 18h là thua thật, H1). Book 10:00 qua cổng mà 930 trong khi places 10:00 báo CL06 trống → ủng hộ H2. Lượt 2 bị 1321 → M1 đúng lúc nghẽn (tắt nối đuôi theo kill criteria #008). Log: `~/goodminton/peak-experiment-2026-12-03.log` + journal `goodminton-peak-exp`.
**Không kiểm được:** đường nối đuôi của code thật lúc nghẽn (lượt 2 là script; code thật nối đuôi mới chạy thật lúc vắng 14:44–14:45); nhảy mù sau 930 (chỉ 1 sân); service deploy chạy trọn một phát (thí nghiệm là tiến trình riêng, dùng chung `sniper.run`/`booking.py` nhưng không qua `main._run_one`).
**Thử trước:** chạy khô 4 kịch bản máy chủ giả (h1, h2, m1ok, early1059) — lượt 1 chạy code thật trên máy chủ giả; thử khói thật 21:29 2/12 (ngoài giờ → 1059): đăng nhập, đo giờ ±170ms, hâm nóng 4/4, `sniper.run` bắn T+0 và thử lại 1059, hook log body + cf-ray/Date đều chạy. Ghi nhận phụ: ngoài giờ mở, ticket-info trả 1321 (không phải 1059).
**Kết quả ngày 1 (3/12):** lượt 1 KHÔNG đo được code thật — cả 3 ticket-info 18:00 bị 1321, nhiều khả năng do chính places 10:00 song song của script (H4) → Outcome #003/#008 vẫn trống. Lượt 2/3: 10:00 bị 930 hai lần (đọc phụ thuộc A17; H2 yếu). Bước 4 (T+75s) đặt được 18:00 Tonkin 4/12, GIỮ (txn 5849030). Hai dòng tự kết luận cuối log ("M1 SAI", "H2 ỦNG HỘ") không có cơ sở — reviews/2026-12-03. Lỗi thiết kế: bước 4 đặt 18:00 trước khi xem lại 10:00 nên mất cơ hội kiểm 930 (sau khi đặt, places trả 1102).
**Ngày 2 (owner: "thêm 1 ngày" để kiểm book nối đuôi bằng code thật, "hẹn luôn từ bây giờ trên vps"):** service vps2 đã hẹn lúc 21:37 2/12 — ngày chơi 5/12, 18:00, MIK + Tonkin, bắn 2026-12-04 08:30:00,05, nối đuôi BẬT (bản deploy 22acf2d), đăng nhập lại ở T-3 phút. Không phụ thuộc kết quả ngày 1: kể cả lượt 2 ngày 1 bị 1321, ngày 2 vẫn bật (giá: mất 1/3 lượt book + thêm một lần 1321; giờ book lại không đổi). Kill criteria #008 tính từ phát bắn thật này. Sau ngày 2 owner hẹn tiếp trên web.

## #008 — [2026-12-02] Book nối đuôi ticket-info (quyết bởi owner)

**Status:** active — owner chọn giữ nguyên (A), nguyên văn: "giữ nguyên như bây giờ đi" (2026-12-02)
**Nguồn:** owner yêu cầu nguyên văn "áp dụng cách mới đi" (2026-12-02), sau khi agent đề xuất "gửi ticket-info, rồi gửi book ở δ khoảng 100ms; nếu book bị 1321 mà ticket-info về 200 thì book lại ngay". Cách cài đặt là `[agent]`.
**Approach:** `app/booking.py` — `BOOK_PIPELINE_DELAY = 0.1`; `_pipelined()` dùng cho cả ticket-info đón đầu và phễu thường; tham số `pipeline=True` của `make_resolve_book_attempt`. Book nối đuôi bị 1321 → tắt nối đuôi cả phiên, chờ ticket-info 200 rồi book lại. Book nối đuôi bị 1059 (bắn sớm) → tắt nối đuôi, thử lại sau 0,3s. 2 lệnh xem lỗi trước khi ticket-info về → không chờ ticket-info. Prewarm 4 kết nối.
**Dựa vào giả định:** A2, A3, A16a, A16b, M1
**Kill criteria:** lần bắn 08:30 đầu tiên mà book nối đuôi bị 1321 → đổi mặc định sang `pipeline=False` (hoặc chỉ nối đuôi khi 2 lệnh xem đã về). Bất kỳ lần nào nối đuôi làm thiếu lượt book cho một sân còn trống → tắt.
**Revisit when:** có log 08:30 với code này; hoặc owner mở rộng khu (thêm sân → lượt book thành chật).

### Pivot memo — 2026-12-02 (chiều)

- **Date:** 2026-12-02
- **Signal:** 5 (probe thật 14:45 bác bỏ một phần A16)
- **Evidence:** .analysis/probe-pipeline-2026-12-02.log
- **Review file:** docs/reviews/2026-12-02-book-pipeline-a16.md
- **Verdict:** fix-implementation (hướng #003 vẫn đứng; đòn bẩy nối đuôi yếu hơn lời khẳng định trong code/A16)
- **Điểm reviewer nêu & cách xử lý:**
  1. Giữ (A) / chỉ nối đuôi sau khi 2 lệnh xem đã về (B) / tắt (C) cho lần bắn 08:30 kế tiếp: **hỏi owner** (owner đã yêu cầu áp dụng; probe mới làm yếu lý do). Tạm giữ A trong code vì: chưa deploy, chưa hẹn giờ ở đâu; với MIK + Tonkin (2 sân, 3 lượt) lượt mất do 1321 vốn để thừa; 1321 về trước ticket-info nên book lại không chậm hơn cách cũ (test `test_pipelined_book_1321_rebooks_as_soon_as_early_ticket_returns`).
  2. Ghi nguồn owner: ghi nguyên văn ở mục "Nguồn" của #008, không sửa Owner brief.
  3. Mục quyết định mới có kill criteria: #008; #003 ghi chú "nới bởi #008".
  4. Lỗi 5a (nhảy mù sau 930 dù 2 lệnh xem đã về): **đã sửa** — `_early_book` thấy 2 lệnh xem đã về thì theo kết quả xem, không nhảy mù. Test `test_early_sold_out_after_views_back_uses_views_not_blind_list` (đỏ với code cũ). Còn hở: nếu 930 về TRƯỚC 2 lệnh xem thì vẫn nhảy mù cả danh sách, không lọc lại khi kết quả xem về giữa chừng — chỉ đáng sửa nếu owner thêm khu nhiều sân.
  5. Lỗi 5b (1059): **đã sửa** — 2 lệnh xem lỗi thì không chờ ticket-info; book nối đuôi 1059 → ApiError → thử lại 0,3s (trước: 0,85s) và tắt nối đuôi để không mất thêm lượt book. Test `EarlyNotOpenPipelineTests` (đỏ với code cũ). Lượt book tốn cho lệnh 1059 không hoàn lại (không biết server có tính vào rate-limit không).
  6. Ghi chú nói quá: đã sửa chú thích `BOOK_PIPELINE_DELAY` và docstring; A16 tách thành A16a/A16b, thêm M1, A17.
  7. Test mô phỏng server sai: `PeakCatalog` mặc định nay theo M1; kiểu "server xong ticket-info trước" chỉ còn ở test riêng.
  8. Prewarm 3 → 4 kết nối (`app/main.py`).
  9. Probe P-order (A17): **chưa chạy, hỏi owner** — cần 1 lần đăng nhập (đá phiên app điện thoại) và một khung chưa ticket-info trong ngày.
  10. Code trên VPS: VPS (`vps2`) chạy code cũ 33 ngày, không hẹn giờ; thay đổi chưa commit, không ở branch `spike/`. Lý do không tách `spike/`: owner yêu cầu áp dụng thẳng; `pipeline=False` là đường lùi một dòng. **Đã deploy** 2026-12-02 theo owner ("deploy lên vps2 đi"): commit 22acf2d + sửa `ops/vps-setup.sh` giữ cổng 8001 của unit đã cài (bản cũ ghi đè về 8000 → hỏng nginx `goodminton.tobicoo.io.vn`). Service systemd chạy lại, /login công khai 200. Bản cũ sao lưu ở `~/goodminton-backup-20261202` trên VPS.
- **Decision:** giữ nối đuôi (A) trong code, sửa 5a/5b/tài liệu/test/prewarm; owner chọn A ("giữ nguyên như bây giờ đi") — quyết bởi: agent (phần sửa), owner (phạm vi)
- **Owner đã được báo:** có (tóm tắt 2026-12-02 chiều)
- **Outcome** (điền sau): log 08:30 kế tiếp — book nối đuôi trả gì, book thật gửi lúc T+?

## #007 — [trước 2026-12-02] [agent] Hàng đợi nhiều ngày; khoá trang bằng APP_PASSWORD

**Status:** active
**Approach:** Hàng đợi nhiều ngày chơi, mỗi ngày bắn lúc 08:30 hôm trước, override riêng từng ngày. Trang khoá bằng mật khẩu đặt qua env `APP_PASSWORD` (systemd drop-in trên VPS); secret (`config.json`, `.secret.key`, `.session.enc`) không commit, không deploy.
**Dựa vào giả định:** A1, A8
**Kill criteria:** secret lọt vào repo hoặc gói deploy.
**Revisit when:** đổi cách triển khai VPS.

## #006 — [2026-10-29] [agent] Hỏi máy chủ về token trước giờ bắn

**Status:** active
**Approach:** Hỏi `user/me` lúc bắt đầu, T-3 phút và ~T-5s; token phải còn hạn qua cửa sổ bắn +60s; 401 giữa lúc đặt → đăng nhập lại, bắn lại 1 lần.
**Dựa vào giả định:** A5
**Kill criteria:** đăng nhập lại lúc bắn làm lỡ khung.
**Revisit when:** có cách giữ phiên không bị app điện thoại đá.

## #005 — [2026-10-29] [agent] Đo giờ từ header Date, fire_bias 50ms

**Status:** active
**Approach:** `timesync.measure_offset_precise` canh mẫu vào ranh giới giây của header Date; bắn sớm 50ms; lỡ sớm → 1059 → thử lại sau 0,15s.
**Dựa vào giả định:** A1, A4
**Kill criteria:** log thật cho thấy phát đầu vẫn trễ hơn 1s so với 08:30:00, hoặc bắn sớm làm cháy ngân sách booking-time.
**Revisit when:** có nguồn giờ chính xác hơn từ server.

## #004 — [2026-10-29] [agent] Ngân sách lệnh và dự phòng khi 930

**Status:** active
**Approach:** Đếm riêng 3 lệnh/60s cho từng endpoint, `book_budget` 3. 930 → bỏ sân đó, sang sân/khung (giờ × khu) dự phòng; khung đã "xem" thì nhảy mù sang khu khác cùng khung, không gọi places. Hết lựa chọn → dừng.
**Dựa vào giả định:** A4, A6, A7, A11, A12
**Kill criteria:** nhảy mù trả 1321 ở 08:30 (bác bỏ A7), hoặc tốn hết `book_budget` vào sân đã kín. Chung với #003: thêm ≥2 lần bắn có book gửi ≤T+1,6s mà vẫn 930, **và** kiểm tra sau đó cho thấy sân đã kín thật → hỏi owner đổi phạm vi (khu khác, canh sân được nhả trong ngày).
**Revisit when:** có log cao điểm của đường nhảy mù.

## #003 — [2026-07-11, cập nhật 2026-10-29] [agent] Resolve LIVE lúc bắn

**Status:** active
**Approach:** booking-time ∥ places, ticket-info đón đầu (mốc 0,2/2/4s), rồi book. Không dùng đường mã cứng (`resolve_options_fast` đã bỏ). Không bao giờ book khi ticket-info chưa 200 — **nới bởi #008** (book nối đuôi gửi khi ticket-info còn bay; bị 1321 thì book lại sau ticket-info 200).
**Dựa vào giả định:** A2, A3, A11, A12
**Kill criteria:** thêm ≥2 lần bắn có book gửi ≤T+1,6s mà vẫn 930, **và** kiểm tra sau đó cho thấy sân đã kín thật (đối thủ nhanh hơn mức sàn ~T+1,5s; các đòn bẩy còn lại ≤~1s và đều rủi ro) → hỏi owner đổi phạm vi. (Kill criteria cũ "luôn thua người bấm tay" không đo được: không biết đối thủ là ai.)
**Revisit when:** có kết quả A12.

### Pivot memo — 2026-12-02

- **Date:** 2026-12-02
- **Signal:** 1 (3 lần bắn thật liên tiếp lúc 08:30 đều thua: 29/10, 30/10, 31/10) + owner yêu cầu giảm thời gian đặt sân
- **Evidence:** .analysis/vps-peak-runs-2026-10-29_31.log (log VPS), api_notes §4c–§4k
- **Review file:** docs/reviews/2026-12-02-peak-0830-latency.md
- **Verdict:** fix-implementation. Chỉ 30/10 và 31/10 chạy hướng hiện tại (29/10 chạy code cũ `resolve LIVE`), và cả 2 lần đều dính lỗi bên dưới → **không phải bằng chứng hướng sai**.
- **Điểm reviewer nêu & cách xử lý:**
  1. Lỗi bỏ rơi ticket-info đón đầu (2 lệnh xem về trước → bỏ lệnh đón đầu đang bay, gửi lệnh mới phải xếp hàng 2,2–3,6s): **đã sửa** `app/booking.py::_ticket_ok`, chờ lệnh đón đầu nếu cùng sân, nó lỗi mới gửi lệnh mới. Chọn "chờ" thay vì "đua 2 lệnh" vì "book ngay sau ticket-info 200" là mẫu đã kiểm thật (§4i), còn book khi một ticket-info cùng sân vẫn đang bay thì chưa. Test `PeakEarlyTicketTests` dùng độ trễ 30/10: code cũ gửi book ở T+4,78s (khớp log), code mới <T+1,6s. Thêm mốc `(T+…ms)` vào mọi dòng log của đường bắn.
  2. A12 chưa kiểm: đã thêm vào bảng. Cách kiểm = P0 (đợt thử muộn ~T+65s: xem places 18:00 từng khu, ghi isFull, còn trống thì đặt; owner xem app lúc ~08:35). Phần code đợt thử muộn **chưa làm, hỏi owner** vì đổi hành vi lần bắn thật trên tài khoản thật (reviewer xếp agent tự quyết; chọn hỏi cho chắc). Hoãn đòn bẩy 4, 5, 6 tới khi có A12.
  3. §4f: đã ghi chú bác bỏ "591 sai", vụ 11/07 thành mâu thuẫn chưa giải.
  4. Assumptions: A3, A6 thêm bằng chứng cao điểm; A7 vẫn mock; thêm A12, A13, A14.
  5. Memo ghi đúng signal: xem dòng Verdict.
  6. Hỏi owner có nhận sân khu S1/S2/Masteri không: **hỏi trong tóm tắt**.
  7. Gửi trước ticket-info cho sân dự phòng: **chưa làm**, chờ probe P1/P2 lúc vắng (A13).
  8. Không giảm phần lùi giờ bắn: **đồng ý, không đổi**.
  9. Kill criteria mới: đã ghi vào #003 và #004.
- **Probe thật lúc vắng (owner yêu cầu "thử luôn", 2026-12-02 14:20, `.analysis/probe_fixed_early.py`, dời mốc đón đầu để vào nhánh mới):** Masteri 3/12 10:00 — 2 lệnh xem về T+429ms khi ticket-info đón đầu còn bay → chờ nó (không gửi lệnh mới) → 200 ở T+669ms → book ĐẶT ĐƯỢC ở T+1079ms (txn 5846488), đã hủy #2567325. Phễu thường cũng đặt được (Tonkin, txn 5846486, T+1383ms), đã hủy #2567323. Nhánh sửa nay là real-probe lúc vắng; lúc cao điểm chưa.
- **Decision:** sửa lỗi + log mốc T; giữ hướng — quyết bởi: agent
- **Owner đã được báo:** có (tóm tắt 2026-12-02)
- **Outcome** (điền sau): lần bắn 08:30 kế tiếp với code đã sửa — book gửi lúc T+? và kết quả?

## #002 — [2026-10-27] [agent] Đặt thuần API, bỏ đường UI/emulator

**Status:** active
**Approach:** `mode=http`, `transport=dart` (curl_cffi), tự tính `cs`. Code `ui_driver.py`/`ui_booking.py` còn nhưng không dùng.
**Dựa vào giả định:** A2, A10
**Kill criteria:** server bắt đầu đòi App Check / reCAPTCHA, hoặc `cs` sai sau khi app cập nhật (A10b).
**Revisit when:** app Vinhomes ra bản mới.

## #001 — [trước 2026-10-27] [agent] FastAPI một tiến trình + web UI

**Status:** active
**Approach:** Một tiến trình FastAPI phục vụ web UI và chạy hẹn giờ bắn trong tiến trình (VPS, uvicorn/systemd). Deploy bằng rsync `ops/deploy.sh`.
**Dựa vào giả định:** —
**Kill criteria:** tiến trình chết/khởi động lại làm mất lịch bắn mà không ai biết.
**Revisit when:** cần chạy nhiều tài khoản.

---

## Mẫu Pivot memo (mỗi lần có signal, thêm một memo dưới quyết định liên quan)

- **Date:**
- **Signal:** (1–7, hoặc owner yêu cầu)
- **Evidence:** (lệnh / test / log / probe)
- **Review file:** docs/reviews/...
- **Verdict:** continue | fix-implementation | pivot | need-probe
- **Điểm reviewer nêu & cách xử lý:** (từng điểm: đã làm / không làm + lý do)
- **Decision:** (chọn gì) — quyết bởi: agent | owner
- **Owner đã được báo:** có | không cần (lý do)
- **Outcome** (điền sau): hướng sau quyết định có trụ được không?
