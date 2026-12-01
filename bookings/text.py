"""Tidy the notes clients paste (flight details often come one word per line)."""
import re

LABEL = re.compile(r"^[^\W\d][\w ./()-]{0,30}:$", re.UNICODE)  # "Data:", "Origem:", "Passageiros:"


def _is_label(line):
    return bool(LABEL.match(line))


def tidy_notes(text):
    """'Data:\\n03/12/2026\\nVoo:\\nOrigem:\\nAEP' → 'Data: 03/12/2026\\nVoo: Origem AEP'.

    Each label is joined with the lines under it (several values separated by commas); a label with
    no value of its own ("Voo:") gathers the short label/value pairs that follow on one line.
    """
    lines = [line.strip() for line in (text or "").replace("\r\n", "\n").split("\n")]
    pairs = []  # (label or None, value)
    i = 0
    while i < len(lines):
        line = lines[i]
        if _is_label(line):
            values = []
            j = i + 1
            while j < len(lines) and lines[j] and not _is_label(lines[j]):
                values.append(lines[j])
                j += 1
            pairs.append((line[:-1], ", ".join(values)))
            i = j
        else:
            pairs.append((None, line))
            i += 1
    out = []
    k = 0
    while k < len(pairs):
        label, value = pairs[k]
        if label is not None and not value:
            group = []
            n = k + 1
            while n < len(pairs) and pairs[n][0] is not None and pairs[n][1] and len(pairs[n][1]) <= 25:
                group.append(f"{pairs[n][0]} {pairs[n][1]}")
                n += 1
            if group:
                out.append(f"{label}: " + " · ".join(group))
                k = n
                continue
            out.append(f"{label}:")
        elif label is not None:
            out.append(f"{label}: {value}")
        else:
            out.append(value)
        k += 1
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
