from collections import defaultdict, deque

from lib.clock import parse_utc
from lib.runevent import column_lineage_facet, dataset, to_wire
from lib.types import ColumnEdge, ColumnRef, DatasetRef, ImpactResult, RunContext


def reachable(origin: ColumnRef, edges: set[ColumnEdge]) -> dict[ColumnRef, list[ColumnRef]]:
    """Cấp sẵn: duyệt theo chiều rộng, trả {cột tới được: đường đi từ origin}, kể cả origin."""
    neighbors = defaultdict(list)
    for edge in sorted(edges):
        neighbors[edge.source].append(edge.target)
    visited = {origin: [origin]}
    queue = deque([origin])
    while queue:
        node = queue.popleft()
        for child in neighbors[node]:
            if child not in visited:
                visited[child] = visited[node] + [child]
                queue.append(child)
    return visited


def build_run_event(context: RunContext, event_type: str, inputs: list[DatasetRef],
                    outputs: list[DatasetRef], column_edges: list[ColumnEdge]) -> dict:
    """Nhận ngữ cảnh run, loại sự kiện, danh sách dataset vào, ra và cạnh cấp cột.
    Trả đối tượng RunEvent hợp lệ theo schema OpenLineage kèm facet thích hợp.
    FAIL và START không công bố output thành công. Dataset thiếu version bỏ qua facet version.
    Một job thành công có 2 sự kiện chung runId, START và COMPLETE, với input có thể mang delta:14.
    Helper: dataset(ref) hoặc dataset(ref, column_lineage_facet(ref, column_edges)) và
    to_wire(context, event_type, inputs, outputs). dataset tự thêm facet version khi ref.version có giá trị.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58, Ch7 s75–s77 và s96.
    """
    if event_type not in {"START", "COMPLETE", "FAIL"}:
        raise ValueError("Loại sự kiện lineage chưa được hỗ trợ")
    # Input: helper dataset() tự gắn facet "version" (vd delta:14 từ manifest Day 19)
    # khi ref.version có giá trị; không có version thì không gắn (không bịa).
    sources = [dataset(ref) for ref in sorted(inputs)]

    # Output chỉ được công bố khi run THÀNH CÔNG (COMPLETE), kèm facet columnLineage
    # ghi "cột ra lấy từ cột vào nào". START chưa có kết quả; FAIL (vd Gold bị HOLD)
    # nghĩa là output không được tạo -> để rỗng, không nói dối là có bảng mới.
    if event_type == "COMPLETE":
        targets = [dataset(ref, column_lineage_facet(ref, column_edges)) for ref in sorted(outputs)]
    else:
        targets = []

    # to_wire lắp đủ eventType, eventTime (UTC), producer, schemaURL, run, job theo OpenLineage 2-0-2.
    return to_wire(context, event_type, sources, targets)


def trace_impact(events: list[dict], origin: ColumnRef, run_ids: set[str],
                 expected_edges: set[ColumnEdge]) -> ImpactResult:
    """Nhận RunEvent, cột gốc, tập runId của lô và tập cạnh kỳ vọng.
    Trả ImpactResult(coverage, observed_edges, impacts, paths):
    coverage là chuỗi "n/m"; observed_edges là danh sách ColumnEdge không trùng, đã sắp xếp;
    impacts là {"serving.orders_agent/order_status": "CONFIRMED_IMPACT" hoặc "POSSIBLE_IMPACT"},
    khóa dạng "<dataset>/<field>", không gồm origin; paths cùng khóa, giá trị là list[ColumnRef].
    Hàm reachable ở trên đã cấp phần duyệt đồ thị.
    Bỏ run thiếu terminal thành công. Đồ thị có thể lặp cạnh hoặc có chu trình.
    Quan sát 2 trong 3 cạnh kỳ vọng cho độ phủ 2/3. Đường phụ thuộc cạnh thiếu chỉ có thể là POSSIBLE_IMPACT.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58, Ch7 s75–s77 và s96.
    """
    # Bước 1: gom sự kiện theo runId, chỉ lấy run thuộc lô (run_ids).
    runs: dict[str, list[dict]] = defaultdict(list)
    for event in events:
        if event["run"]["runId"] in run_ids:
            runs[event["run"]["runId"]].append(event)

    # Bước 2: chỉ run có đúng 2 sự kiện START rồi COMPLETE (theo eventTime) của cùng một job
    # mới được đóng góp cạnh. Run FAIL hoặc thiếu kết thúc bị bỏ (đầu ra của nó không tồn tại).
    observed: set[ColumnEdge] = set()
    for run_events in runs.values():
        ordered = sorted(run_events, key=lambda e: parse_utc(e["eventTime"]))
        if [e["eventType"] for e in ordered] != ["START", "COMPLETE"]:
            continue
        if len({(e["job"]["namespace"], e["job"]["name"]) for e in ordered}) != 1:
            continue
        # Bước 3: đọc cạnh cấp cột trong outputs[].facets.columnLineage.fields của COMPLETE.
        # Dùng set nên cạnh lặp chỉ tính một lần.
        for output in ordered[1]["outputs"]:
            facet = output.get("facets", {}).get("columnLineage")
            if not facet:
                continue
            for field_name, spec in facet["fields"].items():
                target = ColumnRef(output["namespace"], output["name"], field_name)
                for source in spec["inputFields"]:
                    observed.add(ColumnEdge(
                        ColumnRef(source["namespace"], source["name"], source["field"]), target))

    # Bước 4: độ phủ = số cạnh kỳ vọng đã quan sát được / tổng số cạnh kỳ vọng.
    coverage = f"{len(expected_edges & observed)}/{len(expected_edges)}"

    # Bước 5: duyệt 2 lượt. "confirmed" chỉ đi trên cạnh quan sát thật;
    # "possible" đi trên cạnh quan sát + cạnh kỳ vọng (kể cả cạnh còn thiếu bằng chứng).
    confirmed = reachable(origin, observed)
    possible = reachable(origin, observed | expected_edges)

    # Bước 6: mỗi cột tới được (trừ cột gốc) nhận mức tác động và đường đi,
    # ưu tiên đường quan sát được.
    impacts: dict[str, str] = {}
    paths: dict[str, list[ColumnRef]] = {}
    for column, path in sorted(possible.items()):
        if column == origin:
            continue
        key = f"{column.name}/{column.field}"
        if column in confirmed:
            impacts[key] = "CONFIRMED_IMPACT"
            paths[key] = confirmed[column]
        else:
            impacts[key] = "POSSIBLE_IMPACT"
            paths[key] = path

    return ImpactResult(coverage=coverage, observed_edges=sorted(observed),
                        impacts=impacts, paths=paths)
