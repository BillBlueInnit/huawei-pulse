"""Strict adapter for dynamic heart-rate points. All times here are Unix milliseconds."""
import hashlib
import json
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Sample:
    key: str
    measured_ms: int
    bpm: int
    source: str
    device: str
    raw_id: str | None
    modified_ms: int | None


@dataclass
class Batch:
    samples: list[Sample] = field(default_factory=list)
    issues: set[str] = field(default_factory=set)
    rows: int = 0
    requests: int = 0
    refreshes: int = 0
    verified: float | None = None


def milliseconds(value):
    if isinstance(value, (int, str)) and str(value).isascii() and str(value).isdigit() and len(str(value)) <= 13:
        n = int(value)
        if 946684800000 <= n < 4102444800000:
            return n
    return None


def read_bpm(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):
            return None
    if isinstance(value, dict):
        value = value.get("heartRate")
    if type(value) is int and 1 <= value <= 255:
        return value
    return None


def identifier(value):
    return str(value) if type(value) in (str, int) and 0 < len(str(value)) <= 512 else None


def parse_row(row, left, right, batch):
    if not isinstance(row, dict) or not isinstance(row.get("samplePoints"), list):
        batch.issues.add("unsupported_fields")
        return
    if str(row.get("type", 7)) != "7":
        batch.issues.add("unsupported_fields")
        return
    points = row["samplePoints"]
    dynamic = [p for p in points if isinstance(p, dict) and
               str(p.get("key")) in ("2002", "DATA_POINT_DYNAMIC_HEARTRATE")]
    if not dynamic:
        batch.issues.add("unsupported_fields")
        return
    if any(not isinstance(p, dict) or str(p.get("key")) not in
           ("2002", "DATA_POINT_DYNAMIC_HEARTRATE", "2018", "2105",
            "DATA_POINT_REST_HEARTRATE", "DATA_POINT_NEW_REST_HEARTRATE") for p in points):
        batch.issues.add("unsupported_fields")
    for point in dynamic:
        when = milliseconds(point.get("startTime"))
        if "startTime" not in point and len(dynamic) == 1:
            start = milliseconds(row.get("startTime"))
            if "endTime" not in row or start == milliseconds(row["endTime"]):
                when = start
        bpm = read_bpm(point.get("value"))
        if when is None or bpm is None:
            batch.issues.add("parse_error")
            continue
        if not left <= when <= right:
            continue
        context = row | point
        device = identifier(context.get("deviceCode")) or ""
        sources = {k: identifier(context[k]) for k in ("dataSource", "healthDataSource", "deviceId")
                   if identifier(context.get(k)) is not None}
        source = json.dumps(sources, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        raw_id = identifier(row.get("dataId")) or identifier(row.get("recordId"))
        # A sample-level ID identifies one point; a parent ID may group several.
        point_id = identifier(point.get("dataId")) or identifier(point.get("recordId"))
        raw_id = point_id or raw_id
        identity = [source, device, "dynamic", raw_id]
        if not raw_id or (not point_id and ("startTime" in point or len(dynamic) > 1)):
            identity.append(when)
        key = hashlib.sha256(json.dumps(identity, ensure_ascii=True).encode()).hexdigest()
        batch.samples.append(Sample(key, when, bpm, source, device, raw_id,
                                    milliseconds(context.get("modifiedTime"))))


def parse_page(body, left, right, batch):
    groups = []
    found = False
    manifest = body.get("manifest")
    if isinstance(manifest, dict) and manifest.get("status") == "partial":
        batch.issues.add("incomplete")
    if "detailInfos" in body:
        groups.append(body["detailInfos"])
        found = True
    if "data" in body:
        found = True
        data = body["data"]
        if isinstance(data, dict):
            groups.extend(data.values())
        else:
            groups.append(data)
    if not found:
        batch.issues.add("unsupported_fields")
    for key, value in body.items():
        if key not in {"data", "detailInfos", "manifest"} and isinstance(value, (list, dict)) and value:
            batch.issues.add("unsupported_fields")
    for rows in groups:
        if not isinstance(rows, list):
            batch.issues.add("parse_error")
            continue
        batch.rows += len(rows)
        for row in rows:
            parse_row(row, left, right, batch)
    if body.get("hasMore") not in (None, False, 0) or body.get("nextPageToken") or body.get("nextCursor"):
        batch.issues.add("incomplete")

