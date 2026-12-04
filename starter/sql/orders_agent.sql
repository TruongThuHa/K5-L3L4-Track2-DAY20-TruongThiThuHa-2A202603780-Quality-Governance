-- View cho agent: chỉ đưa ra 6 cột được phép (projection). Số điện thoại, CCCD, họ tên
-- nằm ở cột riêng của bảng customers nên KHÔNG BAO GIỜ ra khỏi view này.
-- Email được che: giữ ký tự đầu + "***@" + tên miền, vd nam@orders.invalid -> n***@orders.invalid.
-- delivery_note đã được harness thay PII bằng [EMAIL]/[PHONE]/[NATIONAL_ID] trước khi nạp Silver.
-- Lọc vùng KHÔNG làm ở đây mà ở PEP: read_orders truyền vùng tin cậy vào "WHERE region = ?".
CREATE OR REPLACE VIEW serving.orders_agent AS
SELECT o.order_id, c.region, o.status AS order_status, o.amount_vnd,
       left(c.email, 1) || '***@' || split_part(c.email, '@', 2) AS masked_email,
       o.delivery_note AS delivery_note
FROM silver.orders o
JOIN customers c USING (customer_id)
