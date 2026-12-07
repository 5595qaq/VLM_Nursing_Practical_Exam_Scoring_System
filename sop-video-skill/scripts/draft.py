"""Merge the model's draft update into the working draft (SKILL.md 2.3).

Each action carries only the rows that are new or changed this turn; the external program keeps the
whole table and sends it back every turn.
- A row is `key | ...` (a leading/trailing `|` as in a Markdown table is fine; `|---|` lines are skipped).
  The key is the first column (`5`, `15-17`, `step_id`); `05`, `5.`, `步驟 5` and `5` are the same key,
  and so are `15-17`, `15–17` and `15 - 17`. A later row with the same key replaces the earlier one;
  `key | 刪除` (any remark after 刪除) removes it. A merged row (`21-24`, `15,16,17`) is also removed when the
  update has a row for each of its steps (21, 22, 23, 24): it was split, with or without `21-24 | 刪除`.
- Lines without `|` are notes. They are added after the earlier notes (a line already there is not
  repeated), so one new note never erases the earlier ones. A full rewrite (every step row present)
  rewrites the notes too: its notes replace the earlier ones, so stale notes can be dropped.
- A first line `無變動` (any punctuation or a short remark after it) is not kept; an update that is
  only that keeps the draft.
Every FULL_EVERY-th action the external program asks for the whole draft again, each step re-checked
(only-changed-rows segmentation was less accurate at the boundaries, 2026-11-09); missing_rows tells
which rows such a rewrite left out.

usage: python draft.py OLD_FILE UPDATE_FILE   print the merged draft
"""
import re
import sys
from pathlib import Path

FULL_EVERY = 3  # every third action rewrites the whole draft (SKILL.md 0 and 2.3 say 每 3 個動作)
DELETE = re.compile(r"^(刪除|delete)", re.IGNORECASE)
NO_CHANGE = re.compile(r"^\s*[（(]?\s*(無變動|沒有變動|no change)", re.IGNORECASE)
SEPARATOR = re.compile(r"^[\s|:\-]+$")
LEAD_NUMBER = re.compile(r"(\d+)")
STEP_PREFIX = re.compile(r"^(步驟|step)\s*(?=\d)", re.IGNORECASE)
DASHES = re.compile(r"\s*[-‐－–—~～]\s*")


def _key(cell: str) -> str:
    key = STEP_PREFIX.sub("", cell.strip().rstrip(".:：、"))
    key = DASHES.sub("-", key)
    return str(int(key)) if key.isdigit() else key


def _parse(text: str) -> tuple[dict[str, str | None], list[str]]:
    """(rows by key, None value = delete; note lines)."""
    rows: dict[str, str | None] = {}
    notes: list[str] = []
    for line in text.splitlines():
        if not line.strip() or SEPARATOR.match(line):
            continue
        if "|" not in line:
            notes.append(line.rstrip())
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        key = _key(cells[0])
        if not key:
            notes.append(line.rstrip())  # no first column: keep the text rather than lose it
            continue
        deleted = len(cells) > 1 and bool(DELETE.match(cells[1])) and not any(cells[2:])
        rows[key] = None if deleted else " | ".join([key, *cells[1:]])
    return rows, notes


def _split_up(key: str, have: dict) -> bool:
    """A merged row (`21-24`, `15-16-17`, `23,24`) whose every step has its own row in `have`. A key with a
    name or a round (`25-27 排氣`, `25-27（第2次）`) is left alone: it may be another round of those steps."""
    if key == "1-2":  # models also write N-2 for the second time of step N (`22-2`): here it could be either
        return False
    if re.fullmatch(r"\d+(-\d+)+", key):
        steps = [int(n) for n in key.split("-")]
        wanted = range(steps[0], steps[-1] + 1)
    elif re.fullmatch(r"\d+(\s*[,，、/]\s*\d+)+", key):
        wanted = steps = [int(n) for n in re.findall(r"\d+", key)]
    else:
        return False
    return steps == sorted(set(steps)) and all(have.get(str(n)) is not None for n in wanted)


def _content(update: str) -> str:
    """The update without a leading 無變動 line."""
    lines = [line for line in update.splitlines() if line.strip()]
    if lines and NO_CHANGE.match(lines[0]):
        lines = lines[1:]
    return "\n".join(lines)


def _order(key: str) -> tuple:
    """Rows without a step number (the header) first, then rows by leading step number (15-17 sorts as 15)."""
    number = LEAD_NUMBER.match(key)
    return (1, int(number[1]), key) if number else (0, 0, key)


def merge(old: str, update: str) -> str:
    update = _content(update)
    if not update:
        return old
    rows, notes = _parse(old)
    new_rows, new_notes = _parse(update)
    full = any(LEAD_NUMBER.match(k) for k in rows) and not missing_rows(old, update)
    rows = {key: row for key, row in rows.items() if key in new_rows or not _split_up(key, new_rows)}
    rows.update(new_rows)
    notes = new_notes if full else notes + [line for line in new_notes if line not in notes]
    table = [rows[key] for key in sorted(rows, key=_order) if rows[key] is not None]
    return "\n".join(table + notes)


def missing_rows(current: str, update: str) -> list[str]:
    """Step rows of the current draft the update leaves out (a full rewrite has none; `key | 刪除`
    counts). Rows without a step number, such as the header, are not required."""
    have = _parse(_content(update))[0]
    return [key for key in sorted(_parse(current)[0], key=_order)
            if LEAD_NUMBER.match(key) and key not in have and not _split_up(key, have)]


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    old, update = (Path(p).read_text(encoding="utf-8") for p in argv)
    sys.stdout.reconfigure(encoding="utf-8")
    print(merge(old, update))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
