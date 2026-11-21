"""Snap heard tokens to the book (`batkol.edition`, `batkol.index`): on where the chapter's flow says so
(`batkol.sources.flow`: new chapters), or with BATKOL_SNAP=1.

Inside each block where difflib finds the transcript and the book differ (equal stretches of up to JOIN
tokens inside are absorbed), a small DP pairs book and heard tokens 1:1 up to 3:1 or 1:3, so a compound
written split or joined still pairs, and snaps a pair whose spelling or rough phonetic key is close
(fuzz.ratio >= TAU). Given forced-alignment scores of the book tokens, a leftover substitution or omission
whose book word scores >= GATE is a "gate": the book word was spoken and the ASR misheard it.

Labels of the returned items (label, i1, i2, j1, j2), in order over book[i1:i2] and heard[j1:j2]:
eq (identical), snap, gate, sub (another word heard), del (book word not heard), ins (heard, not in the book).
"""
import difflib
import os
import re

from rapidfuzz import fuzz

TAU = 70           # HP2 ch. 5: 60-80 gave the same picture
GATE = 0.5         # the gap pass's threshold for a real word
JOIN = 2           # as batkol.edition.JOIN
MAX_CELLS = 250_000
MOVES = ((1, 1), (1, 2), (2, 1), (1, 3), (3, 1))
OK = ("eq", "snap", "gate")
KIND = dict(sub="replace", ins="insert", **{"del": "delete"})  # difflib's names, as in edition runs
ON = os.environ.get("BATKOL_SNAP", "") not in ("", "0")  # set per chapter from batkol.sources.flow


def enabled():
    return ON


def key(w, lang):
    """A rough phonetic key: only for similarity, never shown."""
    if lang == "nl":
        for a, b in (("sch", "s"), ("ch", "g"), ("ij", "ei"), ("y", "ei"), ("au", "ou"), ("ph", "f"), ("th", "t"),
                     ("c", "k"), ("q", "k"), ("x", "ks"), ("z", "s"), ("v", "f"), ("w", "v"), ("dt", "t")):
            w = w.replace(a, b)
        w = re.sub(r"d$", "t", w)
    else:
        for a, b in (("ph", "f"), ("ck", "k"), ("c", "k"), ("q", "k"), ("x", "ks"), ("z", "s"), ("wh", "w"),
                     ("kn", "n"), ("wr", "r"), ("gh", ""), ("th", "t")):
            w = w.replace(a, b)
        w = w[:1] + re.sub(r"[aeiouy]+", "a", w[1:])
    return re.sub(r"(.)\1+", r"\1", w)


def sim(a, b, lang):
    return max(fuzz.ratio(a, b), fuzz.ratio(key(a, lang), key(b, lang)))


def _dp(B, H, lang):
    n, m = len(B), len(H)
    inf = float("inf")
    D = [[inf] * (m + 1) for _ in range(n + 1)]
    P = {}
    D[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            d = D[i][j]
            if d == inf:
                continue
            if i < n and d + 1 < D[i + 1][j]:
                D[i + 1][j], P[i + 1, j] = d + 1, (i, j, "del")
            if j < m and d + 1 < D[i][j + 1]:
                D[i][j + 1], P[i, j + 1] = d + 1, (i, j, "ins")
            for bi, hj in MOVES:
                if i + bi > n or j + hj > m:
                    continue
                s = sim("".join(B[i:i + bi]), "".join(H[j:j + hj]), lang)
                if s >= TAU:
                    c, lab = 0.3 * (1 - s / 100) + 0.01 * (bi + hj - 2), "eq" if s == 100 and bi == hj == 1 else "snap"
                elif bi == hj == 1:
                    c, lab = 1.0, "sub"
                else:
                    continue
                if d + c < D[i + bi][j + hj]:
                    D[i + bi][j + hj], P[i + bi, j + hj] = d + c, (i, j, lab)
    out, i, j = [], n, m
    while i or j:
        pi, pj, lab = P[i, j]
        out.append((lab, pi, i, pj, j))
        i, j = pi, pj
    return out[::-1]


def align(book, heard, lang, scores=None):
    """Items covering book and heard in order (see the module docstring)."""
    ops = difflib.SequenceMatcher(None, book, heard, autojunk=False).get_opcodes()
    items, reg = [], None

    def flush():
        i1, i2, j1, j2 = reg
        if (i2 - i1) * (j2 - j1) <= MAX_CELLS:
            sub = _dp(book[i1:i2], heard[j1:j2], lang)
        else:
            sub = [("del", 0, i2 - i1, 0, 0), ("ins", i2 - i1, i2 - i1, 0, j2 - j1)]
        items.extend((lab, i1 + a, i1 + b, j1 + c, j1 + d) for lab, a, b, c, d in sub)

    for k, (op, i1, i2, j1, j2) in enumerate(ops):
        if op == "equal" and not (reg and 0 < k < len(ops) - 1 and i2 - i1 <= JOIN):
            if reg:
                flush()
                reg = None
            items.append(("eq", i1, i2, j1, j2))
        else:
            reg = [i1, i2, j1, j2] if reg is None else [reg[0], i2, reg[2], j2]
    if reg:
        flush()
    if scores is not None and len(scores) == len(book):
        items = [("gate",) + it[1:] if it[0] in ("sub", "del") and min(scores[it[1]:it[2]]) >= GATE else it
                 for it in items]
    return items


def runs(items, run, join=JOIN):
    """Stretches of sub/del/ins between the first and last match, joined over at most `join` matched book
    tokens; kept when max(book, heard) tokens in them >= run. Same rule as batkol.edition.compare."""
    m = [k for k, it in enumerate(items) if it[0] in OK]
    out, cur, okn = [], None, 0
    for lab, i1, i2, j1, j2 in (items[m[0] + 1:m[-1]] if m else []):
        if lab in OK:
            okn += i2 - i1
            if cur and okn > join:
                out.append(cur)
                cur = None
            continue
        okn = 0
        cur = cur or dict(i1=i1, j1=j1, nb=0, ns=0, kinds=set())
        cur.update(i2=i2, j2=j2, nb=cur["nb"] + i2 - i1, ns=cur["ns"] + j2 - j1, kinds=cur["kinds"] | {KIND[lab]})
    if cur:
        out.append(cur)
    return [r for r in out if max(r["nb"], r["ns"]) >= run]
