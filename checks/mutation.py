"""Single-point mutations of the reference solution, to prove the verifier bites.

Each mutant patches exactly one place in a throw-away copy of solution/files/pipeline,
then runs tests/test_outputs.py against it.  A mutant is KILLED when at least one
CHECK fails (reward 0).  Equivalence mutants must SURVIVE (reward 1).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOLUTION = os.path.join(ROOT, "harbor_task", "solution", "files")
TESTS = os.path.join(ROOT, "harbor_task", "tests")

# id, kind, file, old, new, what it breaks
MUTANTS = [
    ("M1", "kill", "spec.py",
     "USCC_WEIGHTS = [1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28]",
     "USCC_WEIGHTS = [1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 27]",
     "USCC mod-31 weight table: every org holder/license check slides to the wrong check char"),
    ("M2", "kill", "spec.py",
     "    return add_months(d, months) - timedelta(days=1)",
     "    return add_months(d, months)",
     "valid_until off by one day (anniversary instead of day-before), breaks expiry + expiring_soon boundaries"),
    ("M3", "kill", "engine.py",
     '    active.sort(key=lambda e: (e["event_time"], e["event_id"]))',
     '    active.sort(key=lambda e: (e["event_time"], e["event_id"]), reverse=True)',
     "same event_time ordered by descending event_id: tie-break rule reversed"),
    ("M4", "kill", "replay.py",
     '            if rec["status"] not in ("active", "suspended"):\n                return False, "illegal_transition"',
     '            if rec["status"] not in ("active",):\n                return False, "illegal_transition"',
     "cancel no longer allowed from suspended (state machine narrowed)"),
    ("M5", "kill", "masking.py",
     '    if op == "keep_first":\n        keep = int(rule["keep"])\n        tail = int(rule["tail"])\n        return value[:keep] + m * tail',
     '    if op == "keep_first":\n        keep = int(rule["keep"])\n        tail = int(rule["tail"])\n        return value[:keep] + "*" * tail',
     "keep_first hard-codes '*' instead of spec mask_char"),
    ("M6", "kill", "reconcile.py",
     '    counts["total_compared"] = sum(counts.values())',
     '    counts["total_compared"] = counts["matched"] + counts["status_mismatch"]',
     "total_compared drops the mismatch/orphan buckets: conservation identities break"),
    ("M7", "kill", "engine.py",
     '    after = [e for e in parsed if e["event_time"][:10] > as_of_iso]\n    active = [e for e in parsed if e["event_time"][:10] <= as_of_iso]',
     '    after = [e for e in parsed if e["event_time"][:10] > "9999-12-31"]\n    active = list(parsed)',
     "as_of filter removed: future events leak into today's ledger"),
    ("M8", "kill", "replay.py",
     '    if (vu - as_of_date).days <= rec["reminder_days"]:',
     '    if (vu - as_of_date).days <= 0:',
     "expiring_soon window collapsed to 0 days: reminder_days ignored"),
    ("M9", "eq", "export.py",
     '            rec["last_event_id"], rec["last_event_time"],',
     '            rec["last_event_id"], rec["last_event_time"],',
     "no-op cosmetic edit (equivalent mutant: must survive)"),
]


def run_tests(app_dir, timeout=900):
    env = dict(os.environ)
    env["APP_DIR"] = app_dir
    env["FIXTURES_DIR"] = os.path.join(TESTS, "fixtures")
    p = subprocess.run([sys.executable, os.path.join(TESTS, "test_outputs.py")],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                       universal_newlines=True, timeout=timeout)
    failed, total, passed = [], 0, 0
    for line in p.stdout.splitlines():
        if line.startswith("CHECK|"):
            parts = line.split("|")
            total += 1
            if parts[3] == "PASS":
                passed += 1
            else:
                failed.append(parts[1])
        if line.startswith("SUMMARY|"):
            parts = dict(kv.split("=", 1) for kv in line.split("|")[1:])
            total, passed = int(parts["total"]), int(parts["passed"])
    return {"rc": p.returncode, "total": total, "passed": passed, "failed": failed,
            "reward": 1 if (p.returncode == 0 and not failed and total > 0) else 0}


def main():
    results = []
    for mid, kind, fname, old, new, what in MUTANTS:
        tmp = tempfile.mkdtemp(prefix="mut_%s_" % mid)
        try:
            app = os.path.join(tmp, "app")
            shutil.copytree(SOLUTION, app)
            path = os.path.join(app, "pipeline", fname)
            src = open(path, encoding="utf-8").read()
            if old not in src:
                results.append({"id": mid, "kind": kind, "file": fname, "what": what,
                                "status": "PATCH-FAILED", "note": "anchor not found"})
                continue
            open(path, "w", encoding="utf-8").write(src.replace(old, new, 1))
            r = run_tests(app)
            killed = r["reward"] == 0
            status = ("KILLED" if killed else "SURVIVED") if kind == "kill" else \
                     ("SURVIVED (as expected)" if not killed else "KILLED (unexpected)")
            results.append({"id": mid, "kind": kind, "file": fname, "what": what, "status": status,
                            "reward": r["reward"], "checks_total": r["total"],
                            "checks_failed": r["total"] - r["passed"],
                            "first_failed_check": r["failed"][0] if r["failed"] else None,
                            "failed_checks": r["failed"]})
            print("%s %-8s %-14s reward=%d failed=%d first=%s" % (mid, kind, status, r["reward"],
                  r["total"] - r["passed"], r["failed"][0] if r["failed"] else "-"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    out = os.path.join(ROOT, "checks", "out", "mutation_result.json")
    json.dump(results, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    kills = [r for r in results if r.get("kind") == "kill"]
    print("summary: kill mutants %d/%d killed; equivalence mutants %d survived" % (
        sum(1 for r in kills if r.get("status") == "KILLED"), len(kills),
        sum(1 for r in results if r.get("kind") == "eq" and r.get("reward") == 1)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
