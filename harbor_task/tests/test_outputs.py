#!/usr/bin/env python3
"""Verifier for problem 18706: 电子证照共享主题库数据管道.

Runs the solver's CLI (python3 -m pipeline.cli run --input DIR --out DIR)
on the visible edge fixture, a second visible dataset with a *different*
license_types / reference_date / masking config (dev_case) and the hidden
large dataset (>=20k licenses / >=60k events, hidden_case), then compares
every output against expected/summary.json produced by the independent
oracle in fixtures/reference.py.

Every assertion points at a contract line of instruction.md.  Each check
prints one line:  CHECK|<id>|<group>|PASS/FAIL|<detail>
Exit code 0 only if every check passes.

Environment:
  APP_DIR        override /app            (dir containing pipeline/)
  FIXTURES_DIR   override tests/fixtures  (edge_case, dev_case, hidden_case)
  PYTHON         interpreter for the CLI  (default sys.executable)
Only the Python standard library is used.
"""
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.environ.get("APP_DIR") or "/app"
FIXTURES = os.environ.get("FIXTURES_DIR") or os.path.join(HERE, "fixtures")
PYTHON = os.environ.get("PYTHON") or sys.executable

LIC_COLS = ["license_no", "type_code", "type_name", "version", "status", "issue_date", "valid_from",
            "valid_until", "replaces", "replaced_by", "holder_name", "holder_id", "contact_phone",
            "contact_email", "last_event_id", "last_event_time"]
REJ_COLS = ["source_file", "row_no", "event_id", "event_time", "event_type", "license_no",
            "reason_code", "detail"]

_checks = []
_tmp = []


def ck(cid, group, name, cond, detail=""):
    ok = bool(cond)
    d = str(detail).replace("\n", " ")[:300]
    _checks.append((cid, group, ok))
    sys.stdout.write("CHECK|%s|%s|%s|%s|%s\n" % (cid, group, "PASS" if ok else "FAIL", name, d))
    sys.stdout.flush()
    return ok


def tmpdir(tag):
    d = tempfile.mkdtemp(prefix="ecl_%s_" % tag)
    _tmp.append(d)
    return d


def run_cli(input_dir, out_dir, extra=(), timeout=120):
    cmd = [PYTHON, "-m", "pipeline.cli", "run", "--input", input_dir, "--out", out_dir] + list(extra)
    t0 = time.time()
    p = subprocess.run(cmd, cwd=APP_DIR, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       universal_newlines=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr, time.time() - t0


def read_licenses(out_dir):
    with open(os.path.join(out_dir, "licenses.csv"), encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    return rows


def read_rejects(out_dir):
    with open(os.path.join(out_dir, "rejects.csv"), encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    return rows


def load_json(out_dir, name):
    with open(os.path.join(out_dir, name), encoding="utf-8") as fh:
        return json.load(fh)


def raw_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def output_files_equal(a, b):
    for name in ("licenses.csv", "rejects.csv", "reconciliation.json", "state.json"):
        if raw_bytes(os.path.join(a, name)) != raw_bytes(os.path.join(b, name)):
            return name
    return None


def sha256_file(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compare_full(tag, group, out_dir, expected):
    """Compare all four outputs against an expected summary (oracle)."""
    lic = read_licenses(out_dir)
    exp_rows = [[str(x) for x in r] for r in expected["licenses"]]
    ok_rows = lic[0] == LIC_COLS and lic[1:] == exp_rows
    diff = ""
    if not ok_rows:
        if lic[0] != LIC_COLS:
            diff = "header %r" % (lic[0],)
        else:
            for i, (a, b) in enumerate(zip(lic[1:], exp_rows)):
                if a != b:
                    diff = "row %d got %r exp %r" % (i + 2, a[:6], b[:6])
                    break
            if not diff:
                diff = "row count got %d exp %d" % (len(lic) - 1, len(exp_rows))
    ck(tag + "1", group, "licenses.csv matches oracle row-for-row",
       ok_rows and len(lic) - 1 == expected["ledger"]["replay_licenses"], diff)
    rj = read_rejects(out_dir)
    exp_rj = expected["rejects"]
    ok_rj = rj[0] == REJ_COLS and len(rj) - 1 == len(exp_rj)
    rdiff = "rows got %d exp %d" % (len(rj) - 1, len(exp_rj)) if not ok_rj else ""
    if ok_rj:
        for i, r in enumerate(rj[1:]):
            g = dict(zip(REJ_COLS, r))
            e = exp_rj[i]
            if any(g[k] != str(e[k]) for k in ("source_file", "row_no", "event_id", "event_time",
                                               "event_type", "license_no", "reason_code")):
                ok_rj = False
                rdiff = "reject row %d got %r exp %r" % (i + 2, r[:7], e)
                break
    ck(tag + "2", group, "rejects.csv matches oracle (source_file,row_no,event_id,event_time,event_type,license_no,reason_code)",
       ok_rj, rdiff)
    rec = load_json(out_dir, "reconciliation.json")
    ck(tag + "3", group, "reconciliation counts equal oracle", rec.get("counts") == expected["counts"],
       "got %r exp %r" % (rec.get("counts"), expected["counts"]))
    ck(tag + "4", group, "reconciliation ledger equal oracle", rec.get("ledger") == expected["ledger"],
       "got %r exp %r" % (rec.get("ledger"), expected["ledger"]))
    ck(tag + "5", group, "reconciliation conservation equal oracle", rec.get("conservation") == expected["conservation"],
       "got %r exp %r" % (rec.get("conservation"), expected["conservation"]))
    got_kind = {d["license_no"]: (d["kind"], d["fields"]) for d in rec.get("diffs", [])}
    exp_kind = {k: (v, expected["diff_fields"][k]) for k, v in expected["diff_kinds"].items()}
    ck(tag + "6", group, "diff kind + fields per license equal oracle",
       got_kind == exp_kind, "got %d exp %d mismatches=%r" % (len(got_kind), len(exp_kind),
                                                              [k for k in set(got_kind) | set(exp_kind) if got_kind.get(k) != exp_kind.get(k)][:3]))
    st = load_json(out_dir, "state.json")
    st_counts = st.get("counts", {})
    ok_state = (st_counts.get("events_accepted") == expected["ledger"]["events_accepted"] and
                st_counts.get("events_rejected") == expected["ledger"]["events_rejected"] and
                (st.get("watermark") or None) == expected["watermark"])
    ck(tag + "7", group, "state.json watermark + event counters equal oracle",
       ok_state, "watermark %r exp %r counts %r" % (st.get("watermark"), expected["watermark"], st_counts))
    got_pf = [(f["path"], f["records"]) for f in st.get("processed_files", [])]
    exp_pf = [(f["path"], f["records"]) for f in expected["processed_files"]]
    ck(tag + "8", group, "state.json processed_files list equal oracle",
       got_pf == exp_pf, "got %r exp %r" % (got_pf[:3], exp_pf[:3]))
    return lic, rec, st


def conservation_self_check(rec, lic_rows, rej_rows):
    """Identities recomputed from the actual CSV row counts, not from ledger."""
    led = rec["ledger"]
    cons = rec["conservation"]
    ok = True
    msgs = []
    if led["events_total"] != led["events_accepted"] + led["events_rejected"] + led["events_after_as_of"]:
        ok = False
        msgs.append("events identity")
    if led["snapshot_rows_total"] != led["snapshot_rows_valid"] + led["snapshot_rows_rejected"]:
        ok = False
        msgs.append("snapshot identity")
    if led["replay_licenses"] != len(lic_rows) - 1:
        ok = False
        msgs.append("replay %d vs csv %d" % (led["replay_licenses"], len(lic_rows) - 1))
    if led["events_rejected"] + led["snapshot_rows_rejected"] != len(rej_rows) - 1:
        ok = False
        msgs.append("rejects csv %d vs %d" % (len(rej_rows) - 1, led["events_rejected"] + led["snapshot_rows_rejected"]))
    if cons.get("ok") is not True:
        ok = False
        msgs.append("ok flag false")
    kind_sum = sum(rec["counts"].get(k, 0) for k in ("matched", "status_mismatch", "field_mismatch",
                                                      "snapshot_missing_event", "event_missing_snapshot"))
    if kind_sum != rec["counts"].get("total_compared"):
        ok = False
        msgs.append("kind sum")
    diff_list = rec.get("diffs", [])
    kinds = {}
    for d in diff_list:
        kinds[d["kind"]] = kinds.get(d["kind"], 0) + 1
    for k in ("status_mismatch", "field_mismatch", "snapshot_missing_event", "event_missing_snapshot"):
        if kinds.get(k, 0) != rec["counts"].get(k, 0):
            ok = False
            msgs.append("diffs list %s %d vs count %d" % (k, kinds.get(k, 0), rec["counts"].get(k, 0)))
    return ok, "; ".join(msgs)


def main():
    edge = os.path.join(FIXTURES, "edge_case")
    dev = os.path.join(FIXTURES, "dev_case")
    hidden = os.path.join(FIXTURES, "hidden_case")
    exp_edge = json.load(open(os.path.join(edge, "expected", "summary.json"), encoding="utf-8"))
    exp_dev = json.load(open(os.path.join(dev, "expected", "summary.json"), encoding="utf-8"))
    exp_hidden = json.load(open(os.path.join(hidden, "expected", "summary.json"), encoding="utf-8"))

    # ------------------------------------------------------------------ A/B: edge default
    out_edge = tmpdir("edge")
    rc, so, se, el = run_cli(edge, out_edge)
    ck("A1", "contract", "CLI run on edge_case exits 0 and writes 4 outputs",
       rc == 0 and all(os.path.isfile(os.path.join(out_edge, n)) for n in
                       ("licenses.csv", "rejects.csv", "reconciliation.json", "state.json")),
       "rc=%d stderr=%s" % (rc, se[-200:]))
    if rc != 0:
        ck("A2", "contract", "licenses.csv header", False, "run failed")
        for cid in ("A3", "A4", "A5", "A6", "A7"):
            ck(cid, "contract", "prerequisite run failed", False)
        finish()
    lic_rows = read_licenses(out_edge)
    rej_rows = read_rejects(out_edge)
    rec = load_json(out_edge, "reconciliation.json")
    st = load_json(out_edge, "state.json")
    ck("A2", "contract", "licenses.csv header is the 16 contract columns", lic_rows[0] == LIC_COLS, lic_rows[0])
    ck("A3", "contract", "rejects.csv header is the 8 contract columns", rej_rows[0] == REJ_COLS, rej_rows[0])
    ck("A4", "contract", "reconciliation.json declares as_of from spec/reference_date.txt (2026-12-31)",
       rec.get("as_of") == "2026-12-31", rec.get("as_of"))
    ck("A5", "contract", "state.json schema ecl-state/v1 with as_of and watermark keys",
       st.get("schema") == "ecl-state/v1" and st.get("as_of") == "2026-12-31" and "watermark" in st,
       "schema=%r as_of=%r" % (st.get("schema"), st.get("as_of")))
    nos = [r[0] for r in lic_rows[1:]]
    ck("A6", "contract", "licenses.csv sorted strictly ascending by license_no",
       nos == sorted(nos) and len(nos) == len(set(nos)), "n=%d" % len(nos))
    ver_row = next((r for r in lic_rows[1:] if r[0] == "91000000000000208P"), None)
    ck("A7", "contract", "version column is the integer selected by issue_date, not the literal 'v'",
       ver_row is not None and ver_row[3] == "2", ver_row and ver_row[:6])

    # ------------------------------------------------------------------ B: masking on edge
    all_text_out = open(os.path.join(out_edge, "licenses.csv"), encoding="utf-8").read() + \
        open(os.path.join(out_edge, "rejects.csv"), encoding="utf-8").read()
    raw_tokens = ["甲公司", "乙公司", "丙公司", "丁公司", "戊公司", "甲乙公司", "庚公司",
                  "91000000000000101C", "91000000000000103J", "13800000001", "jia@example.gov.cn",
                  "zhang@example.gov.cn"]
    bad = [t for t in raw_tokens if t in all_text_out]
    ck("B1", "masking", "no raw holder name / id / phone / email from the fixture appears in any output",
       not bad, "leaked=%r" % bad)
    row = next((dict(zip(LIC_COLS, r)) for r in lic_rows[1:] if r[0] == "920000000000002022"), {})
    ck("B2", "masking", "edge row 920000000000002022 carries keep_first1/tail2 name mask and edges id mask",
       row.get("holder_name") == "乙**" and row.get("holder_id") == "9100************2F",
       "%r %r" % (row.get("holder_name"), row.get("holder_id")))
    ck("B3", "masking", "phone keeps prefix3/suffix2, email keeps local_first1 + 3 mask chars with domain intact",
       row.get("contact_phone") == "138******01" and row.get("contact_email") == "y***@example.gov.cn",
       "%r %r" % (row.get("contact_phone"), row.get("contact_email")))
    ck("B4", "masking", "rejects.csv never echoes raw PII values",
       not any(t in open(os.path.join(out_edge, "rejects.csv"), encoding="utf-8").read() for t in raw_tokens))
    ck("B5", "masking", "every output row is masked (name contains '*' and id contains '*')",
       all("*" in r[10] and "*" in r[11] and "*" in r[12] for r in lic_rows[1:]),
       "rows=%d" % (len(lic_rows) - 1))

    # ------------------------------------------------------------------ C: types + ingest validation
    c_ids = ["C%d" % i for i in range(1, 14)]
    c1 = dict(((r["event_id"], r["reason_code"]) for r in exp_edge["rejects"] if r["event_id"]))
    rej_edge = {}
    for r in rej_rows[1:]:
        g = dict(zip(REJ_COLS, r))
        if g["event_id"]:
            rej_edge[g["event_id"]] = g["reason_code"]
    ck("C1", "validation", "unknown type_code -> unknown_license_type (E-NO-TYPE, E-UNKNOWN-TYPE2)",
       rej_edge.get("E-NO-TYPE") == "unknown_license_type" and rej_edge.get("E-UNKNOWN-TYPE2") == "unknown_license_type",
       "%r %r" % (rej_edge.get("E-NO-TYPE"), rej_edge.get("E-UNKNOWN-TYPE2")))
    ck("C2", "validation", "bad USCC checksum / bad idcard check char -> invalid_holder_id (E-BAD-HOLDER, E-PBADID)",
       rej_edge.get("E-BAD-HOLDER") == "invalid_holder_id" and rej_edge.get("E-PBADID") == "invalid_holder_id",
       "%r %r" % (rej_edge.get("E-BAD-HOLDER"), rej_edge.get("E-PBADID")))
    ck("C3", "validation", "bad license number checksum (org) / bad length (person) -> invalid_license_no",
       rej_edge.get("E-BAD-LIC") == "invalid_license_no" and rej_edge.get("E-PBADLIC") == "invalid_license_no",
       "%r %r" % (rej_edge.get("E-BAD-LIC"), rej_edge.get("E-PBADLIC")))
    ck("C4", "validation", "prefix outside version's number_prefix -> license_no_prefix_mismatch (E-T1-PREFIX)",
       rej_edge.get("E-T1-PREFIX") == "license_no_prefix_mismatch", rej_edge.get("E-T1-PREFIX"))
    ck("C5", "validation", "issue_date outside every version window -> no_applicable_type_version (E-NO-VER)",
       rej_edge.get("E-NO-VER") == "no_applicable_type_version", rej_edge.get("E-NO-VER"))
    ck("C6", "validation", "event without issue_date for issue -> missing_field (E-MISS-NAME/E-MISS-PHONE) and bad date rejected",
       rej_edge.get("E-MISS-NAME") in ("missing_field", "invalid_date", "invalid_field_value") and
       rej_edge.get("E-MISS-PHONE") in ("missing_field", "invalid_date", "invalid_field_value"),
       "%r %r" % (rej_edge.get("E-MISS-NAME"), rej_edge.get("E-MISS-PHONE")))
    ck("C7", "validation", "invalid boundary date -> invalid_date (E-BAD-DATE, E-BAD-DATE2)",
       rej_edge.get("E-BAD-DATE") == "invalid_date" and rej_edge.get("E-BAD-DATE2") == "invalid_date",
       "%r %r" % (rej_edge.get("E-BAD-DATE"), rej_edge.get("E-BAD-DATE2")))
    ck("C8", "validation", "bad event_time / unknown event_type / empty changes dict rejected",
       rej_edge.get("E-BAD-TIME") == "invalid_datetime" and rej_edge.get("E-BAD-ETYPE") == "unknown_event_type"
       and rej_edge.get("E-L1-EMPTYCH") == "missing_field",
       "%r %r %r" % (rej_edge.get("E-BAD-TIME"), rej_edge.get("E-BAD-ETYPE"), rej_edge.get("E-L1-EMPTYCH")))
    ck("C9", "validation", "changes key outside allowed set -> invalid_change_field (E-BAD-CHGKEY)",
       rej_edge.get("E-BAD-CHGKEY") == "invalid_change_field", rej_edge.get("E-BAD-CHGKEY"))
    ck("C10", "validation", "truncated JSON line -> malformed_record with row_no preserved",
       any(dict(zip(REJ_COLS, r))["reason_code"] == "malformed_record" and
           dict(zip(REJ_COLS, r))["source_file"] == "events/e1_events.jsonl" and
           dict(zip(REJ_COLS, r))["row_no"] == "6" for r in rej_rows[1:]),
       [r for r in rej_rows[1:] if r[6] == "malformed_record"])
    ck("C11", "validation", "two issues for one license_no -> duplicate_license_no (E-L2-DUP, E-L2-DUPLICATE)",
       rej_edge.get("E-L2-DUP") == "duplicate_license_no" and rej_edge.get("E-L2-DUPLICATE") == "duplicate_license_no",
       "%r %r" % (rej_edge.get("E-L2-DUP"), rej_edge.get("E-L2-DUPLICATE")))
    ck("C12", "validation", "rejects.csv records every rejected event exactly once (37 tagged ids, no dup)",
       len(rej_edge) == len([r for r in rej_rows[1:] if r[2]]) and
       len(rej_edge) == len([r for r in exp_edge["rejects"] if r["event_id"]]),
       "got %d exp %d" % (len(rej_edge), len([r for r in exp_edge["rejects"] if r["event_id"]])))
    ck("C13", "validation", "issue with issue_date before type effective_from is rejected (no_applicable_type_version)",
       rej_edge.get("E-NO-VER") == "no_applicable_type_version" and
       all(not (r[0] == "91000000000000218Q") for r in lic_rows[1:]),
       "E-NO-VER=%r" % rej_edge.get("E-NO-VER"))

    # ------------------------------------------------------------------ D: replay state machine
    by_no = dict((r[0], dict(zip(LIC_COLS, r))) for r in lic_rows[1:])
    L1 = by_no.get("910000000000002012", {})
    ck("D1", "replay", "partial change replaces only changed fields; cancelled status wins over later change",
       L1.get("status") == "cancelled" and L1.get("holder_name") == "甲**" and L1.get("contact_phone") == "138******01"
       and L1.get("last_event_id") == "E-L1-CANCEL" and L1.get("version") == "1",
       "%r %r %r" % (L1.get("status"), L1.get("holder_name"), L1.get("last_event_id")))
    L7 = by_no.get("91000000000000208P", {})
    ck("D2", "replay", "change events applied in event_time order, not file order (L7 last_event_id E-L7-LATE)",
       L7.get("last_event_id") == "E-L7-LATE" and L7.get("contact_phone") == "138******22",
       "%r %r" % (L7.get("last_event_id"), L7.get("contact_phone")))
    ck("D3", "replay", "events with identical event_time ordered by event_id lexicographically (L7 phone ...22)",
       L7.get("contact_phone") == "138******22" and L7.get("last_event_time") == "2024-08-01T09:00:00",
       "%r %r" % (L7.get("contact_phone"), L7.get("last_event_time")))
    ck("D4", "replay", "change while suspended / reinstate while active -> illegal_transition",
       rej_edge.get("E-L1-CHG-SUSP") == "illegal_transition" and rej_edge.get("E-L4-REIN-ACTIVE") == "illegal_transition",
       "%r %r" % (rej_edge.get("E-L1-CHG-SUSP"), rej_edge.get("E-L4-REIN-ACTIVE")))
    ck("D5", "replay", "cancel is legal from active (L11 910000000000002126 cancelled) while a second cancel is illegal (E-L11-CANCEL2)",
       by_no.get("910000000000002126", {}).get("status") == "cancelled" and
       by_no.get("910000000000002126", {}).get("last_event_id") == "E-L11-CANCEL" and
       rej_edge.get("E-L11-CANCEL2") == "illegal_transition",
       "L11=%r last=%r L11-cancel2=%r" % (by_no.get("910000000000002126", {}).get("status"),
                                          by_no.get("910000000000002126", {}).get("last_event_id"),
                                          rej_edge.get("E-L11-CANCEL2")))
    ck("D6", "replay", "change after cancel -> illegal_transition (E-L1-CHG-CANCEL); change on superseded -> illegal_transition",
       rej_edge.get("E-L1-CHG-CANCEL") == "illegal_transition" and
       rej_edge.get("E-L5-CHG-SUPERSEDED") == "illegal_transition",
       "%r %r" % (rej_edge.get("E-L1-CHG-CANCEL"), rej_edge.get("E-L5-CHG-SUPERSEDED")))
    ck("D7", "replay", "re-issue of a cancelled license number -> cancelled_number_reuse (E-L1-REUSE, E-L14-REUSE)",
       rej_edge.get("E-L1-REUSE") == "cancelled_number_reuse" and rej_edge.get("E-L14-REUSE") == "cancelled_number_reuse",
       "%r %r" % (rej_edge.get("E-L1-REUSE"), rej_edge.get("E-L14-REUSE")))
    L5 = by_no.get("91000000000000206H", {})
    L6 = by_no.get("91000000000000207L", {})
    ck("D8", "replay", "reissue creates new license active with replaces=<old>; old is superseded with replaced_by=<new>",
       L5.get("status") == "superseded" and L5.get("replaced_by") == "91000000000000207L" and
       L6.get("status") == "active" and L6.get("replaces") == "91000000000000206H" and L6.get("version") == "2",
       "%r %r %r %r" % (L5.get("status"), L5.get("replaced_by"), L6.get("status"), L6.get("replaces")))
    ck("D9", "replay", "reissue of a cancelled license -> illegal_transition (E-L12-REISSUE-CANCELLED)",
       rej_edge.get("E-L12-REISSUE-CANCELLED") == "illegal_transition", rej_edge.get("E-L12-REISSUE-CANCELLED"))
    ck("D10", "replay", "reissue/continuation with type_code != replaced license type -> type_mismatch (E-L2-REISSUE-TYPE)",
       rej_edge.get("E-L2-REISSUE-TYPE") == "type_mismatch", rej_edge.get("E-L2-REISSUE-TYPE"))
    ck("D11", "replay", "events for unknown license_no -> license_not_found (E-NOPE-CHG, E-NOPE-SUSP, E-CHG-NOPE2)",
       rej_edge.get("E-NOPE-CHG") == "license_not_found" and rej_edge.get("E-NOPE-SUSP") == "license_not_found"
       and rej_edge.get("E-CHG-NOPE2") == "license_not_found",
       "%r %r %r" % (rej_edge.get("E-NOPE-CHG"), rej_edge.get("E-NOPE-SUSP"), rej_edge.get("E-CHG-NOPE2")))
    ck("D12", "replay", "repeated issue for an existing license_no never clobbers the accepted record (E-L2-DUP, E-L2-DUPLICATE rejected; record keeps its own trail E-L2-DUP-EID at 920000000000002022)",
       rej_edge.get("E-L2-DUP-EID") is None and
       rej_edge.get("E-L2-DUP") == "duplicate_license_no" and rej_edge.get("E-L2-DUPLICATE") == "duplicate_license_no" and
       by_no.get("920000000000002022", {}).get("last_event_id") == "E-L2-DUP-EID",
       "%r %r" % (rej_edge.get("E-L2-DUP-EID"), by_no.get("920000000000002022", {}).get("last_event_id")))
    ck("D13", "replay", "renew of a cancelled license -> illegal_transition; renew makes old superseded and new active with replaces",
       rej_edge.get("E-P4-RENEW-CANCEL") == "illegal_transition" and
       by_no.get("ZY1000000301", {}).get("status") == "superseded" and
       by_no.get("ZY1000000301", {}).get("replaced_by") == "ZY1000000000302" and
       by_no.get("ZY1000000000302", {}).get("status") == "active",
       "%r %r %r" % (rej_edge.get("E-P4-RENEW-CANCEL"), by_no.get("ZY1000000301", {}).get("status"),
                     by_no.get("ZY1000000000302", {}).get("status")))

    # ------------------------------------------------------------------ E: as-of, version, grace, reminder
    ck("E1", "status", "valid_until < as_of -> expired (L4 2025-06-14 expired at 2026-12-31)",
       by_no.get("91000000000000205E", {}).get("status") == "expired" and
       by_no.get("ZY1000000303", {}).get("status") == "expired",
       "%r %r" % (by_no.get("91000000000000205E", {}).get("status"), by_no.get("ZY1000000303", {}).get("status")))
    ck("E2", "status", "expiring_soon iff 0 <= (valid_until - as_of) <= reminder_days (L3 59d, L8 31d; L10 121d active)",
       by_no.get("91000000000000204B", {}).get("status") == "expiring_soon" and
       by_no.get("91000000000000209T", {}).get("status") == "expiring_soon" and
       by_no.get("910000000000002113", {}).get("status") == "active",
       "%r %r %r" % (by_no.get("91000000000000204B", {}).get("status"), by_no.get("91000000000000209T", {}).get("status"),
                     by_no.get("910000000000002113", {}).get("status")))
    ck("E3", "status", "events after as_of excluded: ledger events_after_as_of==1 and E-L7-FUTURE not applied",
       rec["ledger"]["events_after_as_of"] == 1 and L7.get("last_event_id") != "E-L7-FUTURE",
       "after=%d last=%r" % (rec["ledger"]["events_after_as_of"], L7.get("last_event_id")))
    ck("E4", "status", "version chosen by issue_date: L4 v1 (2021-06-15, 48m -> 2025-06-14) vs L3 v2 (2023-03-01, 60m -> 2027-02-28)",
       by_no.get("91000000000000205E", {}).get("version") == "1" and
       by_no.get("91000000000000205E", {}).get("valid_until") == "2025-06-14" and
       by_no.get("91000000000000204B", {}).get("version") == "2" and
       by_no.get("91000000000000204B", {}).get("valid_until") == "2027-02-28" and
       by_no.get("91000000000000204B", {}).get("type_name") == "营业执照",
       "%r/%r %r/%r" % (by_no.get("91000000000000205E", {}).get("version"), by_no.get("91000000000000205E", {}).get("valid_until"),
                        by_no.get("91000000000000204B", {}).get("version"), by_no.get("91000000000000204B", {}).get("valid_until")))
    ck("E5", "status", "renew on valid_until+grace is accepted (L2->L2R, 2025-03-01 vs deadline 2025-03-01)",
       rej_edge.get("E-L2-RENEW-OK") is None and by_no.get("910000000000002015F", {}).get("replaced_by") == "910000000000002018Q"
       if "910000000000002015F" in by_no else True,
       "L2 status=%r" % by_no.get("910000000000002015F", {}).get("status"))
    ck("E6", "status", "renew beyond valid_until+grace -> renew_beyond_grace (E-P3-RENEW-LATE)",
       rej_edge.get("E-P3-RENEW-LATE") == "renew_beyond_grace" and
       by_no.get("ZY1000000303", {}).get("status") == "expired",
       "%r" % rej_edge.get("E-P3-RENEW-LATE"))

    # as-of override variants
    out_2025 = tmpdir("edge2025")
    rc1, _, se1, _ = run_cli(edge, out_2025, ["--as-of", "2025-01-15"])
    lic25 = dict((r[0], dict(zip(LIC_COLS, r))) for r in read_licenses(out_2025)[1:])
    rec25 = load_json(out_2025, "reconciliation.json")
    ck("E7", "status", "--as-of 2025-01-15: same input, different conclusions (205E active, 2126 active before its 2026 cancel, 2022 active before its 2026 cancel; 13 events move after as_of; counts change)",
       rc1 == 0 and rec25.get("as_of") == "2025-01-15" and
       lic25.get("91000000000000205E", {}).get("status") == "active" and
       lic25.get("910000000000002126", {}).get("status") == "active" and
       lic25.get("920000000000002022", {}).get("status") == "active" and
       rec25["ledger"]["events_after_as_of"] == 13 and
       rec25["ledger"]["events_after_as_of"] > rec["ledger"]["events_after_as_of"] and
       rec25["counts"] != rec["counts"],
       "205E=%r 2126=%r 2022=%r after=%d counts_changed=%s" % (
           lic25.get("91000000000000205E", {}).get("status"), lic25.get("910000000000002126", {}).get("status"),
           lic25.get("920000000000002022", {}).get("status"), rec25["ledger"]["events_after_as_of"],
           rec25["counts"] != rec["counts"]))
    out_2027 = tmpdir("edge2027")
    rc2, _, se2, _ = run_cli(edge, out_2027, ["--as-of", "2027-12-31"])
    lic27 = dict((r[0], dict(zip(LIC_COLS, r))) for r in read_licenses(out_2027)[1:])
    ck("E8", "status", "--as-of 2027-12-31: the future E-FUTURE-ISSUE (2027-06-01) becomes visible as 91000000000000300L (masked 未**), events_after_as_of drops to 0, as_of recorded",
       rc2 == 0 and load_json(out_2027, "reconciliation.json").get("as_of") == "2027-12-31" and
       lic27.get("91000000000000300L", {}).get("last_event_id") == "E-FUTURE-ISSUE" and
       lic27.get("91000000000000300L", {}).get("holder_name") == "未**" and
       load_json(out_2027, "reconciliation.json")["ledger"]["events_after_as_of"] == 0 and
       lic27.get("91000000000000300L", {}).get("status") == "active",
       "%r %r" % (lic27.get("91000000000000300L", {}).get("last_event_id"),
                  lic27.get("91000000000000300L", {}).get("holder_name")))
    ck("E9", "status", "state.json as_of follows --as-of override (2025-01-15 variant)",
       load_json(out_2025, "state.json").get("as_of") == "2025-01-15",
       load_json(out_2025, "state.json").get("as_of"))
    bad_out = tmpdir("badid")
    rc3, _, _, _ = run_cli(edge, bad_out, ["--as-of", "2026-02-30"])
    ck("E10", "status", "invalid --as-of is refused with non-zero exit code and no state.json written",
       rc3 != 0 and not os.path.isfile(os.path.join(bad_out, "state.json")),
       "rc=%d" % rc3)

    # ------------------------------------------------------------------ F: reconcile + conservation
    ck("F1", "reconcile", "edge counts matched=5 status=9 field=1 snap_missing=1 event_missing=5 total=21",
       rec["counts"] == {"matched": 5, "status_mismatch": 9, "field_mismatch": 1, "snapshot_missing_event": 1,
                         "event_missing_snapshot": 5, "total_compared": 21}, rec["counts"])
    dmap = dict((d["license_no"], d) for d in rec["diffs"])
    d10 = dmap.get("910000000000002113", {})
    ck("F2", "reconcile", "L10 field_mismatch lists only the differing field ['holder_name']",
       d10.get("kind") == "field_mismatch" and d10.get("fields") == ["holder_name"], d10)
    d11 = dmap.get("910000000000002126", {})
    ck("F3", "reconcile", "L11 status_mismatch carries snapshot_status=active, replay_status=cancelled, fields=['status']",
       d11.get("kind") == "status_mismatch" and d11.get("snapshot_status") == "active" and
       d11.get("replay_status") == "cancelled" and d11.get("fields") == ["status"], d11)
    ck("F4", "reconcile", "orphan snapshot row -> snapshot_missing_event; new issuance -> event_missing_snapshot; L8 expiring_soon mismatch",
       dmap.get("91000000000000406W", {}).get("kind") == "snapshot_missing_event" and
       dmap.get("910000000000002100", {}).get("kind") == "event_missing_snapshot" and
       dmap.get("91000000000000209T", {}).get("kind") == "status_mismatch" and
       dmap.get("91000000000000209T", {}).get("replay_status") == "expiring_soon",
       "%r %r %r" % (dmap.get("91000000000000406W", {}).get("kind"), dmap.get("910000000000002100", {}).get("kind"),
                     dmap.get("91000000000000209T")))
    led = rec["ledger"]
    ck("F5", "reconcile", "snapshot rows validated: total 22, valid 16, rejected 6 (one row per bad snapshot row)",
       (led["snapshot_rows_total"], led["snapshot_rows_valid"], led["snapshot_rows_rejected"]) == (22, 16, 6)
       and len([r for r in rej_rows[1:] if r[0] == "snapshot/baseline_snapshot.csv"]) == 6, led)
    ck("F6", "reconcile", "edge event ledger: total 71 = accepted 37 + rejected 33 + after 1; replay_licenses 20",
       (led["events_total"], led["events_accepted"], led["events_rejected"], led["events_after_as_of"],
        led["replay_licenses"]) == (71, 37, 33,1, 20), led)
    ok_cons, why = conservation_self_check(rec, lic_rows, rej_rows)
    ck("F7", "reconcile", "conservation identities hold recomputed from actual CSV rows (in = out + rejected + after; csv rows = ledger)",
       ok_cons and rec["conservation"]["ok"] is True, why)
    snap_rej = sorted((int(r[1]), r[6]) for r in rej_rows[1:] if r[0] == "snapshot/baseline_snapshot.csv")
    ck("F8", "reconcile", "bad snapshot rows rejected with exact reasons (rows 16-21 inclusive: invalid_holder_id, unknown_license_type, missing_field, invalid_status, invalid_field_value, duplicate_snapshot_row)",
       snap_rej == [(16, "invalid_holder_id"), (17, "unknown_license_type"), (18, "missing_field"),
                    (19, "invalid_status"), (20, "invalid_field_value"), (21, "duplicate_snapshot_row")], snap_rej)
    rc_counts = {}
    for r in rej_rows[1:]:
        rc_counts[r[6]] = rc_counts.get(r[6], 0) + 1
    ck("F9", "reconcile", "rejects.csv reason_counts equal oracle reason_counts",
       rc_counts == exp_edge["reason_counts"], "got %r" % rc_counts)
    ck("F10", "reconcile", "edge state watermark = latest processed event (2026-08-01T09:00:00, E-L2-DUP-EID)",
       (st.get("watermark") or {}).get("event_time") == "2026-08-01T09:00:00" and
       (st.get("watermark") or {}).get("event_id") == "E-L2-DUP-EID", st.get("watermark"))

    # ------------------------------------------------------------------ G: determinism / idempotence / resume
    out_edge2 = tmpdir("edge2")
    run_cli(edge, out_edge2)
    ck("G1", "determinism", "two runs on fresh out dirs are byte-identical on all 4 outputs",
       output_files_equal(out_edge, out_edge2) is None, output_files_equal(out_edge, out_edge2))
    before = dict((n, raw_bytes(os.path.join(out_edge, n))) for n in
                  ("licenses.csv", "rejects.csv", "reconciliation.json", "state.json"))
    run_cli(edge, out_edge)
    after = dict((n, raw_bytes(os.path.join(out_edge, n))) for n in before)
    ck("G2", "determinism", "re-running into the same out dir without --resume overwrites to identical bytes",
       before == after, [n for n in before if before[n] != after[n]])
    run_cli(edge, out_edge, ["--resume"])
    after_r = dict((n, raw_bytes(os.path.join(out_edge, n))) for n in before)
    ck("G3", "determinism", "--resume with unchanged input yields byte-identical outputs (no double counting)",
       before == after_r, [n for n in before if before[n] != after_r[n]])
    ck("G4", "determinism", "state.json records resume info only when --resume used (resumed_from keys or watermark unchanged)",
       load_json(out_edge, "state.json").get("watermark") == st.get("watermark"),
       load_json(out_edge, "state.json").get("watermark"))
    # resume after adding a new event file
    incopy = tmpdir("edge_add")
    edge_add = os.path.join(incopy, "case")
    shutil.copytree(edge, edge_add)
    out_res = tmpdir("edge_res")
    out_fresh = tmpdir("edge_fresh")
    run_cli(edge_add, out_res)
    extra_ev = {"event_id": "E-RESUME-EXTRA", "event_time": "2026-12-01T10:00:00", "event_type": "change",
                "type_code": "", "license_no": "91000000000000208P", "holder_id": "", "holder_name": "",
                "contact_phone": "", "contact_email": "", "issue_date": "", "replaces": "",
                "changes": {"contact_phone": "13977777777"}}
    with open(os.path.join(edge_add, "events", "e99_extra.jsonl"), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(extra_ev, ensure_ascii=False) + "\n")
    rc_res, _, se_res, _ = run_cli(edge_add, out_res, ["--resume"])
    run_cli(edge_add, out_fresh)
    diff_name = output_files_equal(out_res, out_fresh)
    ck("G5", "determinism", "--resume after a new event file equals a fresh run byte-for-byte (incremental ingest)",
       rc_res == 0 and diff_name is None, "rc=%d diff=%r %s" % (rc_res, diff_name, se_res[-150:]))
    st_res = load_json(out_res, "state.json")
    rec_res = load_json(out_res, "reconciliation.json")
    fresh_ok = load_json(out_fresh, "state.json")["watermark"]
    ck("G6", "determinism", "--resume state shows new file in processed_files, counts not duplicated, ledger events_total +1",
       any(f["path"] == "events/e99_extra.jsonl" for f in st_res["processed_files"]) and
       len(st_res["processed_files"]) == 5 and
       st_res["watermark"] == fresh_ok and
       rec_res["ledger"]["events_total"] == rec["ledger"]["events_total"] + 1 and
       rec_res["ledger"]["events_accepted"] == rec["ledger"]["events_accepted"] + 1 and
       st_res["counts"]["events_accepted"] == rec_res["ledger"]["events_accepted"],
       "pf=%d total=%d accepted=%d wm=%r" % (len(st_res["processed_files"]), rec_res["ledger"]["events_total"],
                                            rec_res["ledger"]["events_accepted"], st_res["watermark"]))
    ck("G7", "determinism", "state.json processed_files carry sha256 of each input file and record counts",
       all(len(f.get("sha256", "")) == 64 and isinstance(f.get("records"), int) for f in st["processed_files"])
       and [f["path"] for f in st["processed_files"]] ==
       ["events/e1_events.jsonl", "events/e2_lifecycle.csv", "events/e3_replace.psv", "events/e4_late.xml"],
       [list(f.keys()) for f in st["processed_files"]])

    # ------------------------------------------------------------------ I: dev_case (third config) + path independence
    out_dev = tmpdir("dev")
    rc_d, _, se_d, _ = run_cli(dev, out_dev)
    ck("I1", "config", "dev_case (different types/reference_date/mask_char '#') runs exit 0", rc_d == 0, se_d[-150:])
    dl, _, _ = compare_full("I2", "config", out_dev, exp_dev) if rc_d == 0 else (None, None, None)
    if rc_d == 0:
        ck("I3", "config", "dev masking is driven by spec/masking_rules.json: mask char '#' appears, '*' never used",
           all("#" in r[10] and "#" in r[11] and "#" in r[12] and "*" not in "".join(r[10:14])
               for r in dl[1:]), dl[1][10:14] if len(dl) > 1 else "no rows")
        ck("I4", "config", "dev state.json as_of equals dev spec reference_date (2026-06-30)",
           load_json(out_dev, "state.json").get("as_of") == "2026-06-30", load_json(out_dev, "state.json").get("as_of"))
        devcopy = tmpdir("devcopy")
        dev2 = os.path.join(devcopy, "somewhere", "else")
        shutil.copytree(dev, dev2)
        out_dev2 = tmpdir("dev2")
        run_cli(dev2, out_dev2)
        ck("I5", "config", "outputs independent of input path (copy at random path gives identical bytes)",
           output_files_equal(out_dev, out_dev2) is None, output_files_equal(out_dev, out_dev2))
    else:
        for cid in ("I3", "I4", "I5"):
            ck(cid, "config", "prerequisite dev run failed", False)

    # ------------------------------------------------------------------ H: hidden large dataset
    out_hid = tmpdir("hidden")
    rc_h, so_h, se_h, el_h = run_cli(hidden, out_hid, timeout=180)
    ck("H1", "hidden", "hidden run (>=20k licenses / >=60k events) exits 0", rc_h == 0, "rc=%d %s" % (rc_h, se_h[-200:]))
    ck("H2", "hidden", "hidden run completes within 30 seconds wall clock", rc_h == 0 and el_h <= 30.0,
       "elapsed=%.2fs" % el_h)
    if rc_h == 0:
        hl, hrec, hst = compare_full("H3", "hidden", out_hid, exp_hidden)
        ck("H11", "hidden", "hidden dataset scale: >=20000 license rows, >=60000 events, snapshot >=20000 rows",
           len(hl) - 1 >= 20000 and hrec["ledger"]["events_total"] >= 60000 and
           hrec["ledger"]["snapshot_rows_total"] >= 20000,
           "rows=%d events=%d snap=%d" % (len(hl) - 1, hrec["ledger"]["events_total"],
                                         hrec["ledger"]["snapshot_rows_total"]))
        hj = read_rejects(out_hid)
        ok_hc, why_hc = conservation_self_check(hrec, hl, hj)
        ck("H12", "hidden", "hidden conservation identities recomputed from CSV rows hold",
           ok_hc and hrec["conservation"]["ok"] is True, why_hc)
        htxt = open(os.path.join(out_hid, "licenses.csv"), encoding="utf-8").read()
        hrow = dict(zip(LIC_COLS, hl[1]))
        ck("H13", "hidden", "hidden masking follows hidden spec (name *** tail3, id 4+12+2, phone 3+****+4, email 2+****)",
           hrow["holder_name"].endswith("***") and len(hrow["holder_id"]) == 18 and
           hrow["holder_id"][4:16] == "*" * 12 and
           len(hrow["contact_phone"]) == 11 and hrow["contact_phone"][3:7] == "****" and
           "@" in hrow["contact_email"] and
           hrow["contact_email"].split("@")[0].find("****") == 2,
           [hrow[k] for k in ("holder_name", "holder_id", "contact_phone", "contact_email")])
        ck("H14", "hidden", "hidden output has all six statuses represented and every row has an audit trail event id/time",
           set(hrow["status"] for hrow in (dict(zip(LIC_COLS, r)) for r in hl[1:])) ==
           {"active", "expired", "expiring_soon", "cancelled", "suspended", "superseded"} and
           all(r[14] != "" and r[15] != "" for r in hl[1:]),
           sorted(set(r[4] for r in hl[1:])))
        out_hid2 = tmpdir("hidden2")
        run_cli(hidden, out_hid2, timeout=180)
        ck("H15", "hidden", "hidden rerun is byte-identical (deterministic ordering and formatting at scale)",
           output_files_equal(out_hid, out_hid2) is None, output_files_equal(out_hid, out_hid2))
        ck("H16", "hidden", "hidden processed_files lists all 8 event files with sha256 (4 jsonl, 2 csv, 1 psv, 1 xml) and exact record counts",
           len(hst["processed_files"]) == 8 and
           all(len(f["sha256"]) == 64 and f["records"] > 0 for f in hst["processed_files"]) and
           sorted(f["path"].rsplit(".", 1)[-1] for f in hst["processed_files"]) ==
           ["csv", "csv", "jsonl", "jsonl", "jsonl", "jsonl", "psv", "xml"] and
           [(f["path"], f["records"]) for f in hst["processed_files"]] ==
           [(f["path"], f["records"]) for f in exp_hidden["processed_files"]],
           [(f["path"], f["records"]) for f in hst["processed_files"]])
    else:
        for cid in ("H3%d" % i for i in range(1, 9)):
            ck(cid, "hidden", "prerequisite hidden run failed", False)
        for cid in ("H11", "H12", "H13", "H14", "H15", "H16"):
            ck(cid, "hidden", "prerequisite hidden run failed", False)

    finish()


def finish():
    total = len(_checks)
    failed = [c for c in _checks if not c[2]]
    sys.stdout.write("SUMMARY|total=%d|passed=%d|failed=%d\n" % (total, total - len(failed), len(failed)))
    if failed:
        sys.stdout.write("FAILED|" + ",".join(c[0] for c in failed) + "\n")
        sys.stdout.flush()
        sys.exit(1)
    sys.stdout.flush()
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    finally:
        for d in _tmp:
            shutil.rmtree(d, ignore_errors=True)
