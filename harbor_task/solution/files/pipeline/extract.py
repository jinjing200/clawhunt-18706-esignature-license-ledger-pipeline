"""Stage A: extract + normalize (as-of independent ingestion).

Reads the four supported event encodings and the baseline snapshot.
Never reads the clock, never touches network; stdlib only.
"""
import csv
import json
import os
import xml.etree.ElementTree as ET

from .spec import CHANGE_FIELDS, EVENT_TYPES, parse_date, valid_datetime

EVENT_COLUMNS = ["event_id", "event_time", "event_type", "type_code", "license_no",
                 "holder_id", "holder_name", "contact_phone", "contact_email",
                 "issue_date", "replaces", "changes"]

SNAPSHOT_COLUMNS = ["license_no", "type_code", "holder_id", "holder_name",
                    "contact_phone", "status", "issue_date", "valid_until", "version"]

EVENT_FORMATS = ("jsonl", "csv", "psv", "xml")


def relpath_posix(path, base):
    return os.path.relpath(path, base).replace(os.sep, "/")


def list_event_files(input_dir):
    ev_dir = os.path.join(input_dir, "events")
    found = []
    if not os.path.isdir(ev_dir):
        return found
    for root, dirs, files in os.walk(ev_dir):
        dirs.sort()
        for name in sorted(files):
            ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
            if ext not in EVENT_FORMATS:
                continue
            full = os.path.join(root, name)
            rel = relpath_posix(full, input_dir)
            found.append((rel, full, ext))
    found.sort(key=lambda x: x[0])
    return found


def _reject(rel, rown, ev, reason, detail):
    out = {"source_file": rel, "row_no": rown, "ok": False, "reason": reason,
           "detail": detail, "registers_id": False}
    out["event_id"] = ev.get("event_id", "") if ev else ""
    out["event_time"] = ev.get("event_time", "") if ev else ""
    out["event_type"] = ev.get("event_type", "") if ev else ""
    out["license_no"] = ev.get("license_no", "") if ev else ""
    if ev is not None:
        out["event"] = ev
    return out


def _blank_event():
    ev = {}
    for k in EVENT_COLUMNS:
        ev[k] = None if k == "changes" else ""
    return ev


def _clean_changes(obj):
    """Return (changes_dict_or_None, err_or_None, syntactic_bool)."""
    if obj is None:
        return None, None, True
    if not isinstance(obj, dict):
        return None, "changes_not_object", False
    out = {}
    for k, v in obj.items():
        if k not in CHANGE_FIELDS:
            return None, "unknown_change_field:%s" % k, False
        if not isinstance(v, str) or v.strip() == "":
            return None, "empty_change_value:%s" % k, False
        out[k] = v.strip()
    return out, None, True


def _parse_changes_text(fmt, text):
    """Return (changes, error, is_syntax_error)."""
    if text is None:
        return None, None, False
    text = text.strip()
    if text == "":
        return None, None, False
    if fmt == "psv":
        out = {}
        for seg in text.split(";"):
            if seg == "":
                continue
            if "=" not in seg:
                return None, "bad_change_segment", True
            k, v = seg.split("=", 1)
            k = k.strip()
            v = v.strip()
            if k not in CHANGE_FIELDS:
                return None, "unknown_change_field:%s" % k, False
            if v == "":
                return None, "empty_change_value:%s" % k, False
            out[k] = v
        return out, None, False
    try:
        obj = json.loads(text)
    except Exception:
        return None, "changes_json", True
    if not isinstance(obj, dict):
        return None, "changes_not_object", False
    ch, err, _ = _clean_changes(obj)
    return ch, err, False


def _check_event(ev, seen_ids, rel, rown):
    """ev is a dict with all EVENT_COLUMNS keys; changes is None or dict (or error marker)."""
    ev = dict(ev)
    for k in EVENT_COLUMNS:
        if k == "changes":
            continue
        if ev.get(k) is None:
            ev[k] = ""
        if not isinstance(ev[k], str):
            ev[k] = str(ev[k])
        ev[k] = ev[k].strip()

    marker = ev.pop("_changes_error", None)
    if marker is not None:
        err, syntax = marker
        if syntax:
            return _reject(rel, rown, ev, "malformed_record", "changes:" + err)
        return _reject(rel, rown, ev, "invalid_change_field", err)

    if ev.get("changes") is not None and not isinstance(ev.get("changes"), dict):
        return _reject(rel, rown, ev, "invalid_change_field", "changes_not_object")

    if ev["event_id"] == "":
        return _reject(rel, rown, ev, "missing_field", "event_id")
    if ev["event_id"] in seen_ids:
        return _reject(rel, rown, ev, "duplicate_event_id", ev["event_id"])
    seen_ids.add(ev["event_id"])

    for k in ("event_time", "event_type", "license_no"):
        if ev[k] == "":
            return _reject(rel, rown, ev, "missing_field", k)
    if not valid_datetime(ev["event_time"]):
        return _reject(rel, rown, ev, "invalid_datetime", ev["event_time"])
    if ev["event_type"] not in EVENT_TYPES:
        return _reject(rel, rown, ev, "unknown_event_type", ev["event_type"])

    et = ev["event_type"]
    if et == "issue":
        for k in ("type_code", "holder_id", "holder_name", "contact_phone",
                  "contact_email", "issue_date"):
            if ev[k] == "":
                return _reject(rel, rown, ev, "missing_field", k)
        if parse_date(ev["issue_date"]) is None:
            return _reject(rel, rown, ev, "invalid_date", ev["issue_date"])
    elif et == "change":
        ch = ev.get("changes")
        if ch is None or len(ch) == 0:
            return _reject(rel, rown, ev, "missing_field", "changes")
    elif et in ("reissue", "renew"):
        for k in ("replaces", "issue_date"):
            if ev[k] == "":
                return _reject(rel, rown, ev, "missing_field", k)
        if parse_date(ev["issue_date"]) is None:
            return _reject(rel, rown, ev, "invalid_date", ev["issue_date"])

    out = {"source_file": rel, "row_no": rown, "ok": True, "registers_id": True,
           "event": ev, "event_id": ev["event_id"], "event_time": ev["event_time"],
           "event_type": ev["event_type"], "license_no": ev["license_no"]}
    return out


def _event_from_obj(obj):
    """JSON object -> event dict; returns (ev, err, syntax)."""
    ev = _blank_event()
    for k in EVENT_COLUMNS:
        if k == "changes":
            continue
        v = obj.get(k)
        ev[k] = v.strip() if isinstance(v, str) else ("" if v is None else str(v))
    ch_raw = obj.get("changes")
    if ch_raw is None or ch_raw == "" or ch_raw == {}:
        ev["changes"] = None
        return ev, None, False
    if isinstance(ch_raw, str):
        ch, err, syntax = _parse_changes_text("json", ch_raw)
        if err:
            return ev, err, syntax
        ev["changes"] = ch
        return ev, None, False
    ch, err, syntax = _clean_changes(ch_raw)
    if err:
        return ev, err, syntax
    ev["changes"] = ch
    return ev, None, False


def ingest_event_file(rel, full, fmt, seen_ids):
    entries = []
    if fmt == "jsonl":
        with open(full, "r", encoding="utf-8") as fh:
            lines = fh.read().split("\n")
        rown = 0
        for line in lines:
            if line.strip() == "":
                continue
            rown += 1
            try:
                obj = json.loads(line)
            except Exception:
                entries.append(_reject(rel, rown, None, "malformed_record", "json"))
                continue
            if not isinstance(obj, dict):
                entries.append(_reject(rel, rown, None, "malformed_record", "json_not_object"))
                continue
            ev, err, syntax = _event_from_obj(obj)
            if err:
                if syntax:
                    entries.append(_reject(rel, rown, ev, "malformed_record", "changes:" + err))
                else:
                    entries.append(_reject(rel, rown, ev, "invalid_change_field", err))
                continue
            entries.append(_check_event(ev, seen_ids, rel, rown))
        return entries

    if fmt in ("csv", "psv"):
        with open(full, "r", encoding="utf-8", newline="") as fh:
            lines = fh.read().split("\n")
        while lines and lines[-1] == "":
            lines = lines[:-1]
        if not lines:
            entries.append(_reject(rel, 0, None, "malformed_record", "empty_file"))
            return entries
        if fmt == "csv":
            header = next(csv.reader([lines[0]]))
            body_rows = list(csv.reader(lines[1:]))
        else:
            header = lines[0].split("|")
            body_rows = [ln.split("|") for ln in lines[1:]]
        header = [h.strip() for h in header]
        if any(c not in header for c in EVENT_COLUMNS):
            entries.append(_reject(rel, 0, None, "malformed_record", "bad_header"))
            return entries
        idx = {c: header.index(c) for c in EVENT_COLUMNS}
        rown = 0
        for raw in body_rows:
            if len(raw) == 0 or (len(raw) == 1 and raw[0].strip() == ""):
                continue
            rown += 1
            if len(raw) != len(header):
                entries.append(_reject(rel, rown, None, "malformed_record", "bad_row_width"))
                continue
            ev = _blank_event()
            for c in EVENT_COLUMNS:
                if c != "changes":
                    ev[c] = raw[idx[c]].strip()
            ch, err, syntax = _parse_changes_text(fmt, raw[idx["changes"]])
            if err:
                if syntax:
                    entries.append(_reject(rel, rown, ev, "malformed_record", "changes:" + err))
                else:
                    entries.append(_reject(rel, rown, ev, "invalid_change_field", err))
                continue
            ev["changes"] = ch
            entries.append(_check_event(ev, seen_ids, rel, rown))
        return entries

    # xml envelope: every <event> element carries one JSON object as text
    try:
        tree = ET.parse(full)
    except Exception:
        entries.append(_reject(rel, 0, None, "malformed_record", "xml_parse"))
        return entries
    root = tree.getroot()
    rown = 0
    for el in root.iter("event"):
        rown += 1
        txt = (el.text or "").strip()
        obj = None
        if txt:
            try:
                o = json.loads(txt)
                if isinstance(o, dict):
                    obj = o
            except Exception:
                obj = None
        if obj is None:
            entries.append(_reject(rel, rown, None, "malformed_record", "xml_event_json"))
            continue
        ev, err, syntax = _event_from_obj(obj)
        if err:
            if syntax:
                entries.append(_reject(rel, rown, ev, "malformed_record", "changes:" + err))
            else:
                entries.append(_reject(rel, rown, ev, "invalid_change_field", err))
            continue
        entries.append(_check_event(ev, seen_ids, rel, rown))
    return entries


def read_snapshot(input_dir):
    """Return list of raw snapshot rows: {'row_no', 'data': {col: str}, 'error': (reason, detail) or None}."""
    path = os.path.join(input_dir, "snapshot", "baseline_snapshot.csv")
    rows = []
    if not os.path.isfile(path):
        return rows
    with open(path, "r", encoding="utf-8", newline="") as fh:
        lines = fh.read().split("\n")
    while lines and lines[-1] == "":
        lines = lines[:-1]
    if not lines:
        return rows
    header = next(csv.reader([lines[0]]))
    header = [h.strip() for h in header]
    if any(c not in header for c in SNAPSHOT_COLUMNS):
        rows.append({"row_no": 0, "data": {}, "error": ("malformed_record", "bad_header")})
        return rows
    idx = {c: header.index(c) for c in SNAPSHOT_COLUMNS}
    rown = 0
    for raw in csv.reader(lines[1:]):
        if len(raw) == 0 or (len(raw) == 1 and raw[0].strip() == ""):
            continue
        rown += 1
        if len(raw) != len(header):
            rows.append({"row_no": rown, "data": {},
                         "error": ("malformed_record", "bad_row_width")})
            continue
        data = {c: raw[idx[c]].strip() for c in SNAPSHOT_COLUMNS}
        rows.append({"row_no": rown, "data": data, "error": None})
    return rows
