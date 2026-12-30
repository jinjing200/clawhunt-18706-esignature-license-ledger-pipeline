"""Stage B: event replay state machine over normalized events."""
from datetime import date, timedelta

from .spec import (add_months_minus_one_day, parse_date, validate_holder_id,
                   validate_license_no)


class Replayer(object):
    def __init__(self, types):
        self.types = types
        self.records = {}

    def _new_record(self, ev, ver, type_code, license_no, holder_id, holder_name,
                    contact_phone, contact_email, replaces):
        issue_date = ev["issue_date"]
        d = parse_date(issue_date)
        valid_until = add_months_minus_one_day(d, ver["valid_months"]).isoformat()
        return {
            "license_no": license_no,
            "type_code": type_code,
            "type_name": ver["type_name"],
            "version": ver["version"],
            "holder_kind": ver["holder_kind"],
            "holder_id": holder_id,
            "holder_name": holder_name,
            "contact_phone": contact_phone,
            "contact_email": contact_email,
            "status": "active",
            "issue_date": issue_date,
            "valid_from": issue_date,
            "valid_until": valid_until,
            "replaces": replaces,
            "replaced_by": "",
            "last_event_id": ev["event_id"],
            "last_event_time": ev["event_time"],
            "grace_days": ver["grace_days"],
            "reminder_days": ver["reminder_days"],
        }

    def _touch(self, rec, ev):
        rec["last_event_id"] = ev["event_id"]
        rec["last_event_time"] = ev["event_time"]

    def apply(self, ev):
        """Apply one normalized event. Returns (True, None) or (False, reason)."""
        et = ev["event_type"]
        lic = ev["license_no"]
        if et == "issue":
            return self._apply_issue(ev, lic)
        if et == "change":
            return self._apply_change(ev, lic)
        if et == "suspend":
            rec = self.records.get(lic)
            if rec is None:
                return False, "license_not_found"
            if rec["status"] != "active":
                return False, "illegal_transition"
            rec["status"] = "suspended"
            self._touch(rec, ev)
            return True, None
        if et == "reinstate":
            rec = self.records.get(lic)
            if rec is None:
                return False, "license_not_found"
            if rec["status"] != "suspended":
                return False, "illegal_transition"
            rec["status"] = "active"
            self._touch(rec, ev)
            return True, None
        if et == "cancel":
            rec = self.records.get(lic)
            if rec is None:
                return False, "license_not_found"
            if rec["status"] not in ("active", "suspended"):
                return False, "illegal_transition"
            rec["status"] = "cancelled"
            self._touch(rec, ev)
            return True, None
        if et in ("reissue", "renew"):
            return self._apply_replace(ev, et)
        return False, "unknown_event_type"

    def _apply_issue(self, ev, lic):
        d = parse_date(ev["issue_date"])
        ver, reason = self.types.select(ev["type_code"], d)
        if reason:
            return False, reason
        reason = validate_holder_id(ver, ev["holder_id"])
        if reason:
            return False, reason
        reason = validate_license_no(ver, lic)
        if reason:
            return False, reason
        ex = self.records.get(lic)
        if ex is not None:
            if ex["status"] == "cancelled":
                return False, "cancelled_number_reuse"
            return False, "duplicate_license_no"
        rec = self._new_record(ev, ver, ev["type_code"], lic, ev["holder_id"],
                               ev["holder_name"], ev["contact_phone"],
                               ev["contact_email"], ev.get("replaces") or "")
        self.records[lic] = rec
        return True, None

    def _apply_change(self, ev, lic):
        rec = self.records.get(lic)
        if rec is None:
            return False, "license_not_found"
        if rec["status"] != "active":
            return False, "illegal_transition"
        for k, v in ev["changes"].items():
            rec[k] = v
        self._touch(rec, ev)
        return True, None

    def _apply_replace(self, ev, et):
        old_no = ev["replaces"]
        new_no = ev["license_no"]
        old = self.records.get(old_no)
        if old is None:
            return False, "license_not_found"
        if old["status"] != "active":
            return False, "illegal_transition"
        if ev.get("type_code") and ev["type_code"] != old["type_code"]:
            return False, "type_mismatch"
        if et == "renew":
            ev_date = parse_date(ev["event_time"][:10])
            deadline = parse_date(old["valid_until"]) + timedelta(days=old["grace_days"])
            if ev_date > deadline:
                return False, "renew_beyond_grace"
        if new_no == old_no:
            return False, "duplicate_license_no"
        ex = self.records.get(new_no)
        if ex is not None:
            if ex["status"] == "cancelled":
                return False, "cancelled_number_reuse"
            return False, "duplicate_license_no"
        d = parse_date(ev["issue_date"])
        ver, reason = self.types.select(old["type_code"], d)
        if reason:
            return False, reason
        holder_id = ev.get("holder_id") or old["holder_id"]
        reason = validate_holder_id(ver, holder_id)
        if reason:
            return False, reason
        reason = validate_license_no(ver, new_no)
        if reason:
            return False, reason
        holder_name = ev.get("holder_name") or old["holder_name"]
        contact_phone = ev.get("contact_phone") or old["contact_phone"]
        contact_email = ev.get("contact_email") or old["contact_email"]
        rec = self._new_record(ev, ver, old["type_code"], new_no, holder_id,
                               holder_name, contact_phone, contact_email, old_no)
        self.records[new_no] = rec
        old["status"] = "superseded"
        old["replaced_by"] = new_no
        self._touch(old, ev)
        return True, None


def final_status(rec, as_of_date):
    st = rec["status"]
    if st in ("cancelled", "superseded", "suspended"):
        return st
    as_of_iso = as_of_date.isoformat()
    if rec["valid_until"] < as_of_iso:
        return "expired"
    vu = parse_date(rec["valid_until"])
    if (vu - as_of_date).days <= rec["reminder_days"]:
        return "expiring_soon"
    return "active"
