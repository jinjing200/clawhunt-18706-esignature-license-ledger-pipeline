"""Independent reference oracle for problem 18706 (tests only; never imported by the solution).

Usage:
    python3 reference.py <input_dir> <out_summary_json>

It computes the semantic summary required by tests/test_outputs.py:
ledger counts, reconciliation counts/diff kinds, the full expected licenses table
(all 16 output columns, masked), the sorted rejects list (without free-form detail)
and reason counts.  Stdlib only, python3.9 compatible.
"""
import calendar
import csv
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from datetime import date, timedelta

USCC_CHARS = "0123456789ABCDEFGHJKLMNPQRTUWXY"
USCC_W = [1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28]
ID_W = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
ID_C = "10X98765432"

EVENT_COLUMNS = ["event_id", "event_time", "event_type", "type_code", "license_no",
                 "holder_id", "holder_name", "contact_phone", "contact_email",
                 "issue_date", "replaces", "changes"]
SNAP_COLS = ["license_no", "type_code", "holder_id", "holder_name", "contact_phone",
             "status", "issue_date", "valid_until", "version"]
EVENT_TYPES = ("issue", "change", "suspend", "reinstate", "cancel", "reissue", "renew")
CHANGE_FIELDS = ("holder_name", "contact_phone", "contact_email")
SNAP_STATUSES = ("active", "expiring_soon", "expired", "suspended", "cancelled", "superseded")
LIC_COLS = ["license_no", "type_code", "type_name", "version", "status", "issue_date",
            "valid_from", "valid_until", "replaces", "replaced_by", "holder_name",
            "holder_id", "contact_phone", "contact_email", "last_event_id", "last_event_time"]


def pdate(s):
    if not isinstance(s, str) or not re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        return None
    try:
        return date(int(s[:4]), int(s[5:7]), int(s[8:10]))
    except ValueError:
        return None


def pdt(s):
    if not isinstance(s, str) or not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$", s):
        return False
    if pdate(s[:10]) is None:
        return False
    return 0 <= int(s[11:13]) <= 23 and 0 <= int(s[14:16]) <= 59 and 0 <= int(s[17:19]) <= 59


def add_months(d, m):
    t = d.month - 1 + m
    y = d.year + t // 12
    mo = t % 12 + 1
    return date(y, mo, min(d.day, calendar.monthrange(y, mo)[1]))


def uscc_ok(s):
    if not isinstance(s, str) or len(s) != 18 or any(c not in USCC_CHARS for c in s):
        return False
    tot = sum(USCC_CHARS.index(s[i]) * USCC_W[i] for i in range(17))
    return USCC_CHARS[(31 - tot % 31) % 31] == s[17]


def id_ok(s):
    if not isinstance(s, str) or len(s) != 18 or not s[:17].isdigit():
        return False
    if s[17].upper() not in "0123456789X":
        return False
    tot = sum(int(s[i]) * ID_W[i] for i in range(17))
    return ID_C[tot % 11] == s[17].upper()


class Types(object):
    def __init__(self, path):
        self.rows = []
        with open(path, "r", encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                self.rows.append({
                    "type_code": r["type_code"].strip(), "type_name": r["type_name"].strip(),
                    "version": int(r["version"]), "effective_from": r["effective_from"].strip(),
                    "effective_to": (r.get("effective_to") or "").strip(),
                    "holder_kind": r["holder_kind"].strip(), "number_prefix": r["number_prefix"].strip(),
                    "number_length": int(r["number_length"]), "valid_months": int(r["valid_months"]),
                    "grace_days": int(r["grace_days"]), "reminder_days": int(r["reminder_days"]),
                    "holder_id_rule": r["holder_id_rule"].strip()})

    def select(self, code, d):
        iso = d if isinstance(d, str) else d.isoformat()
        rs = [r for r in self.rows if r["type_code"] == code]
        if not rs:
            return None, "unknown_license_type"
        ok = [r for r in rs if r["effective_from"] <= iso and (not r["effective_to"] or iso <= r["effective_to"])]
        if not ok:
            return None, "no_applicable_type_version"
        ok.sort(key=lambda r: (r["effective_from"], r["version"]))
        return ok[-1], None


def check_holder(ver, hid):
    if ver["holder_id_rule"] == "uscc":
        return None if uscc_ok(hid) else "invalid_holder_id"
    if ver["holder_id_rule"] == "idcard":
        return None if id_ok(hid) else "invalid_holder_id"
    return "invalid_holder_id"


def check_license(ver, no):
    if not isinstance(no, str) or not no:
        return "missing_field"
    prefs = [p for p in ver["number_prefix"].split("|") if p]
    if ver["holder_kind"] == "org":
        if not uscc_ok(no):
            return "invalid_license_no"
        if prefs and not any(no.startswith(p) for p in prefs):
            return "license_no_prefix_mismatch"
        return None
    if not prefs:
        return "invalid_license_no"
    pref = prefs[0]
    if not no.startswith(pref) or not no[len(pref):].isdigit() or len(no) != ver["number_length"]:
        return "invalid_license_no"
    return None


def mask(rules, field, v):
    if v is None or v == "":
        return ""
    r = rules["rules"][field]
    m = rules.get("mask_char", "*")
    op = r["op"]
    if op == "keep_first":
        return v[:int(r["keep"])] + m * int(r["tail"])
    if op == "keep_edges":
        p, s = int(r["prefix"]), int(r["suffix"])
        if len(v) > p + s:
            return v[:p] + m * (len(v) - p - s) + (v[len(v) - s:] if s else "")
        return m * len(v)
    if op == "email_local":
        k, n = int(r["keep_local_first"]), int(r["local_mask_len"])
        if "@" in v:
            loc, dom = v.split("@", 1)
            return loc[:k] + m * n + "@" + dom
        return v[:k] + m * n
    raise ValueError(op)


def parse_changes(fmt, text):
    """Return (changes, err, syntax)."""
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
            k, v = k.strip(), v.strip()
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
    return clean_changes(obj)


def clean_changes(obj):
    out = {}
    for k, v in obj.items():
        if k not in CHANGE_FIELDS:
            return None, "unknown_change_field:%s" % k, False
        if not isinstance(v, str) or v.strip() == "":
            return None, "empty_change_value:%s" % k, False
        out[k] = v.strip()
    return out, None, False


def ev_from_obj(obj):
    ev = {k: "" for k in EVENT_COLUMNS}
    for k in EVENT_COLUMNS:
        if k == "changes":
            continue
        v = obj.get(k)
        ev[k] = v.strip() if isinstance(v, str) else ("" if v is None else str(v))
    ch = obj.get("changes")
    if ch is None or ch == "" or ch == {}:
        ev["changes"] = None
        return ev, None, False
    if isinstance(ch, str):
        c, err, syn = parse_changes("json", ch)
        if err:
            return ev, err, syn
        ev["changes"] = c
        return ev, None, False
    c, err, syn = clean_changes(ch)
    if err:
        return ev, err, syn
    ev["changes"] = c
    return ev, None, False


def check_event(ev, seen, rel, rown, ch_err):
    if ch_err is not None:
        err, syn = ch_err
        return {"source_file": rel, "row_no": rown, "ok": False,
                "reason": "malformed_record" if syn else "invalid_change_field",
                "detail": ("changes:" + err) if syn else err, "ev": ev, "registers": False}
    if ev.get("changes") is not None and not isinstance(ev.get("changes"), dict):
        return {"source_file": rel, "row_no": rown, "ok": False, "reason": "invalid_change_field",
                "detail": "changes_not_object", "ev": ev, "registers": False}
    if ev["event_id"] == "":
        return {"source_file": rel, "row_no": rown, "ok": False, "reason": "missing_field",
                "detail": "event_id", "ev": ev, "registers": False}
    if ev["event_id"] in seen:
        return {"source_file": rel, "row_no": rown, "ok": False, "reason": "duplicate_event_id",
                "detail": ev["event_id"], "ev": ev, "registers": False}
    seen.add(ev["event_id"])
    for k in ("event_time", "event_type", "license_no"):
        if ev[k] == "":
            return {"source_file": rel, "row_no": rown, "ok": False, "reason": "missing_field",
                    "detail": k, "ev": ev, "registers": True}
    if not pdt(ev["event_time"]):
        return {"source_file": rel, "row_no": rown, "ok": False, "reason": "invalid_datetime",
                "detail": ev["event_time"], "ev": ev, "registers": True}
    if ev["event_type"] not in EVENT_TYPES:
        return {"source_file": rel, "row_no": rown, "ok": False, "reason": "unknown_event_type",
                "detail": ev["event_type"], "ev": ev, "registers": True}
    et = ev["event_type"]
    if et == "issue":
        for k in ("type_code", "holder_id", "holder_name", "contact_phone", "contact_email", "issue_date"):
            if ev[k] == "":
                return {"source_file": rel, "row_no": rown, "ok": False, "reason": "missing_field",
                        "detail": k, "ev": ev, "registers": True}
        if pdate(ev["issue_date"]) is None:
            return {"source_file": rel, "row_no": rown, "ok": False, "reason": "invalid_date",
                    "detail": ev["issue_date"], "ev": ev, "registers": True}
    elif et == "change":
        if not ev.get("changes"):
            return {"source_file": rel, "row_no": rown, "ok": False, "reason": "missing_field",
                    "detail": "changes", "ev": ev, "registers": True}
    elif et in ("reissue", "renew"):
        for k in ("replaces", "issue_date"):
            if ev[k] == "":
                return {"source_file": rel, "row_no": rown, "ok": False, "reason": "missing_field",
                        "detail": k, "ev": ev, "registers": True}
        if pdate(ev["issue_date"]) is None:
            return {"source_file": rel, "row_no": rown, "ok": False, "reason": "invalid_date",
                    "detail": ev["issue_date"], "ev": ev, "registers": True}
    return {"source_file": rel, "row_no": rown, "ok": True, "ev": ev, "registers": True}


def ingest(input_dir):
    evdir = os.path.join(input_dir, "events")
    files = []
    for root, dirs, names in os.walk(evdir):
        dirs.sort()
        for n in sorted(names):
            ext = n.rsplit(".", 1)[-1].lower() if "." in n else ""
            if ext in ("jsonl", "csv", "psv", "xml"):
                full = os.path.join(root, n)
                files.append((os.path.relpath(full, input_dir).replace(os.sep, "/"), full, ext))
    files.sort(key=lambda x: x[0])
    seen = set()
    entries = []
    file_meta = []
    for rel, full, fmt in files:
        start = len(entries)
        recs = []
        if fmt == "jsonl":
            rown = 0
            for line in open(full, "r", encoding="utf-8").read().split("\n"):
                if line.strip() == "":
                    continue
                rown += 1
                try:
                    obj = json.loads(line)
                except Exception:
                    recs.append({"source_file": rel, "row_no": rown, "ok": False, "reason": "malformed_record",
                                 "detail": "json", "ev": None, "registers": False})
                    continue
                if not isinstance(obj, dict):
                    recs.append({"source_file": rel, "row_no": rown, "ok": False, "reason": "malformed_record",
                                 "detail": "json_not_object", "ev": None, "registers": False})
                    continue
                ev, err, syn = ev_from_obj(obj)
                ch_err = (err, syn) if err else None
                recs.append(check_event(ev, seen, rel, rown, ch_err))
        elif fmt in ("csv", "psv"):
            lines = open(full, "r", encoding="utf-8", newline="").read().split("\n")
            while lines and lines[-1] == "":
                lines.pop()
            if not lines:
                recs.append({"source_file": rel, "row_no": 0, "ok": False, "reason": "malformed_record",
                             "detail": "empty_file", "ev": None, "registers": False})
            else:
                if fmt == "csv":
                    header = next(csv.reader([lines[0]]))
                    body = list(csv.reader(lines[1:]))
                else:
                    header = lines[0].split("|")
                    body = [l.split("|") for l in lines[1:]]
                header = [h.strip() for h in header]
                if any(c not in header for c in EVENT_COLUMNS):
                    recs.append({"source_file": rel, "row_no": 0, "ok": False, "reason": "malformed_record",
                                 "detail": "bad_header", "ev": None, "registers": False})
                else:
                    idx = {c: header.index(c) for c in EVENT_COLUMNS}
                    rown = 0
                    for raw in body:
                        if len(raw) == 0 or (len(raw) == 1 and raw[0].strip() == ""):
                            continue
                        rown += 1
                        if len(raw) != len(header):
                            recs.append({"source_file": rel, "row_no": rown, "ok": False, "reason": "malformed_record",
                                         "detail": "bad_row_width", "ev": None, "registers": False})
                            continue
                        ev = {k: raw[idx[k]].strip() for k in EVENT_COLUMNS if k != "changes"}
                        ev["changes"] = None
                        c, err, syn = parse_changes(fmt, raw[idx["changes"]])
                        if err:
                            recs.append(check_event(ev, seen, rel, rown, (err, syn)))
                        else:
                            ev["changes"] = c
                            recs.append(check_event(ev, seen, rel, rown, None))
        else:
            try:
                root = ET.parse(full).getroot()
            except Exception:
                recs.append({"source_file": rel, "row_no": 0, "ok": False, "reason": "malformed_record",
                             "detail": "xml_parse", "ev": None, "registers": False})
                root = None
            if root is not None:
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
                        recs.append({"source_file": rel, "row_no": rown, "ok": False, "reason": "malformed_record",
                                     "detail": "xml_event_json", "ev": None, "registers": False})
                        continue
                    ev, err, syn = ev_from_obj(obj)
                    ch_err = (err, syn) if err else None
                    recs.append(check_event(ev, seen, rel, rown, ch_err))
        entries.extend(recs)
        file_meta.append({"path": rel, "records": len(entries) - start})
    return entries, file_meta


def replay(types, entries, as_of_iso):
    recs = {}
    rej = []
    accepted = 0
    wm = None
    active = [e for e in entries if e["ok"] and e["ev"]["event_time"][:10] <= as_of_iso]
    after = [e for e in entries if e["ok"] and e["ev"]["event_time"][:10] > as_of_iso]
    active.sort(key=lambda e: (e["ev"]["event_time"], e["ev"]["event_id"]))
    for e in active:
        ev = e["ev"]
        et = ev["event_type"]
        lic = ev["license_no"]
        reason = None
        if et == "issue":
            ver, reason = types.select(ev["type_code"], ev["issue_date"])
            if not reason:
                reason = check_holder(ver, ev["holder_id"]) or check_license(ver, lic)
            if not reason and lic in recs:
                reason = "cancelled_number_reuse" if recs[lic]["status"] == "cancelled" else "duplicate_license_no"
            if not reason:
                d = pdate(ev["issue_date"])
                recs[lic] = {
                    "license_no": lic, "type_code": ev["type_code"], "type_name": ver["type_name"],
                    "version": ver["version"], "holder_kind": ver["holder_kind"],
                    "holder_id": ev["holder_id"], "holder_name": ev["holder_name"],
                    "contact_phone": ev["contact_phone"], "contact_email": ev["contact_email"],
                    "status": "active", "issue_date": ev["issue_date"], "valid_from": ev["issue_date"],
                    "valid_until": add_months(d, ver["valid_months"]).toordinal() - 1,
                    "replaces": ev.get("replaces") or "", "replaced_by": "",
                    "last_event_id": ev["event_id"], "last_event_time": ev["event_time"],
                    "grace_days": ver["grace_days"], "reminder_days": ver["reminder_days"]}
        elif et == "change":
            r = recs.get(lic)
            if r is None:
                reason = "license_not_found"
            elif r["status"] != "active":
                reason = "illegal_transition"
            else:
                r.update(ev["changes"])
                r["last_event_id"], r["last_event_time"] = ev["event_id"], ev["event_time"]
        elif et == "suspend":
            r = recs.get(lic)
            if r is None:
                reason = "license_not_found"
            elif r["status"] != "active":
                reason = "illegal_transition"
            else:
                r["status"] = "suspended"
                r["last_event_id"], r["last_event_time"] = ev["event_id"], ev["event_time"]
        elif et == "reinstate":
            r = recs.get(lic)
            if r is None:
                reason = "license_not_found"
            elif r["status"] != "suspended":
                reason = "illegal_transition"
            else:
                r["status"] = "active"
                r["last_event_id"], r["last_event_time"] = ev["event_id"], ev["event_time"]
        elif et == "cancel":
            r = recs.get(lic)
            if r is None:
                reason = "license_not_found"
            elif r["status"] not in ("active", "suspended"):
                reason = "illegal_transition"
            else:
                r["status"] = "cancelled"
                r["last_event_id"], r["last_event_time"] = ev["event_id"], ev["event_time"]
        else:  # reissue / renew
            old = recs.get(ev["replaces"])
            if old is None:
                reason = "license_not_found"
            elif old["status"] != "active":
                reason = "illegal_transition"
            elif ev["type_code"] and ev["type_code"] != old["type_code"]:
                reason = "type_mismatch"
            elif et == "renew" and pdate(ev["event_time"][:10]) > date.fromordinal(old["valid_until"]) + timedelta(days=old["grace_days"]):
                reason = "renew_beyond_grace"
            elif lic == ev["replaces"]:
                reason = "duplicate_license_no"
            elif lic in recs:
                reason = "cancelled_number_reuse" if recs[lic]["status"] == "cancelled" else "duplicate_license_no"
            else:
                ver, reason = types.select(old["type_code"], ev["issue_date"])
                hid = ev.get("holder_id") or old["holder_id"]
                if not reason:
                    reason = check_holder(ver, hid) or check_license(ver, lic)
                if not reason:
                    d = pdate(ev["issue_date"])
                    recs[lic] = {
                        "license_no": lic, "type_code": old["type_code"], "type_name": ver["type_name"],
                        "version": ver["version"], "holder_kind": ver["holder_kind"],
                        "holder_id": hid, "holder_name": ev.get("holder_name") or old["holder_name"],
                        "contact_phone": ev.get("contact_phone") or old["contact_phone"],
                        "contact_email": ev.get("contact_email") or old["contact_email"],
                        "status": "active", "issue_date": ev["issue_date"], "valid_from": ev["issue_date"],
                        "valid_until": add_months(d, ver["valid_months"]).toordinal() - 1,
                        "replaces": ev["replaces"], "replaced_by": "",
                        "last_event_id": ev["event_id"], "last_event_time": ev["event_time"],
                        "grace_days": ver["grace_days"], "reminder_days": ver["reminder_days"]}
                    old["status"] = "superseded"
                    old["replaced_by"] = lic
                    old["last_event_id"], old["last_event_time"] = ev["event_id"], ev["event_time"]
        if reason is None:
            accepted += 1
            key = (ev["event_time"], ev["event_id"])
            if wm is None or key > wm:
                wm = key
        else:
            rej.append({"source_file": e["source_file"], "row_no": e["row_no"], "event_id": ev["event_id"],
                        "event_time": ev["event_time"], "event_type": ev["event_type"],
                        "license_no": lic, "reason_code": reason})
    return recs, rej, accepted, len(after), wm


def final_status(r, as_of):
    if r["status"] in ("cancelled", "superseded", "suspended"):
        return r["status"]
    vu = date.fromordinal(r["valid_until"])
    if vu < as_of:
        return "expired"
    if (vu - as_of).days <= r["reminder_days"]:
        return "expiring_soon"
    return "active"


def read_snapshot(input_dir):
    path = os.path.join(input_dir, "snapshot", "baseline_snapshot.csv")
    if not os.path.isfile(path):
        return []
    lines = open(path, "r", encoding="utf-8", newline="").read().split("\n")
    while lines and lines[-1] == "":
        lines.pop()
    if not lines:
        return []
    header = [h.strip() for h in next(csv.reader([lines[0]]))]
    if any(c not in header for c in SNAP_COLS):
        return [{"row_no": 0, "data": {}, "error": ("malformed_record", "bad_header")}]
    idx = {c: header.index(c) for c in SNAP_COLS}
    rows = []
    rown = 0
    for raw in csv.reader(lines[1:]):
        if len(raw) == 0 or (len(raw) == 1 and raw[0].strip() == ""):
            continue
        rown += 1
        if len(raw) != len(header):
            rows.append({"row_no": rown, "data": {}, "error": ("malformed_record", "bad_row_width")})
            continue
        rows.append({"row_no": rown, "data": {c: raw[idx[c]].strip() for c in SNAP_COLS}, "error": None})
    return rows


def snapshot_valid(types, rows):
    valid, rej, seen = [], [], set()
    for r in rows:
        rn = r["row_no"]
        if r["error"]:
            rej.append({"source_file": "snapshot/baseline_snapshot.csv", "row_no": rn, "event_id": "",
                        "event_time": "", "event_type": "snapshot", "license_no": "", "reason_code": r["error"][0]})
            continue
        d = r["data"]
        miss = None
        for c in SNAP_COLS:
            if c != "version" and d.get(c, "") == "":
                miss = c
                break
        if d.get("version", "") == "":
            miss = miss or "version"
        if miss:
            rej.append({"source_file": "snapshot/baseline_snapshot.csv", "row_no": rn, "event_id": "",
                        "event_time": "", "event_type": "snapshot", "license_no": d.get("license_no", ""),
                        "reason_code": "missing_field", "detail": miss})
            continue
        lic = d["license_no"]
        if lic in seen:
            rej.append({"source_file": "snapshot/baseline_snapshot.csv", "row_no": rn, "event_id": "",
                        "event_time": "", "event_type": "snapshot", "license_no": lic,
                        "reason_code": "duplicate_snapshot_row"})
            continue
        seen.add(lic)
        code = None
        if d["status"] not in SNAP_STATUSES:
            code = "invalid_status"
        elif pdate(d["issue_date"]) is None or pdate(d["valid_until"]) is None:
            code = "invalid_date"
        else:
            try:
                int(d["version"])
            except ValueError:
                code = "invalid_field_value"
        if code is None:
            ver, why = types.select(d["type_code"], pdate(d["issue_date"]))
            if why:
                code = why
            else:
                code = check_holder(ver, d["holder_id"]) or check_license(ver, lic)
        if code:
            rej.append({"source_file": "snapshot/baseline_snapshot.csv", "row_no": rn, "event_id": "",
                        "event_time": "", "event_type": "snapshot", "license_no": lic, "reason_code": code})
            continue
        valid.append({"license_no": lic, "type_code": d["type_code"], "holder_id": d["holder_id"],
                      "holder_name": d["holder_name"], "contact_phone": d["contact_phone"],
                      "status": d["status"], "issue_date": d["issue_date"], "valid_until": d["valid_until"],
                      "version": int(d["version"])})
    return valid, rej


def compute_summary(input_dir):
    types = Types(os.path.join(input_dir, "spec", "license_types.csv"))
    masking = json.load(open(os.path.join(input_dir, "spec", "masking_rules.json"), "r", encoding="utf-8"))
    ref_s = open(os.path.join(input_dir, "spec", "reference_date.txt"), "r", encoding="utf-8").read().strip()
    as_of = pdate(ref_s)
    if as_of is None:
        raise ValueError("bad reference date")
    as_of_iso = as_of.isoformat()
    entries, file_meta = ingest(input_dir)
    recs, replay_rej, accepted, after, wm = replay(types, entries, as_of_iso)
    ingest_rej = [e for e in entries if not e["ok"]]
    snap_rows = read_snapshot(input_dir)
    snap_valid, snap_rej = snapshot_valid(types, snap_rows)

    rejects = []
    for e in ingest_rej:
        rejects.append({"source_file": e["source_file"], "row_no": e["row_no"], "event_id": e["ev"]["event_id"] if e["ev"] else "",
                        "event_time": e["ev"]["event_time"] if e["ev"] else "",
                        "event_type": e["ev"]["event_type"] if e["ev"] else "",
                        "license_no": e["ev"]["license_no"] if e["ev"] else "", "reason_code": e["reason"]})
    rejects.extend(replay_rej)
    rejects.extend(snap_rej)
    rejects.sort(key=lambda r: (r["source_file"], r["row_no"], r["event_id"]))

    lic_rows = []
    replay_view = {}
    for lic in sorted(recs):
        r = recs[lic]
        st = final_status(r, as_of)
        vu = date.fromordinal(r["valid_until"]).isoformat()
        replay_view[lic] = {"type_code": r["type_code"], "version": r["version"], "holder_id": r["holder_id"],
                            "holder_name": r["holder_name"], "contact_phone": r["contact_phone"],
                            "valid_until": vu, "status": st}
        lic_rows.append([lic, r["type_code"], r["type_name"], str(r["version"]), st, r["issue_date"],
                         r["valid_from"], vu, r["replaces"], r["replaced_by"],
                         mask(masking, "holder_name", r["holder_name"]),
                         mask(masking, "holder_id", r["holder_id"]),
                         mask(masking, "contact_phone", r["contact_phone"]),
                         mask(masking, "contact_email", r["contact_email"]),
                         r["last_event_id"], r["last_event_time"]])
    snap_view = {s["license_no"]: s for s in snap_valid}
    counts = {"matched": 0, "status_mismatch": 0, "field_mismatch": 0,
              "snapshot_missing_event": 0, "event_missing_snapshot": 0}
    diff_kinds = {}
    diff_fields = {}
    for lic in sorted(set(replay_view) | set(snap_view)):
        a, b = snap_view.get(lic), replay_view.get(lic)
        if a is not None and b is None:
            counts["snapshot_missing_event"] += 1
            diff_kinds[lic] = "snapshot_missing_event"
            diff_fields[lic] = []
            continue
        if b is not None and a is None:
            counts["event_missing_snapshot"] += 1
            diff_kinds[lic] = "event_missing_snapshot"
            diff_fields[lic] = []
            continue
        diffs = []
        if a["status"] != b["status"]:
            diffs.append("status")
        for f in ("holder_id", "holder_name", "contact_phone", "valid_until", "type_code", "version"):
            if a.get(f) != b.get(f):
                diffs.append(f)
        if "status" in diffs:
            counts["status_mismatch"] += 1
            diff_kinds[lic] = "status_mismatch"
            diff_fields[lic] = sorted(diffs)
        elif diffs:
            counts["field_mismatch"] += 1
            diff_kinds[lic] = "field_mismatch"
            diff_fields[lic] = sorted(diffs)
        else:
            counts["matched"] += 1
    counts["total_compared"] = sum(counts.values())

    ledger = {"events_total": len(entries), "events_accepted": accepted,
              "events_rejected": len(ingest_rej) + len(replay_rej), "events_after_as_of": after,
              "snapshot_rows_total": len(snap_rows), "snapshot_rows_valid": len(snap_valid),
              "snapshot_rows_rejected": len(snap_rej), "replay_licenses": len(recs)}
    conservation = {
        "events_identity": ledger["events_total"] == ledger["events_accepted"] + ledger["events_rejected"] + ledger["events_after_as_of"],
        "snapshot_identity": ledger["snapshot_rows_valid"] == counts["matched"] + counts["status_mismatch"] + counts["field_mismatch"] + counts["snapshot_missing_event"],
        "replay_identity": ledger["replay_licenses"] == counts["matched"] + counts["status_mismatch"] + counts["field_mismatch"] + counts["event_missing_snapshot"],
        "snapshot_total_identity": ledger["snapshot_rows_total"] == ledger["snapshot_rows_valid"] + ledger["snapshot_rows_rejected"],
    }
    conservation["ok"] = all(conservation.values())
    reason_counts = {}
    for r in rejects:
        reason_counts[r["reason_code"]] = reason_counts.get(r["reason_code"], 0) + 1
    status_counts = {}
    for row in lic_rows:
        status_counts[row[4]] = status_counts.get(row[4], 0) + 1
    return {
        "as_of": as_of_iso,
        "ledger": ledger,
        "counts": counts,
        "conservation": conservation,
        "licenses": lic_rows,
        "rejects": [{"source_file": r["source_file"], "row_no": r["row_no"], "event_id": r["event_id"],
                     "event_time": r["event_time"], "event_type": r["event_type"],
                     "license_no": r["license_no"], "reason_code": r["reason_code"]} for r in rejects],
        "reason_counts": reason_counts,
        "status_counts": status_counts,
        "diff_kinds": diff_kinds,
        "diff_fields": diff_fields,
        "watermark": {"event_time": wm[0], "event_id": wm[1]} if wm else None,
        "processed_files": [{"path": m["path"], "records": m["records"]} for m in file_meta],
    }


if __name__ == "__main__":
    summary = compute_summary(sys.argv[1])
    with open(sys.argv[2], "w", encoding="utf-8") as fh:
        fh.write(json.dumps(summary, ensure_ascii=False))
        fh.write("\n")
    print("summary written:", sys.argv[2], "licenses", len(summary["licenses"]), "rejects", len(summary["rejects"]))
