#!/usr/bin/env python3
"""Build the hand-crafted edge-case fixture for problem 18706 (deterministic, stdlib only)."""
import csv
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "harbor_task", "tests", "fixtures", "edge_case")

USCC_CHARS = "0123456789ABCDEFGHJKLMNPQRTUWXY"
USCC_W = [1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28]
ID_W = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
ID_C = "10X98765432"


def uscc(body17):
    assert len(body17) == 17
    t = sum(USCC_CHARS.index(body17[i]) * USCC_W[i] for i in range(17))
    return body17 + USCC_CHARS[(31 - t % 31) % 31]


def idc(body17):
    assert len(body17) == 17 and body17.isdigit()
    t = sum(int(body17[i]) * ID_W[i] for i in range(17))
    return body17 + ID_C[t % 11]


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def wcsv(path, header, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        for r in rows:
            w.writerow(r)


# --- identifiers -----------------------------------------------------------
U1 = uscc("91" + "000000000000101")
U2 = uscc("91" + "000000000000102")
U3 = uscc("91" + "000000000000103")
U4 = uscc("91" + "000000000000104")
U5 = uscc("91" + "000000000000105")
U6 = uscc("91" + "000000000000106")
U_BAD = U1[:-1] + ("0" if U1[-1] != "0" else "1")

L1 = uscc("91" + "000000000000201")
L2 = uscc("92" + "000000000000202")
L2V1BAD = uscc("92" + "000000000000203")
L3 = uscc("91" + "000000000000204")
L4 = uscc("91" + "000000000000205")
L5 = uscc("91" + "000000000000206")
L6 = uscc("91" + "000000000000207")
L7 = uscc("91" + "000000000000208")
L8 = uscc("91" + "000000000000209")
L9 = uscc("91" + "000000000000210")
L10 = uscc("91" + "000000000000211")
L11 = uscc("91" + "000000000000212")
L12 = uscc("92" + "000000000000213")
L13 = uscc("92" + "000000000000214")
L14 = uscc("91" + "000000000000215")
LBADLIC = "91" + "000000000000216" + "0"   # intentionally bad check char
L_ISSUE_U_BAD = uscc("91" + "000000000000217")
L_INDICATOR = uscc("91" + "000000000000218")
L_INDICATOR_BAD = "91" + "000000000000219" + "0"
L_DUP = L2
L_NOPE = uscc("91" + "000000000000299")
L_FUTURE = uscc("91" + "000000000000300")
S1 = uscc("91" + "000000000000401")
S2 = uscc("91" + "000000000000402")
S3 = uscc("91" + "000000000000403")
S4 = uscc("91" + "000000000000404")
S5 = uscc("91" + "000000000000405")
S_ORPHAN = uscc("91" + "000000000000406")

ID1 = idc("110101" + "19900101" + "011")
ID2 = idc("110101" + "19910202" + "022")
ID3 = idc("110101" + "19920303" + "033")
ID4 = idc("110101" + "19930404" + "044")
ID5 = idc("110101" + "19940505" + "055")
ID_BAD = ID1[:-1] + ("0" if ID1[-1] != "0" else "1")

P1 = "ZY" + "1000000301"
P2 = "ZY" + "1000000000302"
P3 = "ZY" + "1000000303"
P4 = "ZY" + "1000000304"
P5 = "ZY" + "1000000305"
P6 = "ZY" + "1000000306"
P_WRONG = "ZY" + "12345"

TYPES = [
    ["T1", "营业执照", "1", "2015-01-01", "2021-12-31", "org", "91", "18", "48", "30", "60", "uscc"],
    ["T1", "营业执照", "2", "2022-01-01", "", "org", "91|92", "18", "60", "90", "60", "uscc"],
    ["T2", "执业证书", "1", "2016-01-01", "2021-12-31", "person", "ZY", "12", "36", "30", "90", "idcard"],
    ["T2", "执业证书", "2", "2022-01-01", "", "person", "ZY", "15", "48", "60", "90", "idcard"],
]

MASKING = {
    "schema": "ecl-masking/v1",
    "mask_char": "*",
    "rules": {
        "holder_name": {"op": "keep_first", "keep": 1, "tail": 2},
        "holder_id": {"op": "keep_edges", "prefix": 4, "suffix": 2},
        "contact_phone": {"op": "keep_edges", "prefix": 3, "suffix": 2},
        "contact_email": {"op": "email_local", "keep_local_first": 1, "local_mask_len": 3},
    },
}

DATE_PHONE = "13800000001"


def ev(eid, ts, etype, lic, tcode="", holder="", name="", phone="", email="",
       issue="", replaces="", changes=None):
    d = {"event_id": eid, "event_time": ts, "event_type": etype, "type_code": tcode,
         "license_no": lic, "holder_id": holder, "holder_name": name,
         "contact_phone": phone, "contact_email": email, "issue_date": issue,
         "replaces": replaces}
    if changes is not None:
        d["changes"] = changes
    return d


def issue(eid, ts, lic, tcode, holder, name, phone, email, issue_date):
    return ev(eid, ts, "issue", lic, tcode, holder, name, phone, email, issue_date)


def chg(eid, ts, lic, changes):
    return ev(eid, ts, "change", lic, changes=changes)


# --- e1: jsonl (issues + invalid cases + one tie event + later-time change) --
e1 = [
    issue("E-L1-ISSUE", "2021-06-01T09:00:00", L1, "T1", U1, "甲公司", DATE_PHONE, "jia@example.gov.cn", "2021-06-01"),
    chg("E-L1-CHG1", "2021-07-01T09:00:00", L1, {"holder_name": "甲乙公司"}),
    chg("E-L1-EMPTYCH", "2021-07-02T09:00:00", L1, {}),
    ev("E-BAD-ETYPE", "2021-07-03T09:00:00", "archive", L1),
    ev("E-BAD-TIME", "2021-07-03 10:00:00", "change", L1, changes={"holder_name": "x"}),
    ev("E-BAD-CHGKEY", "2021-07-03T10:00:00", "change", L1, changes={"status": "cancelled"}),
    ev("E-NO-TYPE", "2021-07-04T09:00:00", "issue", L_INDICATOR, "T9", U6, "丙公司", DATE_PHONE, "bing@example.gov.cn", "2021-07-04"),
    ev("E-NO-VER", "2014-01-01T09:00:00", "issue", L_INDICATOR, "T1", U6, "丙公司", DATE_PHONE, "bing@example.gov.cn", "2014-01-01"),
    ev("E-BAD-DATE", "2021-07-05T09:00:00", "issue", L_INDICATOR, "T1", U6, "丙公司", DATE_PHONE, "bing@example.gov.cn", "2021-13-45"),
    ev("E-MISS-NAME", "2021-07-06T09:00:00", "issue", L_INDICATOR, "T1", U6, "", DATE_PHONE, "bing@example.gov.cn", "2021-07-06"),
    ev("E-BAD-HOLDER", "2021-07-07T09:00:00", "issue", L_ISSUE_U_BAD, "T1", U_BAD, "丁公司", DATE_PHONE, "ding@example.gov.cn", "2021-07-07"),
    ev("E-BAD-LIC", "2021-07-08T09:00:00", "issue", LBADLIC, "T1", U6, "戊公司", DATE_PHONE, "wu@example.gov.cn", "2021-07-08"),
    ev("E-T1-PREFIX", "2021-03-01T09:00:00", "issue", L2V1BAD, "T1", U2, "乙公司", DATE_PHONE, "yi@example.gov.cn", "2021-03-01"),
    issue("E-L2-ISSUE", "2022-05-01T09:00:00", L2, "T1", U2, "乙公司", DATE_PHONE, "yi@example.gov.cn", "2022-05-01"),
    issue("E-L2V1BAD-V2", "2022-03-01T09:00:00", L2V1BAD, "T1", U2, "乙公司", DATE_PHONE, "yi@example.gov.cn", "2022-03-01"),
    issue("E-L3-ISSUE", "2022-03-01T10:00:00", L3, "T1", U3, "丙公司", DATE_PHONE, "bing@example.gov.cn", "2022-03-01"),
    issue("E-L4-ISSUE", "2021-06-15T09:00:00", L4, "T1", U3, "丁公司", DATE_PHONE, "ding@example.gov.cn", "2021-06-15"),
    issue("E-P1-ISSUE", "2021-05-01T09:00:00", P1, "T2", ID1, "张三", "13800000011", "zhang.san@example.gov.cn", "2021-05-01"),
    issue("E-P3-ISSUE", "2019-01-01T09:00:00", P3, "T2", ID3, "李四", "13800000013", "li.si@example.gov.cn", "2019-01-01"),
    issue("E-P4-ISSUE", "2019-02-01T09:00:00", P4, "T2", ID4, "王五", "13800000014", "wang.wu@example.gov.cn", "2019-02-01"),
    issue("E-P5-ISSUE", "2021-06-01T10:00:00", P5, "T2", ID2, "赵六", "13800000015", "zhao.liu@example.gov.cn", "2021-06-01"),
    chg("E-P5-CHG", "2023-01-01T09:00:00", P5, {"contact_phone": "13900000015"}),
    issue("E-PBADID", "2021-06-02T09:00:00", P6, "T2", ID_BAD, "钱七", "13800000016", "qian.qi@example.gov.cn", "2021-06-02"),
    issue("E-PBADLIC", "2021-06-02T10:00:00", P_WRONG, "T2", ID5, "孙八", "13800000017", "sun.ba@example.gov.cn", "2021-06-02"),
    issue("E-L7-ISSUE", "2023-02-01T09:00:00", L7, "T1", U5, "庚公司0", DATE_PHONE, "geng@example.gov.cn", "2023-02-01"),
    chg("E-L7-TIE-B", "2023-06-01T10:00:00", L7, {"contact_phone": "13800000022"}),
    chg("E-L7-LATE", "2024-08-01T09:00:00", L7, {"holder_name": "庚公司Z"}),
]
e1_lines = []
for i, o in enumerate(e1):
    if i == 5:
        e1_lines.append("{this is not json")
    e1_lines.append(json.dumps(o, ensure_ascii=False))
write(os.path.join(OUT, "events", "e1_events.jsonl"), "\n".join(e1_lines) + "\n")

# --- e2: csv (lifecycle) ----------------------------------------------------
E2_COLS = ["event_id", "event_time", "event_type", "type_code", "license_no", "holder_id",
           "holder_name", "contact_phone", "contact_email", "issue_date", "replaces", "changes"]
e2 = [
    ev("E-L1-SUSP", "2021-08-01T09:00:00", "suspend", L1),
    chg("E-L1-CHG-SUSP", "2021-08-15T09:00:00", L1, {"holder_name": "不应生效"}),
    ev("E-L1-REIN", "2021-09-01T09:00:00", "reinstate", L1),
    ev("E-L1-CANCEL", "2021-10-01T09:00:00", "cancel", L1),
    chg("E-L1-CHG-CANCEL", "2021-10-05T09:00:00", L1, {"holder_name": "不应生效2"}),
    issue("E-L1-REUSE", "2021-11-01T09:00:00", L1, "T1", U1, "甲公司", DATE_PHONE, "jia@example.gov.cn", "2021-11-01"),
    ev("E-L4-REIN-ACTIVE", "2023-01-01T09:00:00", "reinstate", L4),
    ev("E-L2-SUSP", "2023-05-01T09:00:00", "suspend", L2),
    ev("E-L2-REIN", "2023-06-01T09:00:00", "reinstate", L2),
    issue("E-L11-ISSUE", "2022-10-01T09:00:00", L11, "T1", U6, "辛公司", DATE_PHONE, "xin@example.gov.cn", "2022-10-01"),
    ev("E-L11-CANCEL", "2026-03-01T09:00:00", "cancel", L11),
    ev("E-L11-CANCEL2", "2026-09-01T09:00:00", "cancel", L11),
    issue("E-L12-ISSUE", "2022-06-01T09:00:00", L12, "T1", U4, "壬公司", DATE_PHONE, "ren@example.gov.cn", "2022-06-01"),
    ev("E-L12-CANCEL", "2026-02-10T09:00:00", "cancel", L12),
    ev("E-P4-CANCEL", "2020-01-01T09:00:00", "cancel", P4),
    chg("E-NOPE-CHG", "2022-01-01T09:00:00", L_NOPE, {"holder_name": "无此证"}),
    ev("E-NOPE-SUSP", "2022-01-02T09:00:00", "suspend", L_NOPE),
]
e2_rows = []
for o in e2:
    ch = ""
    if "changes" in o and o["changes"]:
        ch = json.dumps(o["changes"], ensure_ascii=False)
    elif "changes" in o:
        ch = "{}"
    e2_rows.append([o["event_id"], o["event_time"], o["event_type"], o["type_code"],
                    o["license_no"], o["holder_id"], o["holder_name"], o["contact_phone"],
                    o["contact_email"], o["issue_date"], o["replaces"], ch])
wcsv(os.path.join(OUT, "events", "e2_lifecycle.csv"), E2_COLS, e2_rows)

# --- e3: psv (reissue / renew / cancelled-number) ---------------------------
e3 = [
    issue("E-L5-ISSUE", "2021-05-10T09:00:00", L5, "T1", U4, "癸公司", DATE_PHONE, "gui@example.gov.cn", "2021-05-10"),
    ev("E-L5-REISSUE", "2024-01-10T09:00:00", "reissue", L6, "T1", "", "癸公司", "", "", "2024-01-10", replaces=L5),
    chg("E-L5-CHG-SUPERSEDED", "2024-02-01T09:00:00", L5, {"holder_name": "不应生效3"}),
    ev("E-L12-REISSUE-CANCELLED", "2026-02-15T09:00:00", "reissue", L13, "T1", "", "壬公司", "", "", "2026-02-15", replaces=L12),
    issue("E-L13-ISSUE", "2026-04-01T09:00:00", L13, "T1", U4, "壬公司新", DATE_PHONE, "ren2@example.gov.cn", "2026-04-01"),
    issue("E-L14-ISSUE", "2023-05-01T09:00:00", L14, "T1", U5, "子公司", DATE_PHONE, "zi@example.gov.cn", "2023-05-01"),
    ev("E-L14-CANCEL", "2025-01-10T09:00:00", "cancel", L14),
    issue("E-L14-REUSE", "2025-02-01T09:00:00", L14, "T1", U5, "子公司", DATE_PHONE, "zi@example.gov.cn", "2025-02-01"),
    ev("E-P1-RENEW", "2024-05-15T09:00:00", "renew", P2, "T2", "", "", "", "", "2024-05-15", replaces=P1),
    ev("E-P3-RENEW-LATE", "2022-03-15T09:00:00", "renew", "ZY1000000399", "T2", "", "", "", "", "2022-03-15", replaces=P3),
    ev("E-P4-RENEW-CANCEL", "2020-06-01T09:00:00", "renew", "ZY1000000398", "T2", "", "", "", "", "2020-06-01", replaces=P4),
    ev("E-L2-REISSUE-TYPE", "2026-07-10T09:00:00", "reissue", L_INDICATOR, "T2", "", "", "", "", "2026-07-10", replaces=L2),
    issue("E-L2-DUP", "2026-07-15T09:00:00", L2, "T1", U2, "乙公司", DATE_PHONE, "yi@example.gov.cn", "2026-07-15"),
    issue("E-L9-ISSUE", "2026-05-01T09:00:00", L9, "T1", U6, "丑公司", DATE_PHONE, "chou@example.gov.cn", "2026-05-01"),
    issue("E-L10-ISSUE", "2022-09-01T09:00:00", L10, "T1", U1, "辛公司旧名", DATE_PHONE, "xin2@example.gov.cn", "2022-09-01"),
    chg("E-L10-CHG", "2026-06-01T08:00:00", L10, {"holder_name": "辛公司新名"}),
]
e3_lines = []
for o in e3:
    ch = ""
    if "changes" in o and o["changes"]:
        ch = ";".join("%s=%s" % (k, v) for k, v in sorted(o["changes"].items()))
    elif "changes" in o:
        ch = "{EMPTY}"
    e3_lines.append("|".join([o["event_id"], o["event_time"], o["event_type"], o["type_code"],
                              o["license_no"], o["holder_id"], o["holder_name"], o["contact_phone"],
                              o["contact_email"], o["issue_date"], o["replaces"], ch]))
write(os.path.join(OUT, "events", "e3_replace.psv"), "|".join(E2_COLS) + "\n" + "\n".join(e3_lines) + "\n")

# --- e4: xml envelope with JSON text (out-of-order arrivals, tie, future) ---
e4 = [
    issue("E-L8-ISSUE", "2022-02-01T09:00:00", L8, "T1", U6, "寅公司", DATE_PHONE, "yin@example.gov.cn", "2022-02-01"),
    chg("E-L7-TIE-A", "2023-06-01T10:00:00", L7, {"contact_phone": "13800000021"}),
    chg("E-L7-EARLY", "2023-12-01T09:00:00", L7, {"holder_name": "庚公司Y"}),
    ev("E-L2-DUP-EID", "2026-08-01T09:00:00", "cancel", L2),
    issue("E-L2-DUPLICATE", "2026-07-15T09:00:00", L_DUP, "T1", U2, "乙公司", DATE_PHONE, "yi@example.gov.cn", "2026-07-15"),
    issue("E-FUTURE-ISSUE", "2027-06-01T00:00:00", L_FUTURE, "T1", U6, "未来公司", DATE_PHONE, "future@example.gov.cn", "2027-06-01"),
    issue("E-UNKNOWN-TYPE2", "2021-07-04T09:10:00", L_INDICATOR_BAD, "T9", U6, "丙公司", DATE_PHONE, "bing@example.gov.cn", "2021-07-04"),
    issue("E-MISS-PHONE", "2021-07-06T09:10:00", L_INDICATOR_BAD, "T1", U6, "丙公司", "", "bing@example.gov.cn", "2021-07-06"),
    ev("E-BAD-DATE2", "2021-07-05T09:10:00", "issue", L_INDICATOR_BAD, "T1", U6, "丙公司", DATE_PHONE, "bing@example.gov.cn", "2021-02-30"),
    ev("E-CHG-NOPE2", "2022-01-03T09:00:00", "change", L_NOPE, changes={"contact_phone": "13900000000"}),
]
xml_parts = ["<?xml version=\"1.0\" encoding=\"UTF-8\"?>", "<event-batch>"]
for o in e4:
    xml_parts.append("  <event><![CDATA[%s]]></event>" % json.dumps(o, ensure_ascii=False))
xml_parts.append("</event-batch>")
write(os.path.join(OUT, "events", "e4_late.xml"), "\n".join(xml_parts) + "\n")

# --- spec -------------------------------------------------------------------
wcsv(os.path.join(OUT, "spec", "license_types.csv"),
     ["type_code", "type_name", "version", "effective_from", "effective_to", "holder_kind",
      "number_prefix", "number_length", "valid_months", "grace_days", "reminder_days",
      "holder_id_rule"], TYPES)
write(os.path.join(OUT, "spec", "masking_rules.json"),
      json.dumps(MASKING, ensure_ascii=False, indent=2) + "\n")
write(os.path.join(OUT, "spec", "reference_date.txt"), "2026-12-31\n")

# --- snapshot ---------------------------------------------------------------
SNAP_COLS = ["license_no", "type_code", "holder_id", "holder_name", "contact_phone",
             "status", "issue_date", "valid_until", "version"]
snap = [
    [L1, "T1", U1, "甲乙公司", DATE_PHONE, "cancelled", "2021-06-01", "2025-05-31", "1"],
    [L2, "T1", U2, "乙公司", DATE_PHONE, "active", "2022-05-01", "2027-04-30", "2"],
    [L3, "T1", U3, "丙公司", DATE_PHONE, "active", "2022-03-01", "2027-02-28", "2"],
    [L4, "T1", U3, "丁公司", DATE_PHONE, "active", "2021-06-15", "2025-06-14", "1"],
    [L5, "T1", U4, "癸公司", DATE_PHONE, "active", "2021-05-10", "2025-05-09", "1"],
    [L6, "T1", U4, "癸公司", DATE_PHONE, "active", "2024-01-10", "2029-01-09", "2"],
    [L7, "T1", U5, "庚公司Z", "13800000022", "active", "2023-02-01", "2028-01-31", "2"],
    [L8, "T1", U6, "寅公司", DATE_PHONE, "active", "2022-02-01", "2027-01-31", "2"],
    [L10, "T1", U1, "辛公司旧名", DATE_PHONE, "active", "2022-09-01", "2027-08-31", "2"],
    [L11, "T1", U6, "辛公司", DATE_PHONE, "active", "2022-10-01", "2027-09-30", "2"],
    [L12, "T1", U4, "壬公司", DATE_PHONE, "active", "2022-06-01", "2027-05-31", "2"],
    [P1, "T2", ID1, "张三", "13800000011", "active", "2021-05-01", "2024-04-30", "1"],
    [P2, "T2", ID1, "张三", "13800000011", "active", "2024-05-15", "2028-05-14", "2"],
    [P3, "T2", ID3, "李四", "13800000013", "expired", "2019-01-01", "2021-12-31", "1"],
    [P5, "T2", ID2, "赵六", "13900000015", "active", "2021-06-01", "2024-05-31", "1"],
    # invalid snapshot rows
    [S1, "T1", U_BAD, "错码公司", DATE_PHONE, "active", "2022-01-01", "2026-12-31", "2"],
    [S2, "T9", U6, "未知类型", DATE_PHONE, "active", "2022-01-01", "2026-12-31", "1"],
    [S3, "T1", U6, "缺电话", "", "active", "2022-01-01", "2026-12-31", "2"],
    [S4, "T1", U6, "状态非法", DATE_PHONE, "revoked", "2022-01-01", "2026-12-31", "2"],
    [S5, "T1", U6, "版本非法", DATE_PHONE, "active", "2022-01-01", "2026-12-31", "vX"],
    [L2, "T1", U2, "乙公司", DATE_PHONE, "active", "2022-05-01", "2027-04-30", "2"],
    [S_ORPHAN, "T1", U6, "卯公司", DATE_PHONE, "active", "2022-01-01", "2026-12-31", "2"],
]
wcsv(os.path.join(OUT, "snapshot", "baseline_snapshot.csv"), SNAP_COLS, snap)
print("edge fixture written to", OUT)
print("e1", len(e1), "e2", len(e2), "e3", len(e3), "e4", len(e4), "snap", len(snap))
