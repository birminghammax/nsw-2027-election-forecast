"""Map party labels (as printed by NSWEC or pollsters) to Party codes.

This is a label lookup only; it carries no vote data. Unknown labels map to
OTH while the original label is always preserved alongside the code.
"""

from __future__ import annotations

import re

from .schemas import Party

# Order matters: more specific patterns first (e.g. "Liberal Democrats" is not LIB).
_CANDIDATE_PATTERNS: list[tuple[re.Pattern[str], Party]] = [
    (re.compile(r"liberal\s+democrat|libertarian", re.I), Party.OTH),
    (re.compile(r"\blabor\b|^alp$|^lab$", re.I), Party.ALP),
    (re.compile(r"\bnationals?\b|^nat$|^npa$", re.I), Party.NAT),
    (re.compile(r"\bliberal\b|^lib$", re.I), Party.LIB),
    (re.compile(r"\bgreens?\b|^grn$", re.I), Party.GRN),
    (re.compile(r"one nation|^onp$|^phon$", re.I), Party.ONP),
    (re.compile(r"shooters|^sff$", re.I), Party.SFF),
    (re.compile(r"^independent$|^ind$", re.I), Party.IND),
]


def candidate_party(label: str) -> Party:
    """Party for a 2023 candidate. A blank party label on an NSW Legislative
    Assembly ballot denotes a non-party (independent) candidate."""
    text = " ".join(label.split())
    if not text:
        return Party.IND
    for pattern, party in _CANDIDATE_PATTERNS:
        if pattern.search(text):
            return party
    return Party.OTH


_POLL_HEADER_PATTERNS: list[tuple[re.Pattern[str], Party]] = [
    (re.compile(r"^(l\s*/\s*np|lnp|coalition|lib\s*/\s*nat|l\+np)$", re.I), Party.COALITION),
    (re.compile(r"^(alp|labor)$", re.I), Party.ALP),
    (re.compile(r"^(lib|liberal)$", re.I), Party.LIB),
    (re.compile(r"^(nat|nationals?)$", re.I), Party.NAT),
    (re.compile(r"^(grn|greens?)$", re.I), Party.GRN),
    (re.compile(r"^(onp|one nation|phon)$", re.I), Party.ONP),
    (re.compile(r"^(sff|shooters.*)$", re.I), Party.SFF),
    (re.compile(r"^(ind|independents?)$", re.I), Party.IND),
    (re.compile(r"^(oth|others?)$", re.I), Party.OTH),
]


def poll_header_party(label: str) -> Party | None:
    text = " ".join(label.replace("\u00a0", " ").split())
    for pattern, party in _POLL_HEADER_PATTERNS:
        if pattern.match(text):
            return party
    return None
