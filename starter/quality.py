from lib.types import BatchAction, RuleResult, RuleSpec

# Thứ tự từ nhẹ tới nặng của hành động cho một lô. Chỉ số càng lớn càng nặng.
_ACTION_ORDER: list[str] = ["PASS", "WARN", "QUARANTINE", "HOLD"]


def summarize_rule(rule: RuleSpec, eligible_count: int, bad_ids: list[str]) -> RuleResult:
    """Nhận đặc tả rule, số đơn vị đủ điều kiện và danh sách ID lỗi có thể lặp.
    Trả RuleResult có ID chuẩn hóa, tỷ lệ đạt, outcome, severity và action.
    Mẫu số 0 cho NO_DATA và tỷ lệ None. Báo lỗi nếu số ID lỗi phân biệt vượt mẫu số.
    Q01 có 2/3 đơn vị lỗi, tỷ lệ đạt là 1/3. Q06 có 1/20 đơn vị lỗi vẫn đạt 0,95.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch2 s9–s19 và Ch3 s20–s31.
    """
    # Bước 1: chuẩn hóa ID lỗi — bỏ trùng và sắp xếp (giao diện yêu cầu như vậy).
    bad = sorted(set(bad_ids))

    # Bước 2: số ID lỗi không thể nhiều hơn mẫu số; nếu có là lỗi logic, phải báo ra.
    if len(bad) > eligible_count:
        raise ValueError(
            f"{rule.rule_id}: {len(bad)} ID lỗi nhưng mẫu số chỉ có {eligible_count}"
        )

    # Bước 3: mẫu số 0 = không có gì để đo -> NO_DATA, KHÔNG phải PASS.
    # Rule mức WARN thì cảnh báo; rule mức ERROR thì giữ lô (HOLD) cho chắc.
    if eligible_count == 0:
        return RuleResult(
            rule_id=rule.rule_id,
            eligible_count=0,
            bad_ids=bad,
            pass_rate=None,
            outcome="NO_DATA",
            severity=rule.severity,
            action="WARN" if rule.severity == "WARN" else "HOLD",
        )

    # Bước 4: tỷ lệ đạt = (đủ điều kiện - lỗi) / đủ điều kiện.
    good = eligible_count - len(bad)
    pass_rate = good / eligible_count

    # Bước 5: so ngưỡng bằng phép nhân chéo (số nguyên) để tránh sai số làm tròn:
    # đạt khi good * 100 >= threshold * eligible.
    passed = good * 100 >= rule.threshold * eligible_count

    # Bước 6: đạt thì action PASS; trượt thì dùng action khai báo của rule.
    return RuleResult(
        rule_id=rule.rule_id,
        eligible_count=eligible_count,
        bad_ids=bad,
        pass_rate=pass_rate,
        outcome="PASS" if passed else "FAIL",
        severity=rule.severity,
        action="PASS" if passed else rule.action,
    )


def decide_action(results: list[RuleResult]) -> BatchAction:
    """Nhận danh sách RuleResult của cùng lô.
    Trả BatchAction nghiêm trọng nhất theo thứ tự của rule.
    Danh sách rỗng trả PASS.
    Một kết quả WARN và một kết quả QUARANTINE cho action QUARANTINE.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch2 s9–s19 và Ch3 s20–s31.
    """
    # Bắt đầu từ PASS, gặp action nặng hơn thì nâng lên — giống kết luận bệnh án
    # theo chỉ số xét nghiệm tệ nhất. Action lạ sẽ làm .index() báo lỗi (không che giấu).
    worst = "PASS"
    for result in results:
        if _ACTION_ORDER.index(result.action) > _ACTION_ORDER.index(worst):
            worst = result.action
    return worst
