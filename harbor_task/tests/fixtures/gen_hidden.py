#!/usr/bin/env python3
"""Deterministic generator for problem 18706 fixtures.

Writes a complete input directory (spec/, events/, snapshot/) plus
expected/summary.json computed by reference.py (the independent oracle).

    python3 gen_hidden.py --out DIR --preset hidden [--licenses 20000] [--seed 18706]

Presets: hidden (default, the real verifier fixture, >=20k licenses / >=60k events),
         dev    (small development fixture with a third, different license_types set).
Stdlib only, python3.9 compatible.
"""
import argparse
import csv
import json
import os
import random
import shutil
import sys
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import reference  # noqa: E402

USCC_CHARS = reference.USCC_CHARS
EVENT_COLUMNS = reference.EVENT_COLUMNS

PRESETS = {
    "hidden": {
        "reference_date": "2027-03-31",
        "types": [
            ("C01", "营业执照", 1, "2014-01-01", "2019-12-31", "org", "91", 18, 36, 30, 45, "uscc"),
            ("C01", "营业执照", 2, "2020-01-01", "2023-12-31", "org", "91", 18, 48, 60, 60, "uscc"),
            ("C01", "营业执照", 3, "2024-01-01", "", "org", "91|92|93", 18, 60, 90, 90, "uscc"),
            ("C02", "食品经营许可证", 1, "2015-01-01", "2021-12-31", "org", "91", 18, 24, 30, 30, "uscc"),
            ("C02", "食品经营许可证", 2, "2022-01-01", "", "org", "91|92", 18, 36, 60, 60, "uscc"),
            ("C03", "医师执业证书", 1, "2016-01-01", "2022-12-31", "person", "YS", 12, 36, 30, 60, "idcard"),
            ("C03", "医师执业证书", 2, "2023-01-01", "", "person", "YS", 15, 48, 90, 90, "idcard"),
            ("C04", "特种作业操作证", 1, "2017-01-01", "", "person", "TZ", 14, 24, 0, 30, "idcard"),
        ],
        "masking": {
            "mask_char": "*",
            "rules": {
                "holder_name": {"op": "keep_first", "keep": 1, "tail": 3},
                "holder_id": {"op": "keep_edges", "prefix": 4, "suffix": 2},
                "contact_phone": {"op": "keep_edges", "prefix": 3, "suffix": 4},
                "contact_email": {"op": "email_local", "keep_local_first": 2, "local_mask_len": 4},
            },
        },
        "licenses": 20000,
        "min_events": 60000,
        "seed": 18706,
    },
    "dev": {
        "reference_date": "2026-06-30",
        "types": [
            ("D1", "营业执照", 1, "2015-01-01", "2020-12-31", "org", "91", 18, 36, 30, 30, "uscc"),
            ("D1", "营业执照", 2, "2021-01-01", "", "org", "91|92", 18, 60, 60, 60, "uscc"),
            ("D2", "食品许可证", 1, "2016-01-01", "2022-12-31", "org", "91", 18, 24, 30, 30, "uscc"),
            ("D2", "食品许可证", 2, "2023-01-01", "", "org", "91|92", 18, 36, 60, 45, "uscc"),
            ("D3", "教师执业证", 1, "2017-01-01", "", "person", "JS", 12, 36, 30, 60, "idcard"),
            ("D4", "导游证", 1, "2018-01-01", "", "person", "DY", 12, 24, 0, 30, "idcard"),
        ],
        "masking": {
            "mask_char": "#",
            "rules": {
                "holder_name": {"op": "keep_first", "keep": 1, "tail": 1},
                "holder_id": {"op": "keep_edges", "prefix": 4, "suffix": 1},
                "contact_phone": {"op": "keep_edges", "prefix": 3, "suffix": 2},
                "contact_email": {"op": "email_local", "keep_local_first": 2, "local_mask_len": 2},
            },
        },
        "licenses": 900,
        "min_events": 2600,
        "seed": 18707,
    },
}


def uscc(body17):
    assert len(body17) == 17, body17
    tot = sum(USCC_CHARS.index(body17[i]) * reference.USCC_W[i] for i in range(17))
    return body17 + USCC_CHARS[(31 - tot % 31) % 31]


def idcard(body17):
    tot = sum(int(body17[i]) * reference.ID_W[i] for i in range(17))
    return body17 + reference.ID_C[tot % 11]


def add_months(d, m):
    return reference.add_months(d, m)


class Gen(object):
    def __init__(self, preset, n_lic, seed):
        self.cfg = PRESETS[preset]
        self.rng = random.Random(seed)
        self.as_of = date(int(self.cfg["reference_date"][:4]), int(self.cfg["reference_date"][5:7]),
                          int(self.cfg["reference_date"][8:10]))
        self.snap_date = self.as_of - timedelta(days=180)
        self.snap_iso = self.snap_date.isoformat()
        self.n_lic = n_lic
        self.seed = seed
        self.types = []
        for row in self.cfg["types"]:
            self.types.append({
                "type_code": row[0], "type_name": row[1], "version": row[2],
                "effective_from": row[3], "effective_to": row[4], "holder_kind": row[5],
                "number_prefix": row[6], "number_length": row[7], "valid_months": row[8],
                "grace_days": row[9], "reminder_days": row[10], "holder_id_rule": row[11]})
        self.by_code = {}
        for t in self.types:
            self.by_code.setdefault(t["type_code"], []).append(t)
        self.counters = {}
        self.evid = 0
        self.records = []          # list of ("event", dict) | ("raw_jsonl", str) | ("raw_xml", str) | ("bad_csv_width", dict)
        self.org_holders = [uscc("91" + "%015d" % k) for k in range(1, 1501)]
        self.person_holders = []
        for k in range(1, 1501):
            y = 1960 + k % 40
            mo = 1 + k % 12
            dd = 1 + k % 28
            self.person_holders.append(idcard("110101%04d%02d%02d%03d" % (y, mo, dd, k % 1000)))
        self.used_lic = set()
        self.issued = []

    # ---------- ids ----------
    def next_evid(self):
        self.evid += 1
        return "EV%08d" % self.evid

    def new_license_no(self, ver):
        prefs = [p for p in ver["number_prefix"].split("|") if p]
        pref = prefs[self.rng.randrange(len(prefs))]
        key = (pref, ver["number_length"])
        while True:
            n = self.counters.get(key, 0) + 1
            self.counters[key] = n
            if ver["holder_kind"] == "org":
                body = pref + "%015d" % n
                no = uscc(body)
            else:
                body = pref + ("%0" + str(ver["number_length"] - len(pref)) + "d") % n
                no = body
            if no not in self.used_lic:
                self.used_lic.add(no)
                return no

    def pick_version(self, only_code=None):
        cands = []
        for code in self.by_code:
            if only_code and code != only_code:
                continue
            for v in self.by_code[code]:
                cands.append(v)
        return cands[self.rng.randrange(len(cands))]

    def holder_for(self, ver, idx=None):
        if ver["holder_kind"] == "org":
            return self.org_holders[self.rng.randrange(len(self.org_holders))]
        return self.person_holders[self.rng.randrange(len(self.person_holders))]

    def holder_name(self, kind, tag=None):
        if kind == "org":
            return "机构%05d公司" % self.rng.randrange(100000)
        return "人员%05d" % self.rng.randrange(100000)

    def phone(self):
        return "138%08d" % self.rng.randrange(100000000)

    def email(self):
        return "u%05d@example.gov.cn" % self.rng.randrange(100000)

    def rand_dt(self, d, hour=None):
        h = hour if hour is not None else self.rng.randrange(8, 19)
        return "%sT%02d:%02d:%02d" % (d.isoformat(), h, self.rng.randrange(60), self.rng.randrange(60))

    def event(self, et, lic, tm, **kw):
        ev = {k: "" for k in EVENT_COLUMNS}
        ev.update({"event_id": self.next_evid(), "event_time": tm, "event_type": et, "license_no": lic})
        for k, v in kw.items():
            ev[k] = v
        ev["changes"] = None
        if "changes" in kw and kw["changes"] is not None:
            ev["changes"] = kw["changes"]
        self.records.append(("event", ev))
        return ev

    def add_raw(self, kind, payload):
        self.records.append((kind, payload))

    # ---------- story ----------
    def issue_date_window(self, ver):
        lo = date(int(ver["effective_from"][:4]), int(ver["effective_from"][5:7]), int(ver["effective_from"][8:10]))
        hi = self.as_of - timedelta(days=2)
        if ver["effective_to"]:
            et = date(int(ver["effective_to"][:4]), int(ver["effective_to"][5:7]), int(ver["effective_to"][8:10]))
            hi = min(hi, et)
        days = (hi - lo).days
        return lo + timedelta(days=self.rng.randrange(days))

    def make_license(self, ver=None, issue_d=None, holder=None, lic=None):
        ver = ver or self.pick_version()
        issue_d = issue_d or self.issue_date_window(ver)
        lic = lic or self.new_license_no(ver)
        holder = holder or self.holder_for(ver)
        name = self.holder_name(ver["holder_kind"])
        rec = {
            "license_no": lic, "ver": ver, "type_code": ver["type_code"], "holder_id": holder,
            "holder_name": name, "contact_phone": self.phone(), "contact_email": self.email(),
            "issue_d": issue_d,
            "valid_until": add_months(issue_d, ver["valid_months"]) - timedelta(days=1),
        }
        self.event("issue", lic, self.rand_dt(issue_d, 8 + self.rng.randrange(3)),
                   type_code=ver["type_code"], holder_id=holder, holder_name=name,
                   contact_phone=rec["contact_phone"], contact_email=rec["contact_email"],
                   issue_date=issue_d.isoformat())
        self.issued.append(rec)
        return rec

    def in_past(self, d):
        return d < self.as_of - timedelta(days=1)

    def gen_license_story(self, rec, depth=0):
        rng = self.rng
        ver = rec["ver"]
        lic = rec["license_no"]
        issue_d = rec["issue_d"]
        r = rng.random()
        status = "active"
        cur_valid = rec["valid_until"]

        # expiry-driven renew or stop
        if not self.in_past(cur_valid):
            pass
        else:
            if rng.random() < 0.35:
                grace = ver["grace_days"]
                if rng.random() < 0.8:
                    d = cur_valid + timedelta(days=rng.randrange(1, max(2, grace + 1)))
                else:
                    d = cur_valid + timedelta(days=grace + rng.randrange(1, 30))
                if d < self.as_of:
                    nv = ver
                    new_lic = self.new_license_no(nv)
                    self.event("renew", new_lic, self.rand_dt(d, 10), replaces=lic,
                               issue_date=d.isoformat(), holder_id=rec["holder_id"] if rng.random() < 0.5 else "")
                    status = "superseded"
                    if d <= cur_valid + timedelta(days=grace):
                        rec["renewed_to"] = new_lic
                        if depth < 2:
                            self.issued.append({"license_no": new_lic, "ver": nv, "type_code": nv["type_code"],
                                                "holder_id": rec["holder_id"], "holder_name": rec["holder_name"],
                                                "contact_phone": rec["contact_phone"], "contact_email": rec["contact_email"],
                                                "issue_d": d,
                                                "valid_until": add_months(d, nv["valid_months"]) - timedelta(days=1)})
                            return
            # cancel path
            if status == "active" and rng.random() < 0.10:
                d = issue_d + timedelta(days=rng.randrange(5, 120))
                if d < self.as_of:
                    self.event("cancel", lic, self.rand_dt(d, 15))
                    status = "cancelled"
                    x = rng.random()
                    if x < 0.30 and depth < 1:
                        # 注销后重发: brand new number for the same holder, after cancel
                        d2 = d + timedelta(days=rng.randrange(10, 90))
                        if d2 < self.as_of:
                            self.make_license(ver=ver, issue_d=d2, holder=rec["holder_id"])
                    elif x < 0.36:
                        # illegal: change after cancel
                        self.event("change", lic, self.rand_dt(d + timedelta(days=3)), changes={"holder_name": "已注销更名"})
                    elif x < 0.42:
                        # illegal: reissue cancelled number
                        self.event("issue", lic, self.rand_dt(d + timedelta(days=5)), type_code=ver["type_code"],
                                   holder_id=rec["holder_id"], holder_name="复用注销号", contact_phone=self.phone(),
                                   contact_email=self.email(), issue_date=(d + timedelta(days=5)).isoformat())
            # suspend path
            if status == "active" and rng.random() < 0.07:
                d = issue_d + timedelta(days=rng.randrange(3, 90))
                if d < self.as_of:
                    self.event("suspend", lic, self.rand_dt(d, 15))
                    status = "suspended"
                    y = rng.random()
                    d2 = d + timedelta(days=rng.randrange(2, 60))
                    if y < 0.60 and d2 < self.as_of:
                        self.event("reinstate", lic, self.rand_dt(d2, 11))
                        status = "active"
                    elif y < 0.80 and d2 < self.as_of:
                        self.event("cancel", lic, self.rand_dt(d2, 11))
                        status = "cancelled"
                    else:
                        if d2 < self.as_of and rng.random() < 0.5:
                            self.event("change", lic, self.rand_dt(d2, 11), changes={"contact_phone": "13900000000"})
            # reissue path
            if status == "active" and rng.random() < 0.05:
                d = issue_d + timedelta(days=rng.randrange(10, 200))
                if d < self.as_of and depth < 1:
                    nv = self.pick_version(only_code=ver["type_code"])
                    # issue date must fall inside a valid version window; choose newest applicable
                    ver2, _ = reference.Types.__new__(reference.Types), None
                    cand = [v for v in self.by_code[ver["type_code"]]
                            if v["effective_from"] <= d.isoformat() and (not v["effective_to"] or d.isoformat() <= v["effective_to"])]
                    if cand:
                        nv = sorted(cand, key=lambda v: (v["effective_from"], v["version"]))[-1]
                        new_lic = self.new_license_no(nv)
                        self.event("reissue", new_lic, self.rand_dt(d, 12), type_code=ver["type_code"],
                                   replaces=lic, issue_date=d.isoformat())
                        status = "superseded"
                        self.issued.append({"license_no": new_lic, "ver": nv, "type_code": nv["type_code"],
                                            "holder_id": rec["holder_id"], "holder_name": rec["holder_name"],
                                            "contact_phone": rec["contact_phone"], "contact_email": rec["contact_email"],
                                            "issue_d": d,
                                            "valid_until": add_months(d, nv["valid_months"]) - timedelta(days=1)})
            # plain changes
            if status == "active" and rng.random() < 0.30:
                d = issue_d + timedelta(days=rng.randrange(2, 60))
                if d < self.as_of:
                    field = rng.choice(["holder_name", "contact_phone", "contact_email"])
                    val = {"holder_name": "更名%05d" % rng.randrange(100000), "contact_phone": self.phone(),
                           "contact_email": self.email()}[field]
                    self.event("change", lic, self.rand_dt(d, 14), changes={field: val})
                    if rng.random() < 0.03:
                        # same timestamp, different field -> must be ordered by event_id
                        field2 = rng.choice([f for f in ("holder_name", "contact_phone", "contact_email") if f != field])
                        val2 = {"holder_name": "更名%05d" % rng.randrange(100000), "contact_phone": self.phone(),
                                "contact_email": self.email()}[field2]
                        self.event("change", lic, self.records[-1][1]["event_time"], changes={field2: val2})
            # illegal noise
            if status == "active" and rng.random() < 0.02:
                self.event("reinstate", lic, self.rand_dt(issue_d + timedelta(days=4)), )
            if status == "cancelled" and rng.random() < 0.05:
                self.event("cancel", lic, self.rand_dt(issue_d + timedelta(days=6)))
            if rng.random() < 0.015:
                d = self.as_of + timedelta(days=rng.randrange(1, 120))
                self.event("change", lic, self.rand_dt(d), changes={"holder_name": "未来更名%05d" % rng.randrange(1000)})

    def add_noise(self, n):
        rng = self.rng
        for _ in range(n):
            kind = rng.randrange(14)
            evid = self.next_evid()
            lic_any = rng.choice(self.issued)["license_no"] if self.issued else uscc("91" + "%015d" % 990001)
            tm = self.rand_dt(self.as_of - timedelta(days=rng.randrange(5, 900)))
            if kind == 0:
                # unknown license type
                ver = self.pick_version()
                self.raw_event(evid, tm, "issue", self.new_license_no(ver), type_code="ZZ",
                               holder_id=self.holder_for(ver), holder_name="未知类型", contact_phone=self.phone(),
                               contact_email=self.email(), issue_date=tm[:10])
            elif kind == 1:
                ver = self.pick_version()
                self.raw_event(evid, tm, "issue", self.new_license_no(ver), type_code=ver["type_code"],
                               holder_id="12345", holder_name="坏证件号", contact_phone=self.phone(),
                               contact_email=self.email(), issue_date=tm[:10])
            elif kind == 2:
                ver = self.pick_version()
                tm = self.rand_dt(self.issue_date_window(ver))
                if ver["holder_kind"] == "org":
                    body = ver["number_prefix"].split("|")[0] + "%015d" % rng.randrange(500000, 900000)
                    bad = body + ("A" if uscc(body)[17] != "A" else "B")
                else:
                    bad = ver["number_prefix"].split("|")[0] + "12A4"
                self.raw_event(evid, tm, "issue", bad, type_code=ver["type_code"],
                               holder_id=self.holder_for(ver), holder_name="坏证照号", contact_phone=self.phone(),
                               contact_email=self.email(), issue_date=tm[:10])
            elif kind == 3:
                # prefix mismatch: org USCC starting 95 for hidden v3 prefixes 91|92|93
                ver = [v for v in self.types if v["holder_kind"] == "org"][-1]
                bad = uscc("95" + "%015d" % rng.randrange(500000, 900000))
                self.raw_event(evid, tm, "issue", bad, type_code=ver["type_code"],
                               holder_id=self.holder_for(ver), holder_name="前缀不符", contact_phone=self.phone(),
                               contact_email=self.email(), issue_date=tm[:10])
            elif kind == 4:
                self.raw_event(evid, tm, "amend", lic_any, type_code="C01")
            elif kind == 5:
                ver = self.pick_version()
                self.raw_event(evid, tm, "issue", self.new_license_no(ver), type_code=ver["type_code"],
                               holder_id=self.holder_for(ver), contact_phone=self.phone(),
                               contact_email=self.email(), issue_date=tm[:10])
            elif kind == 6:
                self.raw_event(evid, tm, "change", lic_any, changes={"status": "cancelled"})
            elif kind == 7:
                self.raw_event(evid, "2026-13-01T10:00:00", "change", lic_any, changes={"holder_name": "时间错"})
            elif kind == 8:
                ver = self.pick_version()
                self.raw_event(evid, tm, "issue", self.new_license_no(ver), type_code=ver["type_code"],
                               holder_id=self.holder_for(ver), holder_name="日期错", contact_phone=self.phone(),
                               contact_email=self.email(), issue_date="2021-02-30")
            elif kind == 9:
                # duplicate event id (reuse EV00000001 which is always an issue event)
                ev = {k: "" for k in EVENT_COLUMNS}
                ver = self.pick_version()
                ev.update({"event_id": "EV%08d" % rng.randrange(1, max(2, self.evid)), "event_time": tm,
                           "event_type": "change", "license_no": lic_any,
                           "changes": {"holder_name": "重复事件号"}})
                self.records.append(("event", ev))
            elif kind == 10:
                self.add_raw("raw_jsonl", '{"event_id": "%s", "event_time": "%s", "event_type": "change"' % (evid, tm))
            elif kind == 11:
                self.raw_event(evid, tm, "change", lic_any, changes={})
            elif kind == 12:
                # change unknown license -> accepted ingest, rejected replay
                self.raw_event(evid, tm, "change", uscc("91" + "%015d" % rng.randrange(800000, 899999)),
                               changes={"holder_name": "无此证"})
            elif kind == 13:
                # issue before any type version effective
                ver = self.types[0]
                self.raw_event(evid, "2012-05-05T10:00:00", "issue", self.new_license_no(ver),
                               type_code=ver["type_code"], holder_id=self.holder_for(ver), holder_name="太早",
                               contact_phone=self.phone(), contact_email=self.email(), issue_date="2012-05-05")

    def raw_event(self, evid, tm, et, lic, **kw):
        ev = {k: "" for k in EVENT_COLUMNS}
        ev.update({"event_id": evid, "event_time": tm, "event_type": et, "license_no": lic})
        for k, v in kw.items():
            ev[k] = v
        ev["changes"] = kw.get("changes")
        self.records.append(("event", ev))

    def extra_changes(self, target):
        rng = self.rng
        pool = [r for r in self.issued if r["issue_d"] < self.as_of - timedelta(days=30)]
        n_events = sum(1 for k, _ in self.records if k == "event")
        safety = 0
        while n_events < target and safety < 400000:
            safety += 1
            rec = pool[rng.randrange(len(pool))]
            d = rec["issue_d"] + timedelta(days=rng.randrange(2, 60))
            if d >= self.as_of:
                d = self.as_of - timedelta(days=rng.randrange(1, 30))
            if d <= rec["issue_d"]:
                continue
            self.event("change", rec["license_no"], self.rand_dt(d),
                       changes={"contact_phone": self.phone()})
            n_events += 1

    # ---------- files ----------
    def write_events(self, out_dir, n_files_jsonl=4, n_csv=2, n_psv=1, n_xml=1):
        rng = self.rng
        evdir = os.path.join(out_dir, "events")
        if os.path.isdir(evdir):
            shutil.rmtree(evdir)
        os.makedirs(evdir)
        nfiles = n_files_jsonl + n_csv + n_psv + n_xml
        buckets = [[] for _ in range(nfiles)]
        for kind, payload in self.records:
            if kind == "raw_jsonl":
                buckets[rng.randrange(n_files_jsonl)].append((kind, payload))
            elif kind == "event":
                x = rng.random()
                if x < 0.55:
                    b = rng.randrange(n_files_jsonl)
                elif x < 0.82:
                    b = n_files_jsonl + rng.randrange(n_csv)
                elif x < 0.92:
                    b = n_files_jsonl + n_csv
                else:
                    b = n_files_jsonl + n_csv + n_psv
                buckets[b].append((kind, payload))
        names = []
        for i in range(n_files_jsonl):
            names.append(("e%02d.jsonl" % (i + 1), "jsonl"))
        for i in range(n_csv):
            names.append(("e%02d.csv" % (n_files_jsonl + i + 1), "csv"))
        for i in range(n_psv):
            names.append(("e%02d.psv" % (n_files_jsonl + n_csv + i + 1), "psv"))
        for i in range(n_xml):
            names.append(("e%02d.xml" % (n_files_jsonl + n_csv + n_psv + i + 1), "xml"))
        for (fname, fmt), bucket in zip(names, buckets):
            path = os.path.join(evdir, fname)
            if fmt == "jsonl":
                with open(path, "w", encoding="utf-8") as fh:
                    for kind, p in bucket:
                        if kind == "raw_jsonl":
                            fh.write(p + "\n")
                        else:
                            o = {k: p[k] for k in EVENT_COLUMNS if k != "changes"}
                            if p.get("changes") is not None:
                                o["changes"] = p["changes"]
                            fh.write(json.dumps(o, ensure_ascii=False) + "\n")
            elif fmt == "csv":
                with open(path, "w", encoding="utf-8", newline="") as fh:
                    w = csv.writer(fh, lineterminator="\n")
                    w.writerow(EVENT_COLUMNS)
                    for kind, p in bucket:
                        row = []
                        for k in EVENT_COLUMNS:
                            if k == "changes":
                                row.append(json.dumps(p["changes"], ensure_ascii=False) if p.get("changes") is not None else "")
                            else:
                                row.append(p[k])
                        w.writerow(row)
            elif fmt == "psv":
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write("|".join(EVENT_COLUMNS) + "\n")
                    for kind, p in bucket:
                        vals = []
                        for k in EVENT_COLUMNS:
                            if k == "changes":
                                if p.get("changes"):
                                    vals.append(";".join("%s=%s" % (a, b) for a, b in sorted(p["changes"].items())))
                                else:
                                    vals.append("")
                            else:
                                vals.append(str(p[k]).replace("|", " ").replace(";", " ").replace("=", " "))
                        fh.write("|".join(vals) + "\n")
            else:
                import xml.sax.saxutils as sx
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write('<?xml version="1.0" encoding="UTF-8"?>\n<events>\n')
                    for kind, p in bucket:
                        o = {k: p[k] for k in EVENT_COLUMNS if k != "changes"}
                        if p.get("changes") is not None:
                            o["changes"] = p["changes"]
                        fh.write("  <event>%s</event>\n" % sx.escape(json.dumps(o, ensure_ascii=False)))
                    fh.write("</events>\n")
            names[names.index((fname, fmt))] = (fname, fmt, len(bucket))
        return names

    def write_spec(self, out_dir):
        spec = os.path.join(out_dir, "spec")
        os.makedirs(spec, exist_ok=True)
        cols = ["type_code", "type_name", "version", "effective_from", "effective_to", "holder_kind",
                "number_prefix", "number_length", "valid_months", "grace_days", "reminder_days", "holder_id_rule"]
        with open(os.path.join(spec, "license_types.csv"), "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(cols)
            for t in self.types:
                w.writerow([t[c] for c in cols])
        with open(os.path.join(spec, "masking_rules.json"), "w", encoding="utf-8") as fh:
            fh.write(json.dumps(self.cfg["masking"], ensure_ascii=False, indent=2) + "\n")
        with open(os.path.join(spec, "reference_date.txt"), "w", encoding="utf-8") as fh:
            fh.write(self.cfg["reference_date"] + "\n")

    def write_snapshot(self, out_dir):
        rng = self.rng
        types = reference.Types(os.path.join(out_dir, "spec", "license_types.csv"))
        entries, _ = reference.ingest(out_dir)
        recs, _, _, _, _ = reference.replay(types, entries, self.snap_iso)
        rows = []
        for lic in sorted(recs):
            r = recs[lic]
            st = reference.final_status(r, self.snap_date)
            rows.append(["", lic, r["type_code"], r["holder_id"], r["holder_name"], r["contact_phone"],
                         st, r["issue_date"], date.fromordinal(r["valid_until"]).isoformat(), str(r["version"])])
        # inject diffs
        keep = []
        for row in rows:
            x = rng.random()
            if x < 0.004:
                continue  # drop -> event_missing_snapshot
            y = rng.random()
            if y < 0.008:
                f = rng.randrange(3)
                if f == 0:
                    row[4] = "旧名%05d" % rng.randrange(100000)
                elif f == 1:
                    row[5] = "139%08d" % rng.randrange(100000000)
                else:
                    vu = date(int(row[8][:4]), int(row[8][5:7]), int(row[8][8:10]))
                    row[8] = (vu + timedelta(days=rng.choice([-30, 30, 365]))).isoformat()
            elif y < 0.016:
                others = [s for s in reference.SNAP_STATUSES if s != row[6]]
                row[6] = others[rng.randrange(len(others))]
            keep.append(row)
        rows = keep
        # orphan rows (snapshot only, valid)
        n_orphan = max(5, self.n_lic // 100)
        for _ in range(n_orphan):
            ver = self.pick_version()
            no = self.new_license_no(ver)
            d = self.issue_date_window(ver)
            vu = add_months(d, ver["valid_months"]) - timedelta(days=1)
            hid = self.holder_for(ver)
            if vu < self.snap_date:
                st = "expired"
            elif (vu - self.snap_date).days <= ver["reminder_days"]:
                st = "expiring_soon"
            else:
                st = "active"
            rows.append(["", no, ver["type_code"], hid, self.holder_name(ver["holder_kind"]), self.phone(),
                         st, d.isoformat(), vu.isoformat(), str(ver["version"])])
        # invalid rows
        bad_kinds = ["bad_holder", "unknown_type", "missing_field", "invalid_status", "invalid_date",
                     "invalid_version", "not_applicable_version"]
        n_bad = max(8, self.n_lic // 200)
        for k in range(n_bad):
            kind = bad_kinds[k % len(bad_kinds)]
            ver = self.pick_version()
            no = self.new_license_no(ver)
            d = self.issue_date_window(ver)
            vu = add_months(d, ver["valid_months"]) - timedelta(days=1)
            hid = self.holder_for(ver)
            row = ["", no, ver["type_code"], hid, self.holder_name(ver["holder_kind"]), self.phone(),
                   "active", d.isoformat(), vu.isoformat(), str(ver["version"])]
            if kind == "bad_holder":
                row[3] = "12345"
            elif kind == "unknown_type":
                row[2] = "ZZ"
            elif kind == "missing_field":
                row[5] = ""
            elif kind == "invalid_status":
                row[6] = "unknown_state"
            elif kind == "invalid_date":
                row[8] = "2021-02-30"
            elif kind == "invalid_version":
                row[9] = "v1"
            elif kind == "not_applicable_version":
                row[7] = "2010-01-01"
                row[8] = "2010-12-31"
            rows.append(row)
        # duplicate row (copy of a valid row)
        for _ in range(max(2, n_bad // 4)):
            if rows:
                dup = list(rows[rng.randrange(len(rows))])
                rows.append(dup)
        rng.shuffle(rows)
        out = []
        for i, row in enumerate(rows):
            row[0] = str(i + 1)
            out.append(row)
        snapdir = os.path.join(out_dir, "snapshot")
        os.makedirs(snapdir, exist_ok=True)
        with open(os.path.join(snapdir, "baseline_snapshot.csv"), "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(reference.SNAP_COLS)
            for row in out:
                w.writerow(row[1:])
        return len(out)


def generate(preset, out_dir, n_lic=None, seed=None, min_events=None):
    cfg = PRESETS[preset]
    n_lic = n_lic or cfg["licenses"]
    seed = cfg["seed"] if seed is None else seed
    min_events = min_events or cfg["min_events"]
    g = Gen(preset, n_lic, seed)
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir)
    g.write_spec(out_dir)
    # initial licenses
    for _ in range(n_lic):
        ver = g.pick_version()
        g.make_license(ver=ver)
    # stories: iterate over a snapshot of issued list (new licenses may be appended)
    idx = 0
    while idx < len(g.issued):
        g.gen_license_story(g.issued[idx])
        idx += 1
    g.add_noise(max(30, n_lic // 100))
    g.extra_changes(min_events)
    files = g.write_events(out_dir)
    snap_rows = g.write_snapshot(out_dir)
    summary = reference.compute_summary(out_dir)
    expdir = os.path.join(out_dir, "expected")
    os.makedirs(expdir, exist_ok=True)
    with open(os.path.join(expdir, "summary.json"), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(summary, ensure_ascii=False))
        fh.write("\n")
    meta = {
        "preset": preset, "seed": seed, "licenses_requested": n_lic,
        "license_rows": len(summary["licenses"]), "rejects": len(summary["rejects"]),
        "ledger": summary["ledger"], "counts": summary["counts"],
        "reason_counts": summary["reason_counts"], "status_counts": summary["status_counts"],
        "snapshot_rows": snap_rows, "files": files,
    }
    with open(os.path.join(expdir, "meta.json"), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    return meta


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--preset", default="hidden", choices=sorted(PRESETS))
    ap.add_argument("--licenses", type=int, default=None)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--min-events", type=int, default=None)
    a = ap.parse_args()
    meta = generate(a.preset, os.path.abspath(a.out), a.licenses, a.seed, a.min_events)
    print(json.dumps(meta, ensure_ascii=False, indent=2))
