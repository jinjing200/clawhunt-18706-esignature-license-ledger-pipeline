"""Stage D: deterministic sinks (licenses.csv, rejects.csv, reconciliation.json, state.json)."""
import csv
import json
import os

from .masking import mask_value

LICENSE_COLUMNS = ["license_no", "type_code", "type_name", "version", "status",
                   "issue_date", "valid_from", "valid_until", "replaces", "replaced_by",
                   "holder_name", "holder_id", "contact_phone", "contact_email",
                   "last_event_id", "last_event_time"]

REJECT_COLUMNS = ["source_file", "row_no", "event_id", "event_time", "event_type",
                  "license_no", "reason_code", "detail"]


def write_csv(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        for row in rows:
            w.writerow(row)


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False, indent=2))
        fh.write("\n")


def write_licenses(out_dir, records, final_statuses, masking):
    rows = []
    for lic in sorted(records):
        rec = records[lic]
        rows.append([
            rec["license_no"], rec["type_code"], rec["type_name"], str(rec["version"]),
            final_statuses[lic], rec["issue_date"], rec["valid_from"], rec["valid_until"],
            rec["replaces"], rec["replaced_by"],
            mask_value(masking, "holder_name", rec["holder_name"]),
            mask_value(masking, "holder_id", rec["holder_id"]),
            mask_value(masking, "contact_phone", rec["contact_phone"]),
            mask_value(masking, "contact_email", rec["contact_email"]),
            rec["last_event_id"], rec["last_event_time"],
        ])
    write_csv(os.path.join(out_dir, "licenses.csv"), LICENSE_COLUMNS, rows)


def write_rejects(out_dir, rejects):
    rejects = sorted(rejects, key=lambda r: (r["source_file"], r["row_no"], r["event_id"]))
    rows = [[r["source_file"], str(r["row_no"]), r["event_id"], r["event_time"],
             r["event_type"], r["license_no"], r["reason_code"], r["detail"]] for r in rejects]
    write_csv(os.path.join(out_dir, "rejects.csv"), REJECT_COLUMNS, rows)
