"""Pipeline orchestration: ingest -> replay -> reconcile -> export, with resume cache."""
import hashlib
import json
import os

from .export import write_json, write_licenses, write_rejects
from .extract import ingest_event_file, list_event_files, read_snapshot
from .reconcile import SNAPSHOT_SOURCE, reconcile, validate_snapshot
from .replay import Replayer, final_status
from .spec import LicenseTypes, load_masking, load_reference_date, parse_date

SCHEMA_STATE = "ecl-state/v1"
SCHEMA_RECON = "ecl-reconciliation/v1"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(1 << 20)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _entry_line(e):
    return json.dumps(e, ensure_ascii=False, sort_keys=True)


def _load_cache(path):
    entries = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                entries.append(json.loads(line))
    return entries


def _ingest(input_dir, out_dir, resume):
    event_files = list_event_files(input_dir)
    work_dir = os.path.join(out_dir, ".work")
    cache_path = os.path.join(work_dir, "ingested.jsonl")
    state_path = os.path.join(out_dir, "state.json")
    cached_by_file = {}
    prior = None
    if resume and os.path.isfile(cache_path) and os.path.isfile(state_path):
        try:
            st = json.load(open(state_path, "r", encoding="utf-8"))
            if st.get("schema") == SCHEMA_STATE:
                for e in _load_cache(cache_path):
                    cached_by_file.setdefault(e["source_file"], []).append(e)
                prior = st
        except Exception:
            cached_by_file = {}
            prior = None

    cur = {}
    for rel, full, fmt in event_files:
        cur[rel] = (full, fmt, sha256_file(full))
    prior_files = {p["path"]: p.get("sha256") for p in (prior or {}).get("processed_files", [])}
    reuse = prior is not None and bool(prior_files)
    if reuse:
        for rel in prior_files:
            if rel not in cur or cur[rel][2] != prior_files[rel] or rel not in cached_by_file:
                reuse = False
                break
    if reuse:
        prior_sorted = sorted(prior_files)
        new_paths = [rel for rel, _, _ in event_files if rel not in prior_files]
        if any(np < prior_sorted[-1] for np in new_paths):
            reuse = False

    if reuse:
        old_order = sorted(prior_files)
        seen = set()
        entries = []
        for rel in old_order:
            for e in cached_by_file[rel]:
                entries.append(e)
                if e.get("registers_id"):
                    seen.add(e["event_id"])
        for rel, full, fmt in event_files:
            if rel in prior_files:
                continue
            entries.extend(ingest_event_file(rel, full, fmt, seen))
    else:
        seen = set()
        entries = []
        for rel, full, fmt in event_files:
            entries.extend(ingest_event_file(rel, full, fmt, seen))

    os.makedirs(work_dir, exist_ok=True)
    with open(cache_path, "w", encoding="utf-8") as fh:
        for e in entries:
            fh.write(_entry_line(e))
            fh.write("\n")

    by_file = {}
    for e in entries:
        by_file[e["source_file"]] = by_file.get(e["source_file"], 0) + 1
    file_meta = [{"path": rel, "sha256": cur[rel][2], "records": by_file.get(rel, 0)}
                 for rel, _, _ in event_files]
    return entries, file_meta


def run_pipeline(input_dir, out_dir, as_of=None, resume=False):
    types = LicenseTypes.load(os.path.join(input_dir, "spec", "license_types.csv"))
    masking = load_masking(os.path.join(input_dir, "spec", "masking_rules.json"))
    if as_of is not None:
        as_of_date = parse_date(as_of)
        if as_of_date is None:
            raise ValueError("invalid --as-of date: %r" % (as_of,))
    else:
        as_of_date = load_reference_date(os.path.join(input_dir, "spec", "reference_date.txt"))
    as_of_iso = as_of_date.isoformat()

    os.makedirs(out_dir, exist_ok=True)
    entries, file_meta = _ingest(input_dir, out_dir, resume)

    ingest_rejects = [e for e in entries if not e["ok"]]
    parsed = [e for e in entries if e["ok"]]
    after = [e for e in parsed if e["event_time"][:10] > as_of_iso]
    active = [e for e in parsed if e["event_time"][:10] <= as_of_iso]
    active.sort(key=lambda e: (e["event_time"], e["event_id"]))

    replayer = Replayer(types)
    accepted = 0
    watermark = None
    replay_rejects = []
    for e in active:
        ok, reason = replayer.apply(e["event"])
        if ok:
            accepted += 1
            key = (e["event_time"], e["event_id"])
            if watermark is None or key > watermark:
                watermark = key
        else:
            replay_rejects.append({
                "source_file": e["source_file"], "row_no": e["row_no"],
                "event_id": e["event_id"], "event_time": e["event_time"],
                "event_type": e["event_type"], "license_no": e["license_no"],
                "reason_code": reason, "detail": "",
            })

    rejects = []
    for e in ingest_rejects:
        rejects.append({
            "source_file": e["source_file"], "row_no": e["row_no"],
            "event_id": e["event_id"], "event_time": e["event_time"],
            "event_type": e["event_type"], "license_no": e["license_no"],
            "reason_code": e["reason"], "detail": e["detail"],
        })
    rejects.extend(replay_rejects)

    snap_raw = read_snapshot(input_dir)
    snap_valid, snap_rejects = validate_snapshot(snap_raw, types)
    rejects.extend(snap_rejects)
    rejects.sort(key=lambda r: (r["source_file"], r["row_no"], r["event_id"]))

    records = replayer.records
    final_statuses = {}
    replay_rows = []
    for lic in sorted(records):
        rec = records[lic]
        st = final_status(rec, as_of_date)
        final_statuses[lic] = st
        replay_rows.append({
            "license_no": lic, "type_code": rec["type_code"], "version": rec["version"],
            "holder_id": rec["holder_id"], "holder_name": rec["holder_name"],
            "contact_phone": rec["contact_phone"], "valid_until": rec["valid_until"],
            "status": st,
        })
    counts, diffs = reconcile(replay_rows, snap_valid)

    ledger = {
        "events_total": len(entries),
        "events_accepted": accepted,
        "events_rejected": len(ingest_rejects) + len(replay_rejects),
        "events_after_as_of": len(after),
        "snapshot_rows_total": len(snap_raw),
        "snapshot_rows_valid": len(snap_valid),
        "snapshot_rows_rejected": len(snap_rejects),
        "replay_licenses": len(records),
    }
    conservation = {
        "events_identity": ledger["events_total"] == (
            ledger["events_accepted"] + ledger["events_rejected"] + ledger["events_after_as_of"]),
        "snapshot_identity": ledger["snapshot_rows_valid"] == (
            counts["matched"] + counts["status_mismatch"] + counts["field_mismatch"]
            + counts["snapshot_missing_event"]),
        "replay_identity": ledger["replay_licenses"] == (
            counts["matched"] + counts["status_mismatch"] + counts["field_mismatch"]
            + counts["event_missing_snapshot"]),
        "snapshot_total_identity": ledger["snapshot_rows_total"] == (
            ledger["snapshot_rows_valid"] + ledger["snapshot_rows_rejected"]),
    }
    conservation["ok"] = all(conservation.values())

    recon = {
        "schema": SCHEMA_RECON,
        "as_of": as_of_iso,
        "counts": counts,
        "diffs": diffs,
        "ledger": ledger,
        "conservation": conservation,
    }
    state = {
        "schema": SCHEMA_STATE,
        "as_of": as_of_iso,
        "watermark": ({"event_time": watermark[0], "event_id": watermark[1]}
                      if watermark else None),
        "processed_files": file_meta,
        "counts": ledger,
    }

    write_licenses(out_dir, records, final_statuses, masking)
    write_rejects(out_dir, rejects)
    write_json(os.path.join(out_dir, "reconciliation.json"), recon)
    write_json(os.path.join(out_dir, "state.json"), state)
    return {"ledger": ledger, "counts": counts, "conservation": conservation,
            "as_of": as_of_iso, "licenses": len(records)}
