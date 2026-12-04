-- Q01
-- Độ chính xác: đơn vị là cặp (order_id, source_seq), đối chứng với sổ thanh toán (ledger).
-- Vi phạm khi ledger không có dòng cùng khóa (l.order_id IS NULL) hoặc số tiền khác ledger.
-- IS DISTINCT FROM coi NULL là "khác", nên số tiền rỗng/sai kiểu cũng bị bắt.
SELECT DISTINCT e.unit_id FROM scope e
LEFT JOIN ledger l USING (order_id, source_seq)
WHERE l.order_id IS NULL
   OR e.amount_vnd IS DISTINCT FROM l.amount_vnd
-- Q02
-- Tính nhất quán: đơn vị là cặp (order_id, cutoff_utc), đối chứng với ảnh chụp trạng thái.
-- Vi phạm khi snapshot không có dòng cùng khóa hoặc trạng thái khác snapshot.
SELECT DISTINCT e.unit_id FROM scope e
LEFT JOIN status_snapshot s USING (order_id, cutoff_utc)
WHERE s.order_id IS NULL
   OR e.status IS DISTINCT FROM s.status
-- Q03
-- Tính đầy đủ: đơn vị là lần nhận. Vi phạm khi customer_id NULL hoặc chỉ gồm ký tự trắng
-- (dấu cách, tab, xuống dòng). Dùng regex \s* vì trim() mặc định chỉ bỏ dấu cách.
SELECT DISTINCT unit_id FROM scope
WHERE customer_id IS NULL
   OR regexp_full_match(customer_id, '\s*')
-- Q04
-- Tính hợp lệ: đơn vị là lần nhận. Xem cờ kiểu gốc amount_is_integer trước
-- (chuỗi "240000" hay số thập phân bị chuyển thành NULL nên phải dựa vào cờ này),
-- rồi kiểm số tiền NULL/âm và trạng thái nằm ngoài 4 giá trị của hợp đồng.
SELECT DISTINCT unit_id FROM scope
WHERE amount_is_integer IS NOT TRUE
   OR amount_vnd IS NULL
   OR amount_vnd < 0
   OR status IS NULL
   OR status NOT IN ('pending', 'paid', 'cancelled', 'refunded')
-- Q05
-- Tính duy nhất: đơn vị là cặp (order_id, source_seq). Một khóa xuất hiện hơn một hàng
-- là vi phạm; GROUP BY gom các hàng cùng khóa nên mỗi khóa chỉ được tính một lần.
SELECT unit_id FROM scope
GROUP BY order_id, source_seq, unit_id
HAVING count(*) > 1
-- Q06
-- Tính kịp thời: đơn vị là lần nhận. Vi phạm khi nhận trước lúc phát sinh (âm)
-- hoặc trễ hơn 300 giây. Đúng 300 giây vẫn đạt, 301 giây là lỗi.
SELECT DISTINCT unit_id FROM scope
WHERE ingest_ts - event_at < INTERVAL 0 SECOND
   OR ingest_ts - event_at > INTERVAL 300 SECOND
