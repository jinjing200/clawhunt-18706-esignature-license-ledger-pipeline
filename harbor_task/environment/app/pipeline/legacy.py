"""One-file legacy importer for the electronic licence shared ledger.

It runs end to end and writes the four files the downstream consumers read,
but it is wrong in ways the receiving departments keep reporting:

  * reads every event file in file-name order and applies events in the order
    they appear (no event_time ordering, no tie-break on event_id);
  * never filters on as_of, so future events leak into today's ledger;
  * validates nothing: bad checksums, unknown types and malformed rows are
    either crashed over or silently accepted;
  * picks the *first* license_types row of a type_code instead of the version
    in force on issue_date, and hard-codes a 36 month validity;
  * a change to a cancelled/superseded licence is applied anyway;
  * renew/reissue overwrite the old row without keeping replaces/replaced_by;
  * status is only cancelled/superseded/expired/active (never expiring_soon)
    and expiry is judged against the wall clock instead of the reference date;
  * masking ignores spec/masking_rules.json and uses a fixed '*' rule;
  * reconciliation only checks that a license_no exists on both sides and
    reports everything else as matched, so counts never conserve.
"""
import csv
import json
import os
import xml.etree.ElementTree as ET

LICENSE_COLUMNS = ["license_no", "type_code", "type_name", "version", "status",
                   "issue_date", "valid_from", "valid_until", "replaces", "replaced_by",
                   "holder_name", "holder_id", "contact_phone", "contact_email",
                   "last_event_id", "last_event_time"]
REJECT_COLUMNS = ["source_file", "row_no", "event_id", "event_time", "event_type",
                  "license_no", "reason_code", "detail"]


def _month_later(iso, months=36):
    y, m, d = int(iso[0:4]), int(iso[5:7]), int(iso[8:10])
    m += months
    y += (m - 1) // 12
    m = (m - 1) % 12 + 1
    d = min(d, [31, 29 if y % 4 == 0 and (y % 100 != 0 or y % 400 == 0) else 28, 31, 30, 31, 30,
                31, 31, 30, 31, 30, 31][m - 1])
    return "%04d-%02d-%02d" % (y, m, d)


def _rows(path):
    name = os.path.basename(path)
    text = open(path, "r", encoding="utf-8", errors="replace").read()
    if name.endswith(".jsonl"):
        for i, line in enumerate(text.split("\n"), 1):
            if line.strip():
                try:
                    yield i, json.loads(line)
                except ValueError:
                    continue
    elif name.endswith(".csv"):
        for i, row in enumerate(csv.DictReader(text.split("\n")), 1):
            yield i, row
    elif name.endswith(".psv"):
        lines = [l for l in text.split("\n") if l.strip()]
        head = lines[0].split("|")
        for i, l in enumerate(lines[1:], 1):
            yield i, dict(zip(head, l.split("|")))
    elif name.endswith(".xml"):
        try:
            root = ET.fromstring(text)
        except ET.ParseError:
            return
        for i, el in enumerate(root.iter("event"), 1):
            try:
                yield i, json.loads((el.text or "").strip())
            except ValueError:
                continue


def _mask(value, keep=1):
    if not value:
        return ""
    return value[:keep] + "*" * (len(value) - keep)


def run_legacy(input_dir, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    spec = os.path.join(input_dir, "spec")
    types = {}
    with open(os.path.join(spec, "license_types.csv"), "r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            types.setdefault(row["type_code"].strip(), row)
    ref = open(os.path.join(spec, "reference_date.txt"), "r", encoding="utf-8").read().strip()

    evdir = os.path.join(input_dir, "events")
    records = {}
    rejects = []
    for name in sorted(os.listdir(evdir)):
        for row_no, ev in _rows(os.path.join(evdir, name)):
            if not isinstance(ev, dict):
                continue
            et = ev.get("event_type", "")
            lic = ev.get("license_no", "")
            if et in ("issue", "renew", "reissue"):
                t = types.get(ev.get("type_code", ""), {})
                records[lic] = {
                    "license_no": lic, "type_code": ev.get("type_code", ""),
                    "type_name": t.get("type_name", ""), "version": t.get("version", "1"),
                    "status": "active", "issue_date": ev.get("issue_date", ""),
                    "valid_from": ev.get("issue_date", ""),
                    "valid_until": _month_later(ev.get("issue_date", ref)),
                    "replaces": "", "replaced_by": "",
                    "holder_name": ev.get("holder_name", ""), "holder_id": ev.get("holder_id", ""),
                    "contact_phone": ev.get("contact_phone", ""),
                    "contact_email": ev.get("contact_email", ""),
                    "last_event_id": ev.get("event_id", ""),
                    "last_event_time": ev.get("event_time", ""),
                }
                old = ev.get("replaces") or ""
                if old and old in records:
                    records[old]["status"] = "superseded"
            elif lic in records:
                rec = records[lic]
                if et == "change":
                    ch = ev.get("changes")
                    if isinstance(ch, str):
                        try:
                            ch = json.loads(ch)
                        except ValueError:
                            ch = {}
                    if isinstance(ch, dict):
                        rec.update(ch)
                elif et == "cancel":
                    rec["status"] = "cancelled"
                elif et == "suspend":
                    rec["status"] = "suspended"
                elif et == "reinstate":
                    rec["status"] = "active"
                rec["last_event_id"] = ev.get("event_id", rec["last_event_id"])
                rec["last_event_time"] = ev.get("event_time", rec["last_event_time"])
            else:
                rejects.append([name, row_no, ev.get("event_id", ""), ev.get("event_time", ""),
                                et, lic, "license_not_found", "legacy"])

    for rec in records.values():
        if rec["status"] == "active" and rec["valid_until"] < ref:
            rec["status"] = "expired"

    with open(os.path.join(out_dir, "licenses.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(LICENSE_COLUMNS)
        for lic in sorted(records):
            r = records[lic]
            w.writerow([r["license_no"], r["type_code"], r["type_name"], r["version"], r["status"],
                        r["issue_date"], r["valid_from"], r["valid_until"], r["replaces"],
                        r["replaced_by"], _mask(r["holder_name"]), _mask(r["holder_id"], 3),
                        _mask(r["contact_phone"], 3), _mask(r["contact_email"], 2),
                        r["last_event_id"], r["last_event_time"]])
    with open(os.path.join(out_dir, "rejects.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(REJECT_COLUMNS)
        for row in rejects:
            w.writerow(row)
    snap = os.path.join(input_dir, "snapshot", "baseline_snapshot.csv")
    snap_nos = set()
    if os.path.isfile(snap):
        with open(snap, "r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                snap_nos.add((row.get("license_no") or "").strip())
    counts = {"matched": len(snap_nos & set(records)), "status_mismatch": 0, "field_mismatch": 0,
              "snapshot_missing_event": 0, "event_missing_snapshot": len(set(records) - snap_nos),
              "total_compared": len(snap_nos | set(records))}
    doc = {"schema": "ecl-reconciliation/v1", "as_of": ref, "counts": counts, "diffs": [],
           "ledger": {"events_total": 0, "events_accepted": 0, "events_rejected": len(rejects),
                      "events_after_as_of": 0, "snapshot_rows_total": len(snap_nos),
                      "snapshot_rows_valid": len(snap_nos), "snapshot_rows_rejected": 0,
                      "replay_licenses": len(records)},
           "conservation": {"ok": False}}
    json.dump(doc, open(os.path.join(out_dir, "reconciliation.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    json.dump({"schema": "ecl-state/v1", "as_of": ref, "watermark": None, "processed_files": [],
               "counts": doc["ledger"]},
              open(os.path.join(out_dir, "state.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
