# Phản tư kỹ thuật

| Nội dung | Ghi nhận |
|---|---|
| Một quyết định kỹ thuật đã đổi sau phép kiểm. Ghi tên phép kiểm và thay đổi. | Phép kiểm `tests/test_cp1_quality.py::test_diagnostic_bad_ids_and_denominators[Q04]` trượt khi em thử bỏ `'refunded'` khỏi miền `status` ở Q04 theo slide (`check CP1` báo 1 failed, 12 passed, AssertionError về phạm vi và tập ID của Q04 vì đơn hoàn tiền bị đánh dấu sai); em giữ miền bốn giá trị theo hợp đồng `orders.odcs.yaml`, chạy lại thì 13 passed và `ĐẠT CP1`. |
| Một giới hạn còn lại và tình huống ảnh hưởng đến kết quả. | Detector chỉ dùng regex cho email, điện thoại, CCCD nên không nhận ra họ tên hay địa chỉ viết trong `delivery_note`; khi ghi chú chứa tên khách, view vẫn trả nguyên đoạn đó cho agent, nên phải dựa vào nhãn hợp đồng và phạm vi cột thay vì chỉ dựa vào detector. |
| Mức dùng AI theo RULES, công cụ và phần đã dùng nếu có, cùng cách tự kiểm. | Có dùng AI (Claude) để giải thích đề, sinh mã cho 9 tệp CP1–CP5 và soạn bản nháp REPORT từ số liệu trong `results/`; em tự kiểm bằng `python run.py check CP1`–`CP5`, `ci-matrix` (BLOCK, BLOCK, PASS), `python run.py test` (88 passed), `python evaluate.py` (Điểm D 85/85), đọc lại từng hàm và đối chiếu từng số trong báo cáo với tệp kết quả. |
