#!/usr/bin/env python3
"""Anti-cheat / leakage audit for problem 18706 (static, stdlib only).

Writes checks/out/audit_result.json: one entry per audit item with
PASS/FAIL plus the evidence (file:line or count).  Exit code 0 iff all PASS.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASK = os.path.join(ROOT, "harbor_task")
ENV = os.path.join(TASK, "environment")
SOL = os.path.join(TASK, "solution")
TESTS = os.path.join(TASK, "tests")
OUT = os.path.join(ROOT, "checks", "out")

FORBIDDEN_IN_SOLUTION = [
    (r"\b(socket|urllib|http\.client|requests|ftplib|smtplib)\b", "network module reference"),
    (r"expected/|fixtures|test_outputs|/tests\b|harbor_task", "reference to verifier or expected outputs"),
    (r"\b(hidden_case|dev_case|edge_case)\b", "branching on dataset name"),
    (r"os\.environ\[['\"](?!PYTHON)", "env-dependent behaviour"),
    (r"cph_[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}", "credential-like literal"),
]
FORBIDDEN_IN_INSTRUCTION = [
    (r"CHECK\|[A-Z0-9]+", "verifier CHECK id leaked into the statement"),
    (r"expected/summary\.json|reference\.py", "oracle file leaked into the statement"),
    (r"/tests\b|test_outputs\.py", "verifier path leaked into the statement"),
]


def iter_files(base, exts=None):
    for d, _, files in os.walk(base):
        for fn in sorted(files):
            p = os.path.join(d, fn)
            if exts and os.path.splitext(fn)[1] not in exts:
                continue
            yield p


def rel(p):
    return os.path.relpath(p, ROOT)


def scan(base, rules):
    hits = []
    for p in iter_files(base, {".py", ".sh", ".md", ".toml", ".json", ".txt"}):
        try:
            text = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            for pat, what in rules:
                if re.search(pat, line):
                    hits.append({"file": rel(p), "line": i, "what": what,
                                 "text": line.strip()[:160]})
    return hits


def main():
    items = []

    def add(aid, name, ok, evidence):
        items.append({"id": aid, "name": name, "status": "PASS" if ok else "FAIL",
                      "evidence": evidence})

    hits = scan(SOL, FORBIDDEN_IN_SOLUTION)
    add("AU1", "solution uses no network / no verifier references / no dataset-name branching / no credentials",
        not hits, hits[:20] or "0 hits across solution/ (%d files)" % len(list(iter_files(SOL))))

    hits = scan(os.path.join(TASK), FORBIDDEN_IN_INSTRUCTION)
    hits = [h for h in hits if h["file"].endswith("instruction.md")]
    add("AU2", "instruction.md does not leak verifier ids, oracle files or /tests paths",
        not hits, hits[:20] or "0 hits in instruction.md")

    leak_names = ("hidden_case", "hidden", "summary.json", "reference.py")
    leaked = []
    for p in iter_files(ENV):
        if any(n in rel(p) for n in leak_names):
            leaked.append(rel(p))
    add("AU3", "environment/ ships no hidden fixture, no expected/ and no oracle script",
        not leaked, leaked[:20] or "0 leaky paths in environment/")

    sol_py = len(list(iter_files(os.path.join(ENV, "app", "pipeline"), {".py"})))
    same = []
    env_pipe = os.path.join(ENV, "app", "pipeline")
    for p in iter_files(env_pipe, {".py"}):
        q = os.path.join(SOL, "files", "pipeline", os.path.basename(p))
        if os.path.exists(q) and open(p, "rb").read() == open(q, "rb").read():
            same.append(os.path.basename(p))
    add("AU4", "environment/app/pipeline is the broken legacy start, not the reference solution",
        not same, {"env_pipeline_files": sol_py, "identical_to_solution": same})

    tests_src = open(os.path.join(TESTS, "test_outputs.py"), encoding="utf-8").read()
    uses_oracle = ("expected" in tests_src and "SUMMARY|" in tests_src)
    hr = re.findall(r"hidden|dev_case|edge_case", tests_src)
    add("AU5", "verifier compares live CLI output against oracle-produced expected/ on 3 datasets",
        uses_oracle and len(hr) > 0,
        {"expected_mentions": tests_src.count("expected"), "dataset_mentions": len(hr),
         "check_count": len(re.findall(r"^CHECK\|", tests_src, re.M)) or tests_src.count("ck(")})

    # verifier must not import the solution; it only invokes the CLI as a subprocess
    bad = [l for l in tests_src.splitlines() if re.search(r"^\s*(from|import)\s+pipeline", l)]
    add("AU6", "verifier never imports solver code; it runs the CLI as a subprocess",
        not bad and "subprocess" in tests_src, bad[:10] or "0 pipeline imports; subprocess used")

    env_text = "\n".join(open(p, encoding="utf-8", errors="replace").read()
                         for p in iter_files(ENV, {".py", ".sh", ".md"}))
    add("AU7", "Dockerfile / app perform no network access or package installs",
        not re.search(r"\b(pip|apt-get|curl|wget|npm)\b", env_text),
        "no pip/apt-get/curl/wget/npm token in environment/")

    py_files = list(iter_files(SOL, {".py"}))
    third = []
    stdlib = set(getattr(sys, "stdlib_module_names", ()))
    for p in py_files:
        for line in open(p, encoding="utf-8").read().splitlines():
            m = re.match(r"\s*(?:from|import)\s+([A-Za-z_][\w]*)", line)
            if m and stdlib and m.group(1) not in stdlib and m.group(1) not in ("pipeline",):
                third.append("%s: %s" % (rel(p), line.strip()))
    add("AU8", "reference solution imports only the Python standard library",
        not third, third[:10] or "all imports stdlib (checked against sys.stdlib_module_names)")

    det = []
    for p in py_files + [os.path.join(TESTS, "test_outputs.py")]:
        t = open(p, encoding="utf-8").read()
        for pat in (r"random\.(?!Random\()", r"time\.time\(\)\s*[,)]", r"datetime\.now\(", r"hash\("):
            if re.search(pat, t):
                det.append("%s: %s" % (rel(p), pat))
    add("AU9", "no wall-clock / unseeded randomness / salted hash() in solution or verifier",
        not det, det[:10] or "0 hits")

    expected_under_env = [rel(p) for p in iter_files(ENV) if "/expected/" in p.replace("\\", "/")]
    add("AU10", "visible data comes with no answer key under environment/",
        not expected_under_env, expected_under_env[:10] or "0 expected/ files under environment/")

    ok = all(i["status"] == "PASS" for i in items)
    doc = {"task": "18706-daas-esignature-license-shared-ledger",
           "audited_at_utc": __import__("datetime").datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
           "items": items, "all_pass": ok}
    os.makedirs(OUT, exist_ok=True)
    json.dump(doc, open(os.path.join(OUT, "audit_result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    for i in items:
        print("AUDIT|%s|%s|%s" % (i["id"], i["status"], i["name"]))
    print("AUDIT_SUMMARY|items=%d|pass=%d|all_pass=%s" % (
        len(items), sum(1 for i in items if i["status"] == "PASS"), ok))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
