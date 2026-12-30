"""Stage C: snapshot validation and reconciliation against replay state."""
from .spec import SNAPSHOT_STATUSES, parse_date, validate_holder_id, validate_license_no

SNAPSHOT_SOURCE = "snapshot/baseline_snapshot.csv"
SNAP_REQUIRED = ("license_no", "type_code", "holder_id", "holder_name",
                 "contact_phone", "status", "issue_date", "valid_until", "version")


def validate_snapshot(rows, types):
    """Split raw snapshot rows into valid dicts and reject entries."""
    valid = []
    rejects = []
    seen = set()
    for r in rows:
        rn = r["row_no"]
        if r["error"]:
            rejects.append(_rej(rn, "", r["error"][0], r["error"][1]))
            continue
        d = r["data"]
        miss = None
        for c in SNAP_REQUIRED:
            if d.get(c, "") == "":
                miss = c
                break
        if miss:
            rejects.append(_rej(rn, d.get("license_no", ""), "missing_field", miss))
            continue
        lic = d["license_no"]
        if lic in seen:
            rejects.append(_rej(rn, lic, "duplicate_snapshot_row", lic))
            continue
        seen.add(lic)
        if d["status"] not in SNAPSHOT_STATUSES:
            rejects.append(_rej(rn, lic, "invalid_status", d["status"]))
            continue
        iid = parse_date(d["issue_date"])
        if iid is None:
            rejects.append(_rej(rn, lic, "invalid_date", "issue_date=" + d["issue_date"]))
            continue
        ivu = parse_date(d["valid_until"])
        if ivu is None:
            rejects.append(_rej(rn, lic, "invalid_date", "valid_until=" + d["valid_until"]))
            continue
        try:
            ver_field = int(d["version"])
        except ValueError:
            rejects.append(_rej(rn, lic, "invalid_field_value", "version=" + d["version"]))
            continue
        ver, reason = types.select(d["type_code"], iid)
        if reason:
            rejects.append(_rej(rn, lic, reason, d["type_code"]))
            continue
        reason = validate_holder_id(ver, d["holder_id"])
        if reason:
            rejects.append(_rej(rn, lic, reason, "holder_id"))
            continue
        reason = validate_license_no(ver, lic)
        if reason:
            rejects.append(_rej(rn, lic, reason, "license_no"))
            continue
        valid.append({
            "license_no": lic,
            "type_code": d["type_code"],
            "holder_id": d["holder_id"],
            "holder_name": d["holder_name"],
            "contact_phone": d["contact_phone"],
            "status": d["status"],
            "issue_date": d["issue_date"],
            "valid_until": d["valid_until"],
            "version": ver_field,
        })
    return valid, rejects


def _rej(row_no, lic, reason, detail):
    return {"source_file": SNAPSHOT_SOURCE, "row_no": row_no, "event_id": "",
            "event_time": "", "event_type": "snapshot", "license_no": lic,
            "reason_code": reason, "detail": detail}


COMPARE_FIELDS = ("holder_id", "holder_name", "contact_phone", "valid_until",
                  "type_code", "version")


def reconcile(replay_rows, snapshot_rows):
    """replay_rows: iterable of dicts with final status; snapshot_rows: valid snapshot dicts."""
    replay = {r["license_no"]: r for r in replay_rows}
    snap = {r["license_no"]: r for r in snapshot_rows}
    keys = sorted(set(replay) | set(snap))
    counts = {"matched": 0, "status_mismatch": 0, "field_mismatch": 0,
              "snapshot_missing_event": 0, "event_missing_snapshot": 0}
    diffs = []
    for k in keys:
        a = snap.get(k)
        b = replay.get(k)
        if a is not None and b is None:
            counts["snapshot_missing_event"] += 1
            diffs.append({"license_no": k, "kind": "snapshot_missing_event", "fields": [],
                          "snapshot_status": a["status"], "replay_status": ""})
            continue
        if b is not None and a is None:
            counts["event_missing_snapshot"] += 1
            diffs.append({"license_no": k, "kind": "event_missing_snapshot", "fields": [],
                          "snapshot_status": "", "replay_status": b["status"]})
            continue
        differing = []
        if a["status"] != b["status"]:
            differing.append("status")
        for f in COMPARE_FIELDS:
            if a.get(f) != b.get(f):
                differing.append(f)
        if "status" in differing:
            counts["status_mismatch"] += 1
            diffs.append({"license_no": k, "kind": "status_mismatch",
                          "fields": sorted(differing),
                          "snapshot_status": a["status"], "replay_status": b["status"]})
        elif differing:
            counts["field_mismatch"] += 1
            diffs.append({"license_no": k, "kind": "field_mismatch",
                          "fields": sorted(differing),
                          "snapshot_status": a["status"], "replay_status": b["status"]})
        else:
            counts["matched"] += 1
    counts["total_compared"] = sum(counts.values())
    return counts, diffs
