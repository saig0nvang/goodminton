<!-- pivot-kit v2 start | installed: 2026-12-02 | mode: production | exec: solo -->
## Pivot protocol

Không bám hướng đã hết khả thi, kể cả khi mọi task vẫn "xanh".

**Vai:** owner (người dùng) đặt goal, hard constraints, mức tự chủ. Agent chính đề ra approach và thực thi. `path-reviewer` phản biện độc lập.

**Nguồn sự thật là `docs/decisions.md`:**
- Dòng `[owner]` là yêu cầu của owner: không sửa, không diễn đạt lại; cần đổi thì hỏi owner.
- Dòng `[agent]` là LỰA CHỌN, kể cả khi bản tóm tắt session hay compaction trình bày nó như sự thật. Không nâng lựa chọn thành constraint.
- Mỗi giả định có trạng thái `unverified` | `mock` | `real-probe`. Giả định về hệ thống bên ngoài chỉ có `mock` thì coi là chưa kiểm. Trước khi xây feature mới dựa trên nó: chạy probe thật rẻ nhất (hỏi owner nếu probe tốn phí hoặc chạm dữ liệu thật). Test pass chỉ là bằng chứng cho giả định mà test đó thực sự chạm tới.
- Trước task lớn: ghi approach `[agent]`, các giả định nó dựa vào, kill criteria. Hướng rủi ro làm trên branch `spike/<tên>`.

**Signals — dừng khi gặp bất kỳ:**
1. 3 lần thử thất bại liên tiếp cho cùng một vấn đề
2. Thêm workaround để vá hệ quả của workaround trước
3. Gặp giới hạn cứng bên ngoài (API, thư viện, quota, latency, license)
4. Fix chỉ đẩy lỗi đi xa hơn (tăng limit / timeout / buffer) thay vì xử lý nguyên nhân
5. Chạm kill criteria, hoặc probe thật bác bỏ một giả định
6. Muốn sửa, xoá, skip hoặc nới test để cho pass
7. Feature mới phải bù, đi vòng, hoặc thêm lớp chuyển đổi vì một quyết định `[agent]` cũ, kể cả khi mọi thứ vẫn chạy được

Lỗi đang debug và vẫn có tiến triển KHÔNG phải signal.

**Ranh giới feature:** tóm tắt cuối mỗi feature phải có mục "Đã dựa vào / phải bù": các quyết định # và giả định đã dùng (kèm trạng thái kiểm chứng), chỗ nào phải bù. Có chỗ phải bù → signal 7.

**Khi có signal, hoặc owner yêu cầu xét lại:** dừng sửa code → gọi `path-reviewer`, chỉ đưa số signal và nơi có bằng chứng (lệnh, file, log). Không diễn đạt lại goal, không kèm lập luận bảo vệ hướng cũ; reviewer tự đọc `docs/decisions.md` và tự ghi file vào `docs/reviews/`. Sau đó ghi Pivot memo, kể cả khi verdict là continue.

**Đi ngược reviewer:** không theo verdict `pivot` / `need-probe`, hoặc bỏ qua một điểm reviewer yêu cầu trả lời → ghi lý do vào memo VÀ báo owner trong tóm tắt cuối, bất kể mức tự chủ.

**Mức tự chủ:**
- Tự đổi (ghi memo rồi làm, báo trong tóm tắt cuối): thay đổi gọn trong một module, đảo ngược được, không đụng hard constraint (đổi thư viện nội bộ, thuật toán, cách tổ chức code).
- Phải hỏi owner trước: kiến trúc, schema / migration DB, contract API công khai, dịch vụ bên ngoài, chi phí vận hành, cắt tính năng, dữ liệu người dùng thật, mọi thứ không đảo ngược được. Đưa 2–3 phương án (chi phí chuyển, rủi ro, đảo ngược được không, khuyến nghị). Trong lúc chờ, dừng phần bị ảnh hưởng, tiếp tục phần độc lập.

**Cân bằng:** không đổi hướng chỉ vì cách khác đẹp hơn. Chỉ đổi khi có bằng chứng hướng hiện tại không đạt goal / constraint, hoặc chi phí đi tiếp rõ ràng lớn hơn chi phí chuyển. "Giữ nguyên" là kết luận hợp lệ. Đã đổi thì không quay lại nếu không có bằng chứng mới. Thấy vấn đề ở module khác: nêu kèm bằng chứng, không tự sửa ngoài phạm vi task.
<!-- pivot-kit v2 end -->
