"""数据文件工具：解析上传的 CSV / Excel，做统计、筛选、汇总。"""
import base64
import csv
import io

from app import config as app_config
from app.services.tools.registry import Tool, ToolError, ToolParam

_ALLOWED_EXTENSIONS = {".csv", ".xlsx"}
_FILTER_OPERATORS = {"eq", "ne", "contains", "gt", "ge", "lt", "le"}
_AGGREGATIONS = {"count", "sum", "mean", "min", "max"}
_RESULT_ROW_LIMIT = 100


def _decode_content(content_base64: str) -> bytes:
    text = (content_base64 or "").strip()
    if text.startswith("data:") and "," in text:
        text = text.split(",", 1)[1]
    try:
        return base64.b64decode(text)
    except Exception:
        raise ToolError("content_base64 不是合法的 Base64 内容")


def _parse_csv(data: bytes) -> tuple[list[str], list[dict]]:
    text = None
    for encoding in ("utf-8-sig", "gb18030", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ToolError("CSV 解码失败")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ToolError("CSV 缺少表头")
    headers = [str(h).strip() for h in reader.fieldnames if h is not None]
    rows: list[dict] = []
    for index, row in enumerate(reader, start=1):
        if index > app_config.TOOL_FILE_MAX_ROWS:
            raise ToolError(f"文件行数超过限制（最多 {app_config.TOOL_FILE_MAX_ROWS} 行）")
        if all((value is None or str(value).strip() == "") for value in row.values()):
            continue
        clean_row = {}
        for key, value in row.items():
            if key is None:
                continue
            clean_row[str(key).strip()] = value
        rows.append(clean_row)
    return headers, rows


def _parse_xlsx(data: bytes) -> tuple[list[str], list[dict]]:
    try:
        from openpyxl import load_workbook
    except ImportError:
        raise ToolError("服务端缺少 openpyxl，无法解析 Excel 文件")
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise ToolError("Excel 文件解析失败")

    try:
        sheet = workbook.active
        rows_iter = sheet.iter_rows(values_only=True)
        try:
            header_row = next(rows_iter)
        except StopIteration:
            raise ToolError("Excel 文件为空")
        headers = [
            str(cell).strip() if cell is not None else f"col{index}"
            for index, cell in enumerate(header_row, start=1)
        ]
        rows: list[dict] = []
        for index, values in enumerate(rows_iter, start=1):
            if index > app_config.TOOL_FILE_MAX_ROWS:
                raise ToolError(f"文件行数超过限制（最多 {app_config.TOOL_FILE_MAX_ROWS} 行）")
            if values is None or all(value is None for value in values):
                continue
            row = {}
            for col_index, header in enumerate(headers):
                row[header] = values[col_index] if col_index < len(values) else None
            rows.append(row)
        return headers, rows
    finally:
        workbook.close()


def _action_profile(filename: str, headers: list[str], rows: list[dict]) -> dict:
    return {
        "filename": filename,
        "action": "profile",
        "row_count": len(rows),
        "column_count": len(headers),
        "columns": headers,
        "preview": rows[:5],
        "summary": f"文件 {filename}：{len(rows)} 行 × {len(headers)} 列，列：{', '.join(headers[:15])}",
    }


def _action_filter(
    filename: str,
    headers: list[str],
    rows: list[dict],
    args: dict,
) -> dict:
    column = (args.get("column") or "").strip()
    if not column:
        raise ToolError("action=filter 需要提供 column")
    if column not in headers:
        raise ToolError(f"列不存在: {column}")
    operator = (args.get("operator") or "eq").strip().lower()
    if operator not in _FILTER_OPERATORS:
        raise ToolError(f"不支持的 operator: {operator}（支持 eq/ne/contains/gt/ge/lt/le）")
    target = args.get("value")

    def _match(cell) -> bool:
        cell_str = "" if cell is None else str(cell)
        target_str = "" if target is None else str(target)
        if operator == "eq":
            return cell_str == target_str
        if operator == "ne":
            return cell_str != target_str
        if operator == "contains":
            return target_str in cell_str
        try:
            left = float(cell)
            right = float(target)
        except (TypeError, ValueError):
            raise ToolError(f"operator={operator} 需要数值列与数值 value")
        if operator == "gt":
            return left > right
        if operator == "ge":
            return left >= right
        if operator == "lt":
            return left < right
        return left <= right

    matched = [row for row in rows if _match(row.get(column))]
    display = matched[:_RESULT_ROW_LIMIT]
    return {
        "filename": filename,
        "action": "filter",
        "column": column,
        "operator": operator,
        "value": target,
        "matched_count": len(matched),
        "rows": display,
        "truncated": len(matched) > len(display),
        "summary": f"按 {column} {operator} {target} 筛选命中 {len(matched)} 行",
    }


def _action_aggregate(
    filename: str,
    headers: list[str],
    rows: list[dict],
    args: dict,
) -> dict:
    agg = (args.get("agg") or "count").strip().lower()
    if agg not in _AGGREGATIONS:
        raise ToolError("agg 仅支持 count/sum/mean/min/max")
    column = (args.get("column") or "").strip()
    group_by = (args.get("group_by") or "").strip() or None

    if group_by and group_by not in headers:
        raise ToolError(f"分组列不存在: {group_by}")
    if agg != "count":
        if not column:
            raise ToolError(f"agg={agg} 需要提供 column")
        if column not in headers:
            raise ToolError(f"列不存在: {column}")

    groups: dict[str, list[dict]] = {}
    for row in rows:
        key = str(row.get(group_by)) if group_by else "all"
        groups.setdefault(key, []).append(row)

    results = []
    for key, group_rows in groups.items():
        if agg == "count":
            value = len(group_rows)
        else:
            numbers = []
            for row in group_rows:
                try:
                    numbers.append(float(row.get(column)))
                except (TypeError, ValueError):
                    continue
            if not numbers:
                value = None
            elif agg == "sum":
                value = round(sum(numbers), 4)
            elif agg == "mean":
                value = round(sum(numbers) / len(numbers), 4)
            elif agg == "min":
                value = min(numbers)
            else:
                value = max(numbers)
        results.append({
            "group": key if group_by else None,
            "value": value,
            "count": len(group_rows),
        })

    return {
        "filename": filename,
        "action": "aggregate",
        "aggregate": agg,
        "column": column or None,
        "group_by": group_by,
        "results": results,
        "summary": f"按 {group_by or '全部'} 汇总 {agg}，共 {len(results)} 组",
    }


def _run(args: dict, context: dict) -> dict:
    filename = (args.get("filename") or "").strip()
    if not filename:
        raise ToolError("filename 不能为空")
    lower_name = filename.lower()
    ext = "." + lower_name.rsplit(".", 1)[-1] if "." in lower_name else ""
    if ext == ".xls":
        raise ToolError("不支持老版 .xls 格式，请另存为 .xlsx 或 .csv 后重试")
    if ext not in _ALLOWED_EXTENSIONS:
        raise ToolError("仅支持 .csv 或 .xlsx 文件")

    raw = _decode_content(args.get("content_base64") or "")
    if not raw:
        raise ToolError("文件内容为空")
    if len(raw) > app_config.TOOL_FILE_MAX_BYTES:
        raise ToolError(
            f"文件大小超过限制（最大 {app_config.TOOL_FILE_MAX_BYTES} 字节）"
        )

    if ext == ".csv":
        headers, rows = _parse_csv(raw)
    else:
        headers, rows = _parse_xlsx(raw)

    action = (args.get("action") or "profile").strip().lower()
    if action == "profile":
        return _action_profile(filename, headers, rows)
    if action == "filter":
        return _action_filter(filename, headers, rows, args)
    if action == "aggregate":
        return _action_aggregate(filename, headers, rows, args)
    raise ToolError("action 仅支持 profile / filter / aggregate")


TOOL = Tool(
    name="data_file",
    description="解析 CSV/Excel（.csv / .xlsx）文件内容，做统计、筛选、汇总",
    params=[
        ToolParam("filename", "string", True, "文件名（仅支持 .csv / .xlsx）"),
        ToolParam("content_base64", "string", True, "文件内容的 Base64 编码（可带 data URL 前缀）"),
        ToolParam("action", "string", False, "操作：profile（默认，概览）/ filter（筛选）/ aggregate（汇总）"),
        ToolParam("column", "string", False, "filter / aggregate 的目标列名"),
        ToolParam(
            "operator",
            "string",
            False,
            "filter 比较符：eq/ne/contains/gt/ge/lt/le（默认 eq）",
        ),
        ToolParam("value", "any", False, "filter 的目标值"),
        ToolParam("group_by", "string", False, "aggregate 的分组列名（可选，不传则整体汇总）"),
        ToolParam("agg", "string", False, "aggregate 聚合方式：count/sum/mean/min/max（默认 count）"),
    ],
    handler=_run,
    timeout=app_config.TOOL_DATA_FILE_TIMEOUT,
)
