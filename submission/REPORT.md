# Báo cáo công bố orders

Trả lời năm câu R7 bằng kết quả của chính lần chạy đã nộp. Mỗi câu 3–6 câu văn, toàn báo cáo tối đa 2 trang. Nêu số đo hoặc ID, đường dẫn và cơ chế tạo kết quả.

Giữ các tiêu đề và viết câu trả lời ngay dưới dòng nguồn số liệu.

## R1 · Chất lượng và đối soát

Trên dữ liệu tích hợp, từng chiều có bao nhiêu đơn vị lỗi và action nào được áp dụng? Rule nào dùng `WARN` thay cho `HOLD`, và điều gì xảy ra nếu đổi mức? Vì sao Gold so theo nhóm? Dẫn chênh lệch O-1042.

Nguồn số liệu: `results/quality.json` (khóa `integration`), `results/integration.json`, `results/gate.json` (`hold.order_diffs`).

Trên dữ liệu tích hợp (4.262 phong bì), `results/quality.json` ghi: Q01 accuracy lỗi 32/4.054 (HOLD), Q02 consistency 8/2.000 (HOLD), Q03 completeness 9/4.252 (QUARANTINE), Q04 validity 27/4.252 (QUARANTINE), Q05 uniqueness 162/4.090 (WARN) và Q06 timeliness 60/4.252 nhưng vẫn PASS vì 98,6% đúng hạn, trên ngưỡng 95%. Q05 và Q06 dùng WARN vì bản giao lặp đã được cổng Silver loại (150 replay trong `results/integration.json`) và đơn đến trễ không làm sai số tiền; nếu nâng lên HOLD thì vài bản lặp cũng chặn cả lô, còn nếu hạ Q01 xuống WARN thì doanh thu lệch sổ thanh toán sẽ lên dashboard. Vì vậy Gold ngây thơ bị `HOLD`, còn sau khi qua ba cổng thì `PUBLISH` với 1.630 dòng, 358.429.000 VND trong 42 nhóm; 107 dòng bị cách ly theo `(rule_id, run_id)`. Gold so với Silver theo từng nhóm (cutoff, ngày, vùng, tiền tệ) vì chênh lệch dương ở nhóm này có thể triệt tiêu chênh lệch âm ở nhóm khác khi chỉ so tổng. Ở ca hold, `results/gate.json` (`hold.order_diffs`) cho thấy O-1042 có Silver 240.000 VND nhưng ứng viên tính 480.000 VND do cộng hai lần nhận cùng `source_seq` 42; ứng viên 700.000 VND lệch nhóm nên lý do là `GROUP_MISMATCH` và con trỏ giữ `gold-prev`.

## R2 · Nguồn đối chứng

Chỉ ra một đơn cụ thể bị Q01 bắt nhưng qua Q04. Vì sao validity chưa đủ để bảo đảm accuracy và hệ thật cần nguồn đối chứng gì?

Nguồn số liệu: `results/quarantine.jsonl` (dòng `rule_id` = `Q01`), `data/integration/order_events.jsonl` (đọc dòng theo `raw_ref`), `data/integration/payments_ledger.csv`.

Dòng `ingest_id` `orders:0:816` trong `results/quarantine.jsonl` có mã `ACCURACY_MISMATCH` của Q01 và `raw_ref` `order_events.jsonl#L817`. Dòng 817 là đơn O-00141, `source_seq` 2, trạng thái `paid`, số tiền 261.500 VND kiểu số nguyên, không âm, nên qua Q04; nhưng `payments_ledger.csv` ghi cùng khóa `O-00141,2` là 261.000 VND, lệch 500 VND. Validity chỉ kiểm giá trị có đúng hình dạng và miền cho phép hay không, nó không biết số tiền đó có khớp với giao dịch thật. Muốn bảo đảm accuracy phải ghép với một nguồn độc lập theo đúng khóa `(order_id, source_seq)`; hệ thật cần sổ thanh toán hoặc dữ liệu đối soát từ cổng thanh toán, ngân hàng, và coi việc thiếu dòng đối chứng cũng là lỗi.

## R3 · Hợp đồng và RACI

Giải thích ba kết quả bằng reason trong JUnit. Đề xuất version, thời gian giữ song song hai cột và người duyệt khi đổi `status` sang `order_status`. Ghi một dòng RACI từ ownership, có đúng một A. Nếu làm S2, đối chiếu với datacontract-cli.

Nguồn số liệu: `results/ci/results.xml`, `results/ci/summary.json`, `contracts/ownership.yaml`.

`results/ci/results.xml` có 3 testcase và 2 failure đúng thiết kế (`results/ci/summary.json`): `minor_rename` bị BLOCK `BREAKING_REQUIRES_MAJOR` vì đổi tên `status` được phân loại thành REMOVE cộng ADD, tức thay đổi phá vỡ, mà chỉ tăng minor; `major_unapproved` bị BLOCK `MISSING_CONSUMER_APPROVAL` vì đã lên 2.0.0 nhưng registry phê duyệt rỗng; `major_approved` PASS `MIGRATION_VERIFIED` vì đủ ba phê duyệt gắn đúng SHA-256 của tệp candidate, migration khớp alias `status → order_status` và fixture `orders_v2.jsonl` chạy qua. Em đề xuất phát hành `2.0.0`, giữ song song cả `status` và `order_status` trong 4 tuần để ba consumer có hai vòng sprint sửa code và kiểm thử trước khi bỏ cột cũ. Người duyệt là ba consumer bắt buộc `revenue_dashboard`, `cancel_training_set`, `orders_agent`, và `orders_owner` ký cuối. Dòng RACI theo `contracts/ownership.yaml`: `orders_owner` A · `orders_steward` R · `platform_custodian` R · `privacy_officer` C · ba consumer C, có đúng một A.

## R4 · Lineage và độ phủ

Nêu run ID thật của `normalize_orders` và đường tới `serving.orders_agent/order_status`. Coverage 2/3 cho phép kết luận gì về view và cần sự kiện nào để xác nhận?

Nguồn số liệu: `results/lineage/deck/events.jsonl`, `results/lineage/deck/impact.json`, `results/lineage/full/impact.json`.

Run ID thật của `normalize_orders` trong `results/lineage/deck/events.jsonl` là `7924f02e-8cad-5692-bb04-7b3993fccb16`, và đường cột quan sát được là `bronze.order_events/after.status → silver.orders/status → serving.orders_agent/order_status`. Ca deck chỉ có 6 sự kiện của ba job normalize, publish và serve, nên `results/lineage/deck/impact.json` ghi coverage 2/3: truy từ `bronze.order_events/after.status` thì view là `CONFIRMED_IMPACT`, nhưng truy từ `source.orders/status` chỉ là `POSSIBLE_IMPACT` vì cạnh đầu tiên chưa có bằng chứng. Chỉ run có đúng START rồi COMPLETE của cùng job mới góp cạnh, nên kết luận chắc chắn chỉ đến đâu có sự kiện tới đó. Để xác nhận từ nguồn cần thêm START và COMPLETE của job `ingest_orders` kèm column lineage `source.orders/status → bronze.order_events/after.status`; ca full có 8 sự kiện, coverage 3/3 và `results/lineage/full/impact.json` ghi `CONFIRMED_IMPACT`.

## R5 · Quyền đọc và lưu giữ

Đối chiếu một allow và một deny theo request ID. Nêu một ca detector báo nhầm hoặc bỏ sót, hoặc ghi rõ kết quả quan sát nếu không có lỗi. Nhãn hợp đồng bảo vệ gì khi detector bỏ sót? Dựa trên Luật 91/2025/QH15 và Nghị định 356/2025/NĐ-CP, trường nào cần bảo vệ, view đáp ứng đến đâu và đề xuất giữ quarantine bao lâu? Dẫn điều khoản theo [LEGAL_NOTES](../docs/LEGAL_NOTES.md).

Nguồn số liệu: `results/audit.jsonl`, `results/access.json`, `results/pii.json` (`errors`), `docs/LEGAL_NOTES.md`.

Trong `results/audit.jsonl`, `req-01` (agent_north xin vùng NORTH) được ALLOW `ALLOW_REGION` và trả 1 hàng, còn `req-03` (agent_north xin vùng SOUTH) bị DENY `REGION_DENIED`, 0 hàng và 0 lượt SQL theo `results/access.json`, vì vùng được lấy từ registry chứ không lấy từ request; tổng cộng 2 allow, 6 deny, mỗi request một dòng audit. Trên bộ mẫu, `results/pii.json` ghi tp 78, fp 0, fn 0, precision và recall đều 1,0, `errors` rỗng, nên em không quan sát thấy ca báo nhầm hay bỏ sót. Nếu detector bỏ sót, nhãn `restricted` trên `full_name`, `email`, `phone`, `national_id` cùng view chỉ chọn 6 cột vẫn giữ điện thoại và CCCD ở cột riêng không ra khỏi `serving.orders_agent`. Theo Luật 91/2025/QH15 Điều 2 khoản 1 và 11, Điều 3 khoản 2–4 và Nghị định 356/2025/NĐ-CP Điều 3 khoản 1, 7, 11, cần bảo vệ họ tên, số điện thoại, số định danh, email và cả `customer_id` vì nối được với người cụ thể; view đáp ứng bằng thu hẹp cột, che email, thay PII trong ghi chú và lọc theo vùng, nhưng email đã che và mã đơn vẫn có thể hỗ trợ liên kết. Em đề xuất giữ quarantine tối đa 30 ngày để đối soát và phát lại, xóa sớm hơn khi đã xong mục đích, và ghi lý do cùng người phê duyệt cho mọi ngoại lệ lưu giữ.
