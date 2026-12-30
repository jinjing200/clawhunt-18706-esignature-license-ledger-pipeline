"""PII masking driven by spec/masking_rules.json."""


def mask_value(rules, field, value):
    rule = rules["rules"][field]
    m = rules.get("mask_char", "*")
    if value is None or value == "":
        return ""
    op = rule["op"]
    if op == "keep_first":
        keep = int(rule["keep"])
        tail = int(rule["tail"])
        return value[:keep] + m * tail
    if op == "keep_edges":
        p = int(rule["prefix"])
        s = int(rule["suffix"])
        n = len(value)
        if n > p + s:
            head = value[:p]
            mid = m * (n - p - s)
            tail = value[n - s:] if s else ""
            return head + mid + tail
        return m * n
    if op == "email_local":
        k = int(rule["keep_local_first"])
        n = int(rule["local_mask_len"])
        if "@" in value:
            local, domain = value.split("@", 1)
            return local[:k] + m * n + "@" + domain
        return value[:k] + m * n
    raise ValueError("unknown masking op: %r" % (op,))
