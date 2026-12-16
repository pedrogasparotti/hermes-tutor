#!/usr/bin/env python3
"""Exact answers from a small table (CSV, TSV, JSON list, JSONL): no reading rows by hand.

usage:
  python3 datatable.py FILE                          summary: columns, min/max, groups, gaps
  python3 datatable.py FILE --where COL=VALUE --sort COL [--desc] [--top N] [--cols A,B]
  python3 datatable.py FILE --count [--where COL=VALUE]
  python3 datatable.py FILE --avg COL [--rows 1-6]   (also --sum, --min, --max)

--where may repeat; VALUE matches exactly, or as a number (16 == 16.0); COL~TEXT means "contains";
COL>N, COL<N, COL>=N, COL<=N, COL!=VALUE compare. --rows counts data rows from 1 (the header is not
a row).

Why: llama3.1:8b read an 11-row file and named the wrong maximum (drill x1, 2026-12-15), and
answered the "best 16GB deal" from history rows instead of the latest prices. Arithmetic and
sorting belong to code; the model picks the question and reports the numbers.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import shlex
import statistics
import sys
import unicodedata
from pathlib import Path

DATA_SUFFIXES = {".csv", ".tsv", ".json", ".jsonl"}
MAX_BYTES = 5_000_000
_LABEL_HINT = re.compile(r"product|produto|name|nome|title|t[ií]tulo|item|descr|m[eê]s|month|date|data|dia|day", re.I)
_URL_HINT = re.compile(r"url|link", re.I)
_VALUE_HINT = re.compile(r"pre[cç]o|price|valor|value|cost|custo|total|amount", re.I)
_KEY_HINT = re.compile(r"^(sku|id|asin|code|c[oó]digo|key)$", re.I)
_SKIP_NUMERIC = re.compile(r"^(rank|index|idx|id|row|observations)$", re.I)
_CHANGE_HINT = re.compile(r"delta|change|varia|pct|percent|queda|alta|diff", re.I)
_PT_NUMBER = re.compile(r"^-?\d{1,3}(\.\d{3})+(,\d+)?$|^-?\d+,\d+$")


def number(value):
    """float for '807.49', '1.717,50', '284,33', 16; None for text and empty cells."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace("R$", "").replace("%", "").strip()
    if not text:
        return None
    if _PT_NUMBER.match(text):
        text = text.replace(".", "").replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def show(value) -> str:
    if isinstance(value, float):
        return f"{value:.2f}".rstrip("0").rstrip(".") if value != int(value) else str(int(value))
    return str(value)


def load(path: Path):
    """(columns, rows): rows are dicts of cell text; columns keep the file's order."""
    if path.stat().st_size > MAX_BYTES:
        raise ValueError(f"{path.name} is larger than {MAX_BYTES // 1_000_000} MB")
    suffix = path.suffix.lower()
    text = path.read_text(encoding="utf-8", errors="replace")
    if suffix in (".csv", ".tsv"):
        dialect = "excel-tab" if suffix == ".tsv" else "excel"
        reader = csv.DictReader(text.splitlines(), dialect=dialect)
        rows = [dict(r) for r in reader]
        return list(reader.fieldnames or []), rows
    if suffix == ".jsonl":
        items = [json.loads(line) for line in text.splitlines() if line.strip()]
    else:
        data = json.loads(text)
        if isinstance(data, dict):
            lists = [v for v in data.values() if isinstance(v, list)]
            data = lists[0] if len(lists) == 1 else [data]
        items = data
    items = [i for i in items if isinstance(i, dict)]
    columns = []
    for item in items:
        for key in item:
            if key not in columns:
                columns.append(key)
    rows = [{c: ("" if item.get(c) is None else
                 json.dumps(item[c], ensure_ascii=False) if isinstance(item.get(c), (dict, list))
                 else item[c]) for c in columns} for item in items]
    return columns, rows


def roles(columns, rows):
    """label column, url column, numeric columns, group columns."""
    filled = {c: [r[c] for r in rows if str(r.get(c, "")).strip() != ""] for c in columns}
    numeric = [c for c in columns if filled[c]
               and sum(number(v) is not None for v in filled[c]) >= 0.8 * len(filled[c])]
    text_cols = [c for c in columns if c not in numeric]
    url = next((c for c in columns if _URL_HINT.search(c)), None)
    distinct = {c: len(set(map(str, filled[c]))) for c in columns}
    label = next((c for c in text_cols if _LABEL_HINT.search(c) and c != url), None)
    # Otherwise the most varied text column: a store name that repeats every week is a group, not a label.
    candidates = [c for c in text_cols if c != url and not _KEY_HINT.match(c)]
    label = label or (max(candidates, key=lambda c: distinct[c]) if candidates else columns[0])
    groups = []
    for c in columns:
        values = {show(number(v)) if c in numeric else str(v) for v in filled[c]}
        if (c != url and 2 <= len(values) <= 8 and len(values) <= len(rows) / 2
                and len(filled[c]) >= len(rows) / 2):
            groups.append(c)
    groups.sort(key=lambda c: (c in numeric, distinct[c]))  # text categories first, fewest values first
    return label, url, numeric, groups


_SECOND_ID: dict = {}


def describe_row(row, label, url, n):
    text = str(row.get(label, ""))[:50]
    extra = _SECOND_ID.get(label)
    if extra and extra != label:
        text += f", {extra} {row.get(extra, '')}"
    link = f" | {row[url]}" if url and row.get(url) else ""
    return f"row {n}: {text}{link}"


def extreme(rows, col, label, url, pick):
    """'807.49 (row 3: ... | url; row 4: ...)': every row that ties for the extreme."""
    vals = [(number(r.get(col)), i, r) for i, r in enumerate(rows, 1) if number(r.get(col)) is not None]
    if not vals:
        return None
    best = pick(v for v, _, _ in vals)
    ties = [(i, r) for v, i, r in vals if v == best]
    shown = "; ".join(describe_row(r, label, url, i) for i, r in ties[:3])
    more = f"; +{len(ties) - 3} more" if len(ties) > 3 else ""
    return f"{show(best)} ({shown}{more})"


def card(path: Path, command: str = "", question: str = "") -> str:
    """Short summary of the whole table, with the exact numbers a question usually needs. With the
    user's *question*, it ends with the exact command(s) that answer it (see suggest)."""
    columns, rows = load(path)
    if not rows:
        return f"[table summary: {path} has no data rows]"
    label, url, numeric, groups = roles(columns, rows)
    labels = [str(r.get(label, "")) for r in rows]
    if len(set(labels)) < len(labels):  # "Centro" alone does not say which week: add the column that does
        others = [c for c in columns if c not in (label, url)]
        _SECOND_ID[label] = next((c for c in others if len({(str(r.get(label)), str(r.get(c))) for r in rows})
                                  == len(rows)), None)
    else:
        _SECOND_ID.pop(label, None)
    out = [f"[table summary, computed by code from all {len(rows)} rows of {path}. Use these exact "
           "numbers; do not pick extremes or count rows by reading them yourself]",
           "columns: " + ", ".join(columns)]
    empty = [f"{c} {n}" for c in columns if (n := sum(str(r.get(c, "")).strip() == "" for r in rows))]
    if empty:
        out.append("empty cells (no value, do not invent one): " + ", ".join(empty))
    key = next((c for c in columns if _KEY_HINT.match(c)), None)
    if key:
        distinct = len({r.get(key) for r in rows})
        if distinct < len(rows):
            out.append(f"note: {key} repeats ({len(rows)} rows, {distinct} distinct): this is a history "
                       f"log; for current values use one row per {key} (the latest).")
    if label not in numeric and len(rows) <= 31 and len(set(labels)) == len(labels):
        out.append(f"{label} values in order: " + ", ".join(str(r.get(label, ""))[:30] for r in rows))
    # Only columns most rows fill, and not the grouping ones (their extremes are just categories).
    value_cols = [c for c in numeric if not _SKIP_NUMERIC.match(c) and c not in groups
                  and sum(number(r.get(c)) is not None for r in rows) >= len(rows) / 2]
    value_cols.sort(key=lambda c: 0 if _VALUE_HINT.search(c) else 1)
    for col in value_cols[:4]:
        nums = [number(r.get(col)) for r in rows if number(r.get(col)) is not None]
        low = extreme(rows, col, label, url, min)
        high = extreme(rows, col, label, url, max)
        # R1 r4: "biggest drop in 24h" was answered with the cheapest product; say it in words.
        lo_word, hi_word = ("biggest drop (most negative)", "biggest rise") if _CHANGE_HINT.search(col) \
            else ("lowest", "highest")
        out.append(f"{col}: {lo_word} {low}; {hi_word} {high}; average of ALL {len(nums)} values "
                   f"{show(round(statistics.mean(nums), 2))}")
    main = next((c for c in value_cols if _VALUE_HINT.search(c)), value_cols[0] if value_cols else None)
    priced = [c for c in value_cols[:4] if _VALUE_HINT.search(c)]
    for col in priced or value_cols[:4]:
        # R1 r5: asked the R$ price of a product that has none, the 8B took another row's price.
        missing = [(i, r) for i, r in enumerate(rows, 1) if number(r.get(col)) is None]
        if 0 < len(missing) <= 8:
            main_for_note = col
            out.append(f"rows with NO {col} (say it is missing; never use another row's value): "
                       + "; ".join(describe_row(r, label, None, i) + "".join(
                           f" ({c} {r[c]})" for c in columns
                           if c != main_for_note and _VALUE_HINT.search(c) and number(r.get(c)) is not None)
                           for i, r in missing))
    for g in groups[:2]:
        if g == main:
            continue
        parts = []
        keyed = {}
        for r in rows:
            raw = r.get(g, "")
            k = show(number(raw)) if g in numeric and number(raw) is not None else str(raw)
            if k.strip():
                keyed.setdefault(k, []).append(r)
        order = sorted(keyed, key=lambda k: (number(k) is None, number(k) or 0, k))
        for k in order:
            members = keyed[k]
            line = f"  {g}={k}: {len(members)} rows"
            if main:
                with_value = [r for r in members if number(r.get(main)) is not None]
                line += f" (of these, {len(with_value)} have a {main} value)"
                if with_value:
                    idx = {id(r): i for i, r in enumerate(rows, 1)}
                    low = min(number(r.get(main)) for r in with_value)
                    ties = [r for r in with_value if number(r.get(main)) == low][:2]
                    line += f". Lowest {main}: {show(low)} (" + "; ".join(
                        describe_row(r, label, url, idx[id(r)]) for r in ties) + ")"
            parts.append(line)
        out.append(f"by {g}:")
        out.extend(parts)
    example_where = f" --where {groups[0]}=VALUE" if groups else ""
    sort_col = main or (numeric[0] if numeric else columns[0])
    tool = command or f"python3 {Path(__file__).resolve()}"
    picks = suggest(columns, rows, question) if question else []
    if picks:
        # 2026-12-15: the 8B never ran datatable.py itself: 0 of 67 runs with the template (R1, R2), and
        # it echoed the exact command as its answer when given it at the end of this summary or in a
        # blocked call (v0.7 smokes). So the query runs here and its output comes first.
        command = f"{tool} {shlex.quote(str(path))} " + " ".join(shlex.quote(a) for a in picks[0])
        out[1:1] = ([f"ANSWER DATA FOR THIS QUESTION (computed by code over every row; command: {command}):"]
                    + ["  " + line for line in run_query(path, picks[0]).splitlines()]
                    + ["Answer the user from the ANSWER DATA above. The rest is the whole table:"])
        out.append(f"Other questions: run {tool} {path} with --where/--sort/--count/--avg (see --help).")
    else:
        out.append(f"Filters, counts and averages over some rows: run {tool} {path}{example_where} "
                   f"--sort {sort_col} --top 3   (also --count, --avg COL, --rows 1-6, --desc, "
                   f"--where COL>N or COL<N)")
    return "\n".join(out)


def run_query(path: Path, args) -> str:
    """Output of `datatable.py path *args`, run in this process."""
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        main([str(path), *args])
    return buf.getvalue().strip()


def command_for(path: Path, question: str, tool: str):
    """The exact datatable.py command that answers *question* on *path*, or None."""
    columns, rows = load(path)
    picks = suggest(columns, rows, question) if question else []
    if not picks:
        return None
    return f"{tool} {shlex.quote(str(path))} " + " ".join(shlex.quote(a) for a in picks[0])


# --- From a plain question to a command ---------------------------------------------------------
_OPS = (("count", r"\bquant[oa]s\b|\bhow many\b|\bn[uú]mero de\b|\bcount\b"),
        ("avg", r"\bm[eé]dia\b|\baverage\b|\bmean\b"),
        ("sum", r"\bsoma\b|\bsomad|\bsum\b|\bno total\b"),
        ("drop", r"\bqueda\b|\bcaiu\b|\bcair\b|\bdrop|\bfell\b|\bfall\b|\bbaixou\b|\bdesvaloriz"),
        ("rise", r"\bsubiu\b|\bsubida\b|\brise\b|\brose\b|\baumento\b|\bvaloriz"),
        ("min", r"barat|\bmenor\b|\bm[ií]nim|\blowest\b|cheapest|\bleast\b|melhor (?:deal|oferta|pre[cç]o|negocio)|best (?:deal|price)"),
        ("max", r"\bmais car|\bcar[oa]s?\b|\bmaior\b|\bm[aá]xim|\bhighest\b|most expensive|\bpeak\b"),
        ("lookup", r"\bquanto\b|\bhow much\b|\bqual (?:o|foi o|é o) (?:pre[cç]o|valor)\b|\bwhat (?:is|was) the (?:price|value)\b"))
_PRICE_WORDS = r"pre[cç]o|price|custa|custou|cost|valor|value|conta|pago|paid"
_GENERIC_PARTS = {"brl", "usd", "pct", "gb", "tb", "mb", "mhz", "r", "id", "de", "do", "da"}
_MORE = r"(?:mais de|acima de|more than|over|above|maior que|superior a|passou de)"
_LESS = r"(?:menos de|abaixo de|less than|under|below|menor que|inferior a)"
_STOP = {"qual", "quais", "quanto", "quanta", "quantos", "quantas", "como", "onde", "arquivo", "dados", "nossos",
         "nossa", "planilha", "file", "data", "which", "what", "preço", "preco", "price", "valor", "mais", "menos",
         "memória", "memoria", "para", "with", "from", "that", "este", "esta", "essa", "esse", "teve", "foram"}


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(text).lower()) if unicodedata.category(c) != "Mn")


def suggest(columns, rows, question: str) -> list:
    """Argument lists for datatable.py that answer *question*, from words that match this table's own
    column names and values; [] when nothing clearly matches. Deterministic and conservative."""
    q = _fold(question)
    label, url, numeric, groups = roles(columns, rows)
    op = next((name for name, rx in _OPS if re.search(rx, q)), None)
    # Value column: a column whose own name word is in the question (etanol -> etanol_brl), else the
    # price-like column when the question talks about price.
    def parts(c):
        return [w for w in re.split(r"[^a-z0-9]+", _fold(c)) if w and w not in _GENERIC_PARTS]
    named = [c for c in numeric if any(re.search(rf"\b{re.escape(w)}", q) for w in parts(c) if len(w) >= 3)]
    named.sort(key=lambda c: c in groups)  # "semana 3" names a filter, not the value to compute
    change_cols = [c for c in numeric if _CHANGE_HINT.search(c)]
    price_cols = [c for c in numeric if _VALUE_HINT.search(c) and not _CHANGE_HINT.search(c)]
    if op in ("drop", "rise"):
        value = next((c for c in named if c in change_cols), change_cols[0] if change_cols else None)
    else:
        value = next((c for c in named if c not in change_cols), None)
        if value is None and (re.search(_PRICE_WORDS, q) or op in ("min", "max")) and price_cols:
            value = price_cols[0]
    wheres, row_range = [], None
    filled = {c: [r[c] for r in rows if str(r.get(c, "")).strip()] for c in columns}
    for c in columns:
        if c in (url,) or c == value:
            continue
        values = sorted({str(v).strip() for v in filled[c]}, key=len, reverse=True)
        if not (1 <= len(values) <= 12):
            continue
        for v in values:
            fv = _fold(v)
            if c in numeric:
                unit = next((u for u in ("gb", "tb", "mb", "mhz") if u in _fold(c)), None)
                num = show(number(v))
                hits = (unit and re.search(rf"(?<![\d.,]){re.escape(num)}\s*{unit}\b", q)) or \
                       any(re.search(rf"\b{re.escape(w)}\s+{re.escape(num)}\b", q) for w in parts(c) if len(w) >= 3)
                if hits:
                    wheres.append(f"{c}={num}")
                    break
            elif len(fv) >= 3 and re.search(rf"(?<!\w){re.escape(fv)}(?!\w)", q):
                wheres.append(f"{c}={v}")
                break
    target = value or (price_cols[0] if price_cols else None)
    m = re.search(rf"{_MORE}\s*(?:r\$\s*)?(-?\d+(?:[.,]\d+)?)", q) or re.search(rf"{_LESS}\s*(?:r\$\s*)?(-?\d+(?:[.,]\d+)?)", q)
    if m and target:
        sign = ">" if re.match(_MORE, m.group(0)) else "<"
        wheres.append(f"{target}{sign}{show(number(m.group(1)))}")
    # "quantas ... têm preço": only rows that have a value.
    if op == "count" and target and re.search(rf"\b(?:t[eê]m|tem|com|have|has|with)\s+(?:um\s+|a\s+)?(?:{_PRICE_WORDS})", q):
        wheres.append(f"{target}!=")
    # A range of label values in order (de janeiro a junho -> rows 1-6).
    labels = [_fold(r.get(label, "")) for r in rows]
    if label not in numeric and len(set(labels)) == len(labels):
        hit_rows = [i for i, lv in enumerate(labels, 1)
                    if len(lv) >= 3 and re.search(rf"\b{re.escape(lv)}\w*", q)]
        if len(hit_rows) >= 2 and re.search(r"\bde\b.+\b(?:a|ate|até)\b|\bfrom\b.+\bto\b|\bentre\b|\bbetween\b", q):
            row_range = f"{min(hit_rows)}-{max(hit_rows)}"
    # A product named by a rare word (NEMIX): filter the label column on it.
    if op in (None, "lookup") and label not in numeric:
        for tok in sorted(set(re.findall(r"[a-z0-9]{4,}", q)) - _STOP, key=len, reverse=True):
            n = sum(tok in lv for lv in labels)
            if 1 <= n <= 3:
                wheres = [f"{label}~{tok}"]  # the product's own name beats a category filter
                break
    where_args = [a for w in wheres for a in ("--where", w)] + (["--rows", row_range] if row_range else [])
    where_cols = [re.split(r"[<>!=~]", w, maxsplit=1)[0] for w in wheres]
    show_cols = ",".join(dict.fromkeys(c for c in (label, value, *price_cols[:1], *where_cols, *groups[:2], url) if c))
    if op == "count":
        return [["--count", *where_args]]
    if op in ("avg", "sum") and value:
        return [[f"--{op}", value, *where_args]]
    if op in ("min", "drop") and target:
        return [[*where_args, "--sort", value or target, "--top", "3", "--cols", show_cols]]
    if op in ("max", "rise") and target:
        return [[*where_args, "--sort", value or target, "--desc", "--top", "3", "--cols", show_cols]]
    if wheres or row_range:
        return [[*where_args, "--cols", ",".join(dict.fromkeys(
            c for c in (label, *where_cols, *[c for c in numeric if c not in groups], url) if c))]]
    return []


def select(rows, wheres, row_range):
    picked = list(enumerate(rows, 1))
    if row_range:
        a, _, b = row_range.partition("-")
        lo, hi = int(a), int(b or a)
        picked = [(i, r) for i, r in picked if lo <= i <= hi]
    for cond in wheres:
        cmp = re.match(r"^([^<>!=~]+)(>=|<=|!=|>|<)(.*)$", cond)
        if cmp:
            col, op, val = cmp.groups()
            if op == "!=":
                picked = [(i, r) for i, r in picked if str(r.get(col, "")).strip().lower() != val.strip().lower()
                          and not (number(val) is not None and number(r.get(col)) == number(val))]
                continue
            limit = number(val)
            if limit is None:
                raise SystemExit(f"{cond!r}: {val!r} is not a number")
            test = {">": lambda x: x > limit, "<": lambda x: x < limit,
                    ">=": lambda x: x >= limit, "<=": lambda x: x <= limit}[op]
            picked = [(i, r) for i, r in picked if number(r.get(col)) is not None and test(number(r.get(col)))]
            continue
        if "~" in cond and "=" not in cond.split("~", 1)[0]:
            col, _, val = cond.partition("~")
            picked = [(i, r) for i, r in picked if val.lower() in str(r.get(col, "")).lower()]
            continue
        col, _, val = cond.partition("=")
        picked = [(i, r) for i, r in picked
                  if str(r.get(col, "")).strip().lower() == val.strip().lower()
                  or (number(val) is not None and number(r.get(col)) == number(val))]
    return picked


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("file")
    ap.add_argument("--where", action="append", default=[])
    ap.add_argument("--rows")
    ap.add_argument("--sort")
    ap.add_argument("--desc", action="store_true")
    ap.add_argument("--top", type=int, default=0)
    ap.add_argument("--cols")
    ap.add_argument("--count", action="store_true")
    for agg in ("avg", "sum", "min", "max"):
        ap.add_argument(f"--{agg}")
    a = ap.parse_args(argv)
    path = Path(a.file).expanduser()
    columns, rows = load(path)
    known = set(columns)
    for cond in a.where:
        col = re.split(r"[<>!=~]", cond, maxsplit=1)[0]
        if col not in known:
            print(f"no column {col!r}. Columns: {', '.join(columns)}")
            return 2
    for col in filter(None, [a.sort, a.avg, a.sum, a.min, a.max]):
        if col not in known:
            print(f"no column {col!r}. Columns: {', '.join(columns)}")
            return 2
    if not (a.where or a.rows or a.sort or a.count or a.avg or a.sum or a.min or a.max or a.cols):
        print(card(path))
        return 0
    label, url, _, _ = roles(columns, rows)
    picked = select(rows, a.where, a.rows)
    scope = f"{len(picked)} of {len(rows)} rows" + (f" where {' and '.join(a.where)}" if a.where else "") \
        + (f" in rows {a.rows}" if a.rows else "")
    if not picked:
        print(f"no row matches ({scope}): the file has no such row, so that value is missing")
        return 0
    if a.count:
        print(f"count: {len(picked)} ({scope})")
    for name in ("avg", "sum", "min", "max"):
        col = getattr(a, name)
        if not col:
            continue
        vals = [(number(r.get(col)), i, r) for i, r in picked if number(r.get(col)) is not None]
        if not vals:
            print(f"{name} {col}: no values ({scope})")
            continue
        nums = [v for v, _, _ in vals]
        if name in ("avg", "sum"):
            res = statistics.mean(nums) if name == "avg" else sum(nums)
            print(f"{name} {col}: {show(round(res, 2))} over {len(nums)} values ({scope})")
        else:
            best = (min if name == "min" else max)(nums)
            ties = [describe_row(r, label, url, i) for v, i, r in vals if v == best]
            print(f"{name} {col}: {show(best)} ({'; '.join(ties[:3])}) ({scope})")
    if a.sort or a.cols or (not a.count and not any(getattr(a, n) for n in ("avg", "sum", "min", "max"))):
        if a.sort:
            have = [(i, r) for i, r in picked if number(r.get(a.sort)) is not None or str(r.get(a.sort, "")).strip()]
            have.sort(key=lambda p: (number(p[1].get(a.sort)) if number(p[1].get(a.sort)) is not None
                                     else float("inf")), reverse=a.desc)
            if a.desc:
                have = [p for p in have if number(p[1].get(a.sort)) is not None]
            picked = have
        # Without --sort, a filter is a lookup: show every column, so an empty cell is seen as empty.
        cols = a.cols.split(",") if a.cols else ([c for c in (label, a.sort, url) if c] if a.sort else columns[:10])
        cols = list(dict.fromkeys(cols))
        shown = picked[: a.top] if a.top else picked[:20]
        print(f"rows ({scope}" + (f", sorted by {a.sort}{' desc' if a.desc else ''}" if a.sort else "") + "):")
        for i, r in shown:
            print(f"  row {i}: " + " | ".join(
                f"{c}={r.get(c)}" if str(r.get(c, "")).strip() else f"{c}=(EMPTY: no value in the file)" for c in cols))
        if len(picked) > len(shown):
            print(f"  ... {len(picked) - len(shown)} more (use --top N)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
