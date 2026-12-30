import csv, json, os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "harbor_task", "solution", "files")
FIX = os.path.join(ROOT, "harbor_task", "tests", "fixtures")


def run_solution(input_dir, out_dir, extra=()):
    cmd = [sys.executable, "-m", "pipeline.cli", "run", "--input", input_dir, "--out", out_dir] + list(extra)
    r = subprocess.run(cmd, cwd=APP, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return r


def compare(input_dir, out_dir, summary):
    probs = []
    lic = list(csv.reader(open(os.path.join(out_dir, "licenses.csv"), encoding="utf-8", newline="")))
    got_lic = lic[1:]
    exp_lic = [[str(x) for x in row] for row in summary["licenses"]]
    if got_lic != exp_lic:
        probs.append("licenses mismatch: got %d rows exp %d" % (len(got_lic), len(exp_lic)))
        for i, (a, b) in enumerate(zip(got_lic, exp_lic)):
            if a != b:
                probs.append("  first diff row %d: got %r exp %r" % (i + 2, a, b))
                break
    rj = list(csv.reader(open(os.path.join(out_dir, "rejects.csv"), encoding="utf-8", newline="")))
    got_rj = [{k: row[i] for i, k in enumerate(["source_file", "row_no", "event_id", "event_time", "event_type", "license_no", "reason_code", "detail"])} for row in rj[1:]]
    exp_rj = summary["rejects"]
    if len(got_rj) != len(exp_rj):
        probs.append("rejects len got %d exp %d" % (len(got_rj), len(exp_rj)))
    for a, b in zip(got_rj, exp_rj):
        for k in b:
            av = a[k]
            bv = str(b[k])
            if av != bv:
                probs.append("reject diff %s at %s:%s: got %r exp %r" % (k, b["source_file"], b["row_no"], av, bv))
                break
        if len([p for p in probs if p.startswith("reject diff")]) > 5:
            break
    rec = json.load(open(os.path.join(out_dir, "reconciliation.json"), encoding="utf-8"))
    if rec["counts"] != summary["counts"]:
        probs.append("counts mismatch got %r exp %r" % (rec["counts"], summary["counts"]))
    if rec["ledger"] != summary["ledger"]:
        probs.append("ledger mismatch got %r exp %r" % (rec["ledger"], summary["ledger"]))
    if rec["conservation"] != summary["conservation"]:
        probs.append("conservation mismatch got %r exp %r" % (rec["conservation"], summary["conservation"]))
    got_dk = {d["license_no"]: d["kind"] for d in rec["diffs"]}
    if got_dk != summary["diff_kinds"]:
        probs.append("diff_kinds mismatch got %d exp %d" % (len(got_dk), len(summary["diff_kinds"])))
    got_df = {d["license_no"]: d["fields"] for d in rec["diffs"]}
    exp_df = {k: v for k, v in summary["diff_fields"].items() if summary["diff_kinds"].get(k) in ("field_mismatch", "status_mismatch", "event_missing_snapshot", "snapshot_missing_event")}
    if got_df != exp_df:
        probs.append("diff_fields mismatch")
    st = json.load(open(os.path.join(out_dir, "state.json"), encoding="utf-8"))
    wm = summary["watermark"]
    if (st["watermark"] or None) != wm:
        probs.append("watermark mismatch got %r exp %r" % (st["watermark"], wm))
    if st["counts"]["events_accepted"] != summary["ledger"]["events_accepted"] or st["counts"]["events_rejected"] != summary["ledger"]["events_rejected"]:
        probs.append("state counts mismatch %r" % st["counts"])
    return probs


if __name__ == "__main__":
    sys.path.insert(0, FIX)
    import reference
    name = sys.argv[1]
    input_dir = os.path.abspath(sys.argv[2])
    out_dir = tempfile.mkdtemp(prefix="xc_")
    r = run_solution(input_dir, out_dir)
    print("cli rc", r.returncode, r.stderr[-800:])
    summary = reference.compute_summary(input_dir)
    probs = compare(input_dir, out_dir, summary)
    print("PROBLEMS:", len(probs))
    for p in probs[:20]:
        print(" ", p)
