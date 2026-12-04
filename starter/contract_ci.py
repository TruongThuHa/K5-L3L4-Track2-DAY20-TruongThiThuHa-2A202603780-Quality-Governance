from typing import Literal

from lib.contracts import (contract_columns, contract_primary_key, enum, fixture_valid, logical_type,
                           migration_matches, valid_contract, version)
from lib.types import Approval, Change, CiResult, Contract, Migration, Ownership

# Thứ hạng mức tăng phiên bản: patch < minor < major. "none" = không tăng (hoặc giảm).
_BUMP_RANK = {"none": 0, "patch": 1, "minor": 2, "major": 3}


def _actual_bump(old: tuple[int, int, int], new: tuple[int, int, int]) -> str:
    """So hai bộ số (major, minor, patch) và cho biết candidate thực sự tăng ở mức nào."""
    if new[0] > old[0]:
        return "major"
    if new[0] == old[0] and new[1] > old[1]:
        return "minor"
    if new[:2] == old[:2] and new[2] > old[2]:
        return "patch"
    return "none"


def classify_changes(base: Contract, proposed: Contract) -> list[Change]:
    """Nhận hợp đồng ODCS base và candidate đã đọc.
    Trả danh sách Change có trường, dạng thay đổi và mức tương thích.
    Đổi tên được biểu diễn bằng hai thay đổi. Xét cả enum, khóa chính và mô tả.
    Đổi status thành order_status từ 1.4.0 lên 1.5.0 tạo 2 thay đổi phá tương thích.
    kind thuộc REMOVE, ADD, TYPE, REQUIRED, ENUM, DESCRIPTION, CLASSIFICATION, PRIMARY_KEY.
    classification là BREAKING hoặc COMPATIBLE theo docs/CONTRACT_RULES.md.
    Phần cột mất và cột thêm đã cấp sẵn. Cần bổ sung cột chung và khóa chính.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    old, new = contract_columns(base), contract_columns(proposed)
    changes = []
    for field in sorted(old.keys() - new.keys()):
        changes.append(Change(field, "REMOVE", "BREAKING", old[field]))
    for field in sorted(new.keys() - old.keys()):
        classification = "BREAKING" if new[field].get("required") else "COMPATIBLE"
        changes.append(Change(field, "ADD", classification, after=new[field]))
    # Cột chung: dùng logical_type, enum, required, description, classification.
    for field in sorted(old.keys() & new.keys()):
        before, after = old[field], new[field]

        # (1) Kiểu dữ liệu: chỉ int -> bigint là mở rộng an toàn; mọi đổi kiểu khác phá vỡ.
        old_type, new_type = logical_type(before), logical_type(after)
        if old_type != new_type:
            safe = (old_type, new_type) == ("int", "bigint")
            changes.append(Change(field, "TYPE", "COMPATIBLE" if safe else "BREAKING",
                                  old_type, new_type))

        # (2) Bắt buộc: optional -> required phá vỡ (dữ liệu cũ có thể thiếu);
        #     required -> optional tương thích.
        old_req, new_req = bool(before.get("required")), bool(after.get("required"))
        if old_req != new_req:
            changes.append(Change(field, "REQUIRED", "BREAKING" if new_req else "COMPATIBLE",
                                  old_req, new_req))

        # (3) Miền giá trị (enum): None nghĩa là "không giới hạn".
        #     Mở rộng (bỏ giới hạn hoặc thêm giá trị) tương thích; thu hẹp phá vỡ.
        old_enum, new_enum = enum(before), enum(after)
        if old_enum != new_enum:
            widened = new_enum is None or (old_enum is not None and set(old_enum) <= set(new_enum))
            changes.append(Change(field, "ENUM", "COMPATIBLE" if widened else "BREAKING",
                                  old_enum, new_enum))

        # (4) Mô tả: chỉ là câu chữ -> tương thích (mức patch).
        if before.get("description") != after.get("description"):
            changes.append(Change(field, "DESCRIPTION", "COMPATIBLE",
                                  before.get("description"), after.get("description")))

        # (5) Nhãn phân loại (classification): tương thích, mức minor.
        if before.get("classification") != after.get("classification"):
            changes.append(Change(field, "CLASSIFICATION", "COMPATIBLE",
                                  before.get("classification"), after.get("classification")))

    # Khóa chính: so contract_primary_key(base) với contract_primary_key(proposed).
    # Đổi khóa chính làm thay đổi cách nhận diện một dòng -> luôn phá vỡ.
    old_key, new_key = contract_primary_key(base), contract_primary_key(proposed)
    if old_key != new_key:
        changes.append(Change(",".join(new_key), "PRIMARY_KEY", "BREAKING", old_key, new_key))
    return changes


def required_bump(changes: list[Change]) -> Literal["major", "minor", "patch"]:
    """Nhận danh sách Change từ phép so hợp đồng.
    Trả major, minor hoặc patch tối thiểu theo thay đổi nghiêm trọng nhất.
    Danh sách rỗng có mức tối thiểu patch.
    Thêm 1 cột optional và sửa 1 mô tả yêu cầu minor, ví dụ 1.4.0 lên 1.5.0.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    # Có bất kỳ thay đổi phá vỡ -> major.
    if any(change.classification == "BREAKING" for change in changes):
        return "major"
    # Thay đổi tương thích nhưng không chỉ là câu chữ (thêm cột optional, mở rộng enum,
    # int->bigint, required->optional, đổi nhãn) -> minor.
    if any(change.kind != "DESCRIPTION" for change in changes):
        return "minor"
    # Chỉ sửa mô tả, hoặc không đổi gì -> patch.
    return "patch"


def contract_gate(base: Contract, proposed: Contract, migration: Migration | None,
                  trusted_approvals: list[Approval], ownership: Ownership,
                  rows: list[dict[str, object]]) -> CiResult:
    """Nhận base, candidate, migration tùy chọn, registry phê duyệt tin cậy, ownership và các hàng fixture.
    Trả CiResult(decision, reason, fixture_check, changes). decision là PASS hoặc BLOCK.
    reason theo bảng "Thứ tự quyết định" trong docs/CONTRACT_RULES.md. Hai reason khi PASS là
    COMPATIBLE_CHANGE (không tăng major) và MIGRATION_VERIFIED (tăng major).
    fixture_check là SKIPPED khi chưa chạy fixture, PASS hoặc FAIL khi đã chạy.
    version(contract) trả bộ số (major, minor, patch). migration_matches và fixture_valid
    được cấp sẵn trong lib/contracts.py.
    Kiểm hình dạng và phiên bản trước khi kiểm phê duyệt, migration và fixture. Fixture rỗng không xác nhận migration.
    Đổi cột ở 1.5.0 bị BLOCK. Candidate 2.0.0 cần đủ phê duyệt khớp digest và fixture đạt.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if (not valid_contract(base) or not valid_contract(proposed)
            or base.document["id"] != proposed.document["id"]):
        return CiResult("BLOCK", "INVALID_CONTRACT")
    changes = classify_changes(base, proposed)

    # Mức tăng tối thiểu cần có và mức tăng thực tế của candidate.
    needed = required_bump(changes)
    actual = _actual_bump(version(base), version(proposed))

    # Bước 2: có thay đổi phá vỡ mà không tăng major -> chặn.
    if needed == "major" and actual != "major":
        return CiResult("BLOCK", "BREAKING_REQUIRES_MAJOR", changes=changes)

    # Bước 3: phiên bản không đạt mức tăng còn lại (vd chỉ đổi patch khi cần minor,
    # hoặc giữ nguyên/giảm phiên bản) -> chặn.
    if _BUMP_RANK[actual] < _BUMP_RANK[needed]:
        return CiResult("BLOCK", "VERSION_BUMP_TOO_SMALL", changes=changes)

    major = actual == "major"
    if major:
        # Bước 4: phê duyệt lấy từ registry TIN CẬY (base). Chỉ tính lời duyệt đúng phiên bản
        # đích VÀ đúng SHA-256 của chính tệp candidate — sửa tệp sau khi duyệt là mất hiệu lực.
        target = proposed.document["version"]
        approved = {a.consumer_id for a in trusted_approvals
                    if a.to_version == target and a.candidate_sha256 == proposed.sha256}
        if ownership.required_consumers - approved:
            return CiResult("BLOCK", "MISSING_CONSUMER_APPROVAL", changes=changes)

        # Bước 5: tờ chuyển đổi (migration) phải khớp phiên bản và alias cột.
        if not migration_matches(base, proposed, migration):
            return CiResult("BLOCK", "MIGRATION_MISMATCH", changes=changes)

    # Bước 6: chạy thử dữ liệu mẫu theo schema mới (migration chỉ truyền khi major).
    # Fixture rỗng cũng là FAIL: không có dữ liệu thì không xác nhận được gì.
    if not fixture_valid(proposed, rows, migration if major else None):
        return CiResult("BLOCK", "FIXTURE_FAILED", "FAIL", changes)

    # Qua hết các bước: cho phép merge.
    return CiResult("PASS", "MIGRATION_VERIFIED" if major else "COMPATIBLE_CHANGE", "PASS", changes)
