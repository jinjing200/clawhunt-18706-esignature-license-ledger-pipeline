#!/usr/bin/env python3
"""Local re-run harness for problem 18706 (no docker / no pytest needed).

Modes
  oracle       install solution/files/pipeline into a throw-away APP_DIR, run the
               verifier tests/test_outputs.py -> expect reward 1 (all CHECK pass)
  empty        run the verifier against the untouched legacy app/ -> expect reward 0
  mutants      run checks/mutation.py (kill mutants must be KILLED, eq mutant SURVIVES)
  determinism  run the solved CLI twice on dev and edge, compare sha256 of every
               output file -> expect 100% identical
  all          oracle + empty + mutants + determinism, writes checks/out/verify_all.json

Usage:  python3 checks/verify.py --mode all
Exit code 0 only if every requested mode meets its expectation.
Only the Python standard library is used; nothing is downloaded.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASK = os.path.join(ROOT, "harbor_task")
ENV_APP = os.path.join(TASK, "environment", "app")
SOLUTION = os.path.join(TASK, "solution")
TESTS = os.path.join(TASK, "tests")
OUT = os.path.join(ROOT, "checks", "out")


def run_tests(app_dir, timeout=900):
    env = dict(os.environ)
    env["APP_DIR"] = app_dir
    env["FIXTURES_DIR"] = os.path.join(TESTS, "fixtures")
    env["PYTHON"] = sys.executable
    t0 = time.time()
    p = subprocess.run([sys.executable, os.path.join(TESTS, "test_outputs.py")],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                       universal_newlines=True, timeout=timeout)
    elapsed = round(time.time() - t0, 2)
    total = passed = 0
    failed, groups = [], {}
    for line in p.stdout.splitlines():
        if line.startswith("CHECK|"):
            parts = line.split("|")
            cid, grp, status = parts[1], parts[2], parts[3]
            g = groups.setdefault(grp, {"total": 0, "passed": 0, "failed": 0})
            g["total"] += 1
            if status == "PASS":
                g["passed"] += 1
                passed += 1
            else:
                g["failed"] += 1
                failed.append(cid)
            total += 1
    reward = 1 if (p.returncode == 0 and not failed and total > 0) else 0
    return {"rc": p.returncode, "total": total, "passed": passed, "failed": failed,
            "groups": groups, "reward": reward, "seconds": elapsed}


def make_app(solved):
    tmp = tempfile.mkdtemp(prefix="verify18706_")
    app = os.path.join(tmp, "app")
    shutil.copytree(ENV_APP, app)
    if solved:
        env = dict(os.environ)
        env["APP_DIR"] = app
        subprocess.run(["bash", os.path.join(SOLUTION, "solve.sh")], env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=True)
    return tmp, app


def sha_dir(path):
    out = {}
    for base, _, files in os.walk(path):
        for fn in sorted(files):
            full = os.path.join(base, fn)
            h = hashlib.sha256(open(full, "rb").read()).hexdigest()
            out[os.path.relpath(full, path)] = h
    return out


def mode_oracle():
    tmp, app = make_app(True)
    try:
        r = run_tests(app)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    r["expect"] = "reward 1 (93/93)"
    r["ok"] = r["reward"] == 1 and r["failed"] == []
    json.dump(r, open(os.path.join(OUT, "verify_oracle.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    return r


def mode_empty():
    tmp, app = make_app(False)
    try:
        r = run_tests(app)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    r["expect"] = "reward 0 (legacy app fails)"
    r["ok"] = r["reward"] == 0
    json.dump(r, open(os.path.join(OUT, "verify_empty.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    return r


def mode_mutants():
    t0 = time.time()
    p = subprocess.run([sys.executable, os.path.join(ROOT, "checks", "mutation.py")],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True, timeout=1800)
    res = json.load(open(os.path.join(OUT, "mutation_result.json"), encoding="utf-8"))
    kills = [x for x in res if x.get("kind") == "kill"]
    eqs = [x for x in res if x.get("kind") == "eq"]
    r = {"mutants_kill_total": len(kills),
         "mutants_kill_killed": sum(1 for x in kills if x.get("status") == "KILLED"),
         "mutants_eq_total": len(eqs),
         "mutants_eq_survived": sum(1 for x in eqs if x.get("reward") == 1),
         "patch_failed": [x["id"] for x in res if x.get("status") == "PATCH-FAILED"],
         "seconds": round(time.time() - t0, 2), "rc": p.returncode}
    r["ok"] = (r["mutants_kill_total"] >= 6 and r["mutants_kill_killed"] == r["mutants_kill_total"]
               and r["mutants_eq_total"] >= 1 and r["mutants_eq_survived"] == r["mutants_eq_total"]
               and not r["patch_failed"])
    return r


def mode_determinism():
    tmp, app = make_app(True)
    detail = {}
    ok = True
    try:
        for ds in ("dev", "edge"):
            a = os.path.join(tmp, ds + "_1")
            b = os.path.join(tmp, ds + "_2")
            for outdir in (a, b):
                subprocess.run([sys.executable, "-m", "pipeline.cli", "run",
                                "--input", os.path.join(app, "data", ds), "--out", outdir],
                               cwd=app, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=True)
            ha, hb = sha_dir(a), sha_dir(b)
            same = ha == hb
            ok = ok and same
            detail[ds] = {"files": len(ha), "identical": same}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    r = {"datasets": detail, "ok": ok}
    json.dump(r, open(os.path.join(OUT, "verify_determinism.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="all",
                    choices=["oracle", "empty", "mutants", "determinism", "all"])
    ap.add_argument("--json", action="store_true", help="print the result document")
    args = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    doc = {"task": "18706-daas-esignature-license-shared-ledger", "mode": args.mode, "results": {}}
    if args.mode in ("oracle", "all"):
        r = mode_oracle()
        doc["results"]["oracle"] = r
        print("ORACLE      reward=%d checks=%d/%d seconds=%s ok=%s" %
              (r["reward"], r["passed"], r["total"], r["seconds"], r["ok"]))
    if args.mode in ("empty", "all"):
        r = mode_empty()
        doc["results"]["empty"] = r
        print("EMPTY       reward=%d checks=%d/%d seconds=%s ok=%s" %
              (r["reward"], r["passed"], r["total"], r["seconds"], r["ok"]))
    if args.mode in ("mutants", "all"):
        r = mode_mutants()
        doc["results"]["mutants"] = r
        print("MUTANTS     kill=%d/%d eq_survived=%d/%d seconds=%s ok=%s" %
              (r["mutants_kill_killed"], r["mutants_kill_total"], r["mutants_eq_survived"],
               r["mutants_eq_total"], r["seconds"], r["ok"]))
    if args.mode in ("determinism", "all"):
        r = mode_determinism()
        doc["results"]["determinism"] = r
        print("DETERMINISM %s ok=%s" % (r["datasets"], r["ok"]))
    all_ok = all(v["ok"] for v in doc["results"].values())
    doc["all_ok"] = all_ok
    if args.mode == "all":
        json.dump(doc, open(os.path.join(OUT, "verify_all.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
    print("VERIFY|%s|all_ok=%s" % (args.mode, all_ok))
    if args.json:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
