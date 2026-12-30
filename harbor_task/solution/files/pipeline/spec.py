"""Spec loading and primitive validators for the electronic-license pipeline.

Standard library only (python3.9).
"""
import calendar
import csv
import json
import os
import re
from datetime import date, timedelta

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")

USCC_CHARS = "0123456789ABCDEFGHJKLMNPQRTUWXY"
USCC_WEIGHTS = [1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28]
ID_WEIGHTS = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
ID_CHECK = "10X98765432"

EVENT_TYPES = ("issue", "change", "suspend", "reinstate", "cancel", "reissue", "renew")
CHANGE_FIELDS = ("holder_name", "contact_phone", "contact_email")
SNAPSHOT_STATUSES = ("active", "expiring_soon", "expired", "suspended", "cancelled", "superseded")


class SpecError(Exception):
    pass


def parse_date(s):
    """Strict YYYY-MM-DD -> datetime.date or None."""
    if not isinstance(s, str) or not DATE_RE.match(s):
        return None
    try:
        return date(int(s[0:4]), int(s[5:7]), int(s[8:10]))
    except ValueError:
        return None


def valid_datetime(s):
    if not isinstance(s, str) or not DATETIME_RE.match(s):
        return False
    d = parse_date(s[:10])
    if d is None:
        return False
    hh, mm, ss = int(s[11:13]), int(s[14:16]), int(s[17:19])
    return 0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59


def add_months(d, months):
    m0 = d.month - 1 + int(months)
    y = d.year + m0 // 12
    m = m0 % 12 + 1
    day = min(d.day, calendar.monthrange(y, m)[1])
    return date(y, m, day)


def add_months_minus_one_day(d, months):
    return add_months(d, months) - timedelta(days=1)


def valid_uscc(s):
    """GB 32100-2015 unified social credit code: 18 chars with mod-31 check."""
    if not isinstance(s, str) or len(s) != 18:
        return False
    for c in s:
        if c not in USCC_CHARS:
            return False
    total = 0
    for i in range(17):
        total += USCC_CHARS.index(s[i]) * USCC_WEIGHTS[i]
    return USCC_CHARS[(31 - total % 31) % 31] == s[17]


def uscc_check_char(body17):
    total = 0
    for i in range(17):
        total += USCC_CHARS.index(body17[i]) * USCC_WEIGHTS[i]
    return USCC_CHARS[(31 - total % 31) % 31]


def valid_idcard(s):
    """GB 11643-1999 resident identity card: 18 chars, last may be X."""
    if not isinstance(s, str) or len(s) != 18:
        return False
    if not s[:17].isdigit():
        return False
    c = s[17].upper()
    if c not in "0123456789X":
        return False
    total = 0
    for i in range(17):
        total += int(s[i]) * ID_WEIGHTS[i]
    return ID_CHECK[total % 11] == c


def idcard_check_char(body17):
    total = 0
    for i in range(17):
        total += int(body17[i]) * ID_WEIGHTS[i]
    return ID_CHECK[total % 11]


class LicenseTypes(object):
    """license_types.csv with effective-dated versions."""

    def __init__(self, rows):
        self.rows = rows
        self.by_code = {}
        for r in rows:
            self.by_code.setdefault(r["type_code"], []).append(r)

    @classmethod
    def load(cls, path):
        rows = []
        with open(path, "r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            need = ["type_code", "type_name", "version", "effective_from", "effective_to",
                    "holder_kind", "number_prefix", "number_length", "valid_months",
                    "grace_days", "reminder_days", "holder_id_rule"]
            if reader.fieldnames is None or any(c not in reader.fieldnames for c in need):
                raise SpecError("license_types.csv missing required columns")
            for row in reader:
                r = {}
                r["type_code"] = row["type_code"].strip()
                r["type_name"] = row["type_name"].strip()
                r["version"] = int(row["version"])
                r["effective_from"] = row["effective_from"].strip()
                r["effective_to"] = (row.get("effective_to") or "").strip()
                r["holder_kind"] = row["holder_kind"].strip()
                r["number_prefix"] = row["number_prefix"].strip()
                r["number_length"] = int(row["number_length"])
                r["valid_months"] = int(row["valid_months"])
                r["grace_days"] = int(row["grace_days"])
                r["reminder_days"] = int(row["reminder_days"])
                r["holder_id_rule"] = row["holder_id_rule"].strip()
                rows.append(r)
        return cls(rows)

    def select(self, type_code, issue_date):
        """Return (row, reason). reason is None on success."""
        cands = self.by_code.get(type_code)
        if not cands:
            return None, "unknown_license_type"
        iso = issue_date.isoformat() if hasattr(issue_date, "isoformat") else str(issue_date)
        ok = [r for r in cands
              if r["effective_from"] <= iso and (not r["effective_to"] or iso <= r["effective_to"])]
        if not ok:
            return None, "no_applicable_type_version"
        ok.sort(key=lambda r: (r["effective_from"], r["version"]))
        return ok[-1], None

    def kinds_for_type(self, type_code):
        return [r["holder_kind"] for r in self.by_code.get(type_code, [])]


def validate_license_no(ver, license_no):
    """Validate license_no against a selected type-version row. Return reason or None."""
    if not isinstance(license_no, str) or not license_no:
        return "missing_field"
    kind = ver["holder_kind"]
    prefixes = [p for p in ver["number_prefix"].split("|") if p]
    if kind == "org":
        if not valid_uscc(license_no):
            return "invalid_license_no"
        if prefixes and not any(license_no.startswith(p) for p in prefixes):
            return "license_no_prefix_mismatch"
        return None
    # person
    if not prefixes:
        return "invalid_license_no"
    pref = prefixes[0]
    rest = license_no[len(pref):] if license_no.startswith(pref) else None
    if rest is None or not rest.isdigit() or len(license_no) != ver["number_length"]:
        return "invalid_license_no"
    return None


def validate_holder_id(ver, holder_id):
    rule = ver["holder_id_rule"]
    if rule == "uscc":
        return None if valid_uscc(holder_id) else "invalid_holder_id"
    if rule == "idcard":
        return None if valid_idcard(holder_id) else "invalid_holder_id"
    return "invalid_holder_id"


def load_masking(path):
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return data


def load_reference_date(path):
    with open(path, "r", encoding="utf-8") as fh:
        txt = fh.read().strip()
    d = parse_date(txt)
    if d is None:
        raise SpecError("bad reference_date.txt")
    return d
