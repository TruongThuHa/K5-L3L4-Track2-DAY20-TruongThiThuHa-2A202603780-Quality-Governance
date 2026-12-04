import re

from lib.types import (AccessRequest, Classification, Decision, GatewayConnection,
                       PiiSpan, PiiType, Principal)
from lib.vn_codes import PROVINCE_CODES

# Mẫu email cấp sẵn. Mẫu điện thoại và CCCD viết theo bảng trong docs/POLICY.md.
_EMAIL = r"[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+)*@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*\.[A-Za-z]{2,63}"

# Điện thoại VN: bắt đầu 0 hoặc +84, rồi đúng 9 chữ số, chữ số đầu là 3/5/7/8/9.
# Giữa tiền tố và từng chữ số cho phép tối đa MỘT dấu cách, dấu chấm hoặc gạch ngang.
# Ví dụ khớp: 0909123456, +84 912 345 678, 098.123.4567. Không khớp: 0212345678, 1900 6868.
_PHONE = r"(?:0|\+84)[ .-]?[35789](?:[ .-]?[0-9]){8}"

# CCCD: đúng 12 chữ số liền nhau, 3 chữ số đầu phải là mã tỉnh hợp lệ (lib.vn_codes).
# Ghép danh sách mã tỉnh vào regex để regex tự kiểm, không cần bước lọc thêm.
_NATIONAL_ID = r"(?:" + "|".join(sorted(PROVINCE_CODES)) + r")[0-9]{9}"

# Mẫu tìm PII trong câu (span): thêm "rào chắn" trước/sau để chỉ bắt giá trị đứng độc lập.
#  (?<!...) = ký tự ngay TRƯỚC không được là ...;  (?!...) = ký tự ngay SAU không được là ...
#  \w = chữ (kể cả chữ có dấu tiếng Việt), số hoặc "_".
#  - Email: trước không là chữ/số/_/./@ ; sau không là chữ/số/_/@/-
#  - Điện thoại: trước không là chữ/số/_/./+/- (nên ORD-0909123456 bị loại);
#    sau không là chữ/số/_ và không nối tiếp bằng "dấu phân cách rồi chữ số".
#  - CCCD: trước không là chữ/số/_/./- ; sau giống điện thoại.
# Ba mẫu gộp bằng nhóm có tên (?P<LOẠI>...) để biết match thuộc loại nào; finditer
# quét trái sang phải nên các span không chồng lấp nhau.
_SPANS = re.compile(
    r"(?P<EMAIL>(?<![\w.@])" + _EMAIL + r"(?![\w@-]))"
    r"|(?P<PHONE>(?<![\w.+-])" + _PHONE + r"(?!\w)(?![ .-][0-9]))"
    r"|(?P<NATIONAL_ID>(?<![\w.-])" + _NATIONAL_ID + r"(?!\w)(?![ .-][0-9]))"
)

# Giá trị duy nhất được phép ở mỗi bước kiểm của PDP (docs/POLICY.md).
_ALLOWED_ROLE = "agent"
_ALLOWED_ACTION = "read"
_ALLOWED_RESOURCE = "orders_agent"

# Câu lệnh cố định của PEP. Tham số duy nhất là vùng lấy từ Decision.
_QUERY = ("SELECT order_id, region, order_status, amount_vnd, masked_email, delivery_note "
          "FROM serving.orders_agent WHERE region = ? ORDER BY order_id")



def detect_pii(value: str | None) -> PiiType | None:
    """Nhận một giá trị chuỗi hoặc None.
    Trả EMAIL, PHONE, NATIONAL_ID khi toàn giá trị khớp, ngược lại trả None.
    Giá trị trống và mã đơn lẫn trong chuỗi được loại. Xét mã tỉnh cho CCCD.
    Số di động có 9 chữ số sau +84 có thể khớp PHONE, còn hotline 1900 6868 thì không.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    # Không phải chuỗi (None, số...) -> không phải PII.
    if not isinstance(value, str):
        return None
    # Xét TOÀN chuỗi sau khi bỏ khoảng trắng hai đầu (fullmatch, không tìm lẫn trong câu).
    text = value.strip()
    if not text:
        return None
    if re.fullmatch(_EMAIL, text):
        return "EMAIL"
    if re.fullmatch(_PHONE, text):
        return "PHONE"
    if re.fullmatch(_NATIONAL_ID, text):
        return "NATIONAL_ID"
    return None


def find_pii_spans(text: str) -> list[PiiSpan]:
    """Nhận văn bản tự do, ví dụ ghi chú giao hàng.
    Trả danh sách PiiSpan theo thứ tự vị trí, offset đầu bao gồm và cuối loại trừ.
    Văn bản rỗng cho danh sách rỗng. Bỏ match nằm giữa mã nghiệp vụ và tránh span chồng lấp.
    Chuỗi `Mã 240000` có 0 span. Chuỗi chứa một email độc lập có 1 span.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if not text:
        return []
    spans = []
    for match in _SPANS.finditer(text):
        # lastgroup cho biết nhóm có tên nào khớp: EMAIL, PHONE hay NATIONAL_ID.
        # match.start()/end() là offset đầu (bao gồm) và cuối (loại trừ).
        spans.append(PiiSpan(match.start(), match.end(), match.lastgroup))
    return spans


def classify_columns(samples: dict[str, list[str | None]],
                     threshold: float = 0.8) -> dict[str, Classification]:
    """Nhận ánh xạ tên cột sang danh sách mẫu và ngưỡng từ 0 đến 1.
    Trả ánh xạ tên cột sang nhãn Classification.
    Bỏ mẫu trống. Cột là restricted khi tỉ lệ giá trị detect_pii nhận ra đạt ngưỡng,
    ngược lại là internal. Khi không có mẫu sử dụng được, mặc định restricted.
    4/5 giá trị khớp ở ngưỡng 0,8 cho nhãn restricted.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    labels: dict[str, Classification] = {}
    for column, values in samples.items():
        # Bỏ mẫu trống (None hoặc chuỗi chỉ có khoảng trắng).
        usable = [v for v in values if v is not None and not (isinstance(v, str) and not v.strip())]
        if not usable:
            # Không có mẫu để kết luận -> coi như nhạy cảm nhất (từ chối mặc định).
            labels[column] = "restricted"
            continue
        hits = sum(detect_pii(v) is not None for v in usable)
        # So bằng phép nhân để tránh làm tròn: hits / len >= threshold.
        labels[column] = "restricted" if hits >= threshold * len(usable) else "internal"
    return labels


def decide(principal: Principal | None, request: AccessRequest) -> Decision:
    """Nhận principal từ registry hoặc None và một AccessRequest.
    Trả Decision gồm allow, mã nguyên nhân và vùng tin cậy khi cho phép.
    Thiếu principal, sai danh tính hoặc thiếu vùng bị từ chối. Xét đúng thứ tự lý do.
    Ma trận 8 request fixture có 2 allow và 6 deny, trong đó agent NORTH yêu cầu SOUTH bị từ chối.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    # PDP (người quyết định): xét lý do theo đúng thứ tự, gặp lý do đầu tiên thì từ chối.
    # 1) Không có trong danh bạ tin cậy, hoặc danh tính không khớp request.
    if principal is None or principal.principal_id != request.principal_id:
        return Decision(False, "UNKNOWN_PRINCIPAL")
    # 2) Chỉ vai trò agent được đọc view này.
    if principal.role != _ALLOWED_ROLE:
        return Decision(False, "ROLE_DENIED")
    # 3) Chỉ cho phép đọc, không cho ghi.
    if request.action != _ALLOWED_ACTION:
        return Decision(False, "ACTION_DENIED")
    # 4) Chỉ được đọc view đã che (orders_agent), không được đọc bảng gốc.
    if request.resource != _ALLOWED_RESOURCE:
        return Decision(False, "RESOURCE_DENIED")
    # 5) Vùng lấy từ DANH BẠ, không tin vùng tự khai trong request.
    #    Principal không có vùng, hoặc request xin vùng khác/bỏ trống -> từ chối.
    if principal.region is None or request.region != principal.region:
        return Decision(False, "REGION_DENIED")
    # Qua hết: cho phép, gắn vùng tin cậy của principal để PEP dùng làm tham số SQL.
    return Decision(True, "ALLOW_REGION", principal.region)


def read_orders(con: GatewayConnection, decision: Decision) -> list[dict]:
    """Nhận kết nối gateway và Decision từ PDP.
    Trả hàng của view agent dưới dạng danh sách dict.
    Deny hoặc không có vùng trả danh sách rỗng và không thực thi SQL.
    Khi cho phép: con.execute(_QUERY, [vùng]) trả cursor; cursor.description cho tên cột
    và cursor.fetchall() cho các hàng.
    Trong fixture, một allow NORTH trả 1 hàng 240.000 VND, một deny thực hiện 0 truy vấn.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    # PEP (người thi hành): bị từ chối hoặc thiếu vùng -> trả rỗng và KHÔNG chạy SQL nào
    # (dữ liệu nhạy cảm không bao giờ được đọc lên bộ nhớ khi không có quyền).
    if not decision.allow or decision.region is None:
        return []
    # Được phép: chạy câu lệnh cố định, vùng truyền dưới dạng tham số "?" (chống SQL injection).
    cursor = con.execute(_QUERY, [decision.region])
    columns = [item[0] for item in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]
