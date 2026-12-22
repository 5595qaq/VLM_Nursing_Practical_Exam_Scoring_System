"""Refuse commits that would publish files the project must keep local (AGENTS.md「Git 與本機檔案」「資料來源」).

usage: python .githooks/check_commit_safety.py [--staged | --all]

--staged (default; the pre-commit hook runs this)
    1. No staged file may be a model weight, a video, an image (frames show students' faces), a label or
       review sheet, a .env file or anything under secrets/.
    2. No added line may contain a student's name. Names are read from the video file
       names in the label sheet (``*SOP標記明細*.csv`` in the repo root, or in the main checkout's root when
       this is a git worktree; ignored by Git). Matches are reported
       as file and line only, never the name itself. Without the label sheet (CI, a fresh clone) this
       part is skipped with a note.
--all
    Only part 1, over every tracked file (CI runs this on every PR).

Exit status 1 when something is refused. Only the standard library and git are needed.
"""
import argparse
import csv
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]

BLOCKED_SUFFIXES = {
    # model weights
    ".pt", ".pth", ".ckpt", ".safetensors", ".onnx",
    # videos
    ".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v",
    # images: frames show students' faces
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic",
}
# label and review sheets carry student or reviewer names (see .gitignore)
BLOCKED_NAME_RE = re.compile(r"(標記表|核對|SOP標記明細).*\.(csv|xlsx)$", re.IGNORECASE)
LABEL_GLOB = "*SOP標記明細*.csv"
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]{2,}")
# a file-name word shared by more video files than this is a station or course word, not a name
GENERIC_MAX = 3


def blocked_reason(path: str) -> str | None:
    """Why this repo path must not be committed, or None."""
    p = PurePosixPath(path.replace("\\", "/"))
    name = p.name
    if "secrets" in p.parts[:-1]:
        return "憑證資料夾 secrets/"
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return "環境變數檔 .env（含憑證設定）"
    if BLOCKED_NAME_RE.search(name):
        return "標記表或核對表（含姓名）"
    if p.suffix.lower() in BLOCKED_SUFFIXES:
        return f"{p.suffix.lower()} 檔（模型權重、影片或影格圖片）"
    return None


def personal_tokens(video_paths: list[str]) -> set[str]:
    """Student names taken from the label sheet's video file names (the 8 digits in front are the exam date)."""
    # the label sheet has one row per step: count each video once
    stems = sorted({PurePosixPath(v.replace("\\", "/")).stem for v in video_paths if v.strip()})
    words = Counter()
    per_stem = []
    for stem in stems:
        found = set(_CJK_RUN_RE.findall(stem))
        per_stem.append(found)
        words.update(found)
    tokens = set()
    for stem, found in zip(stems, per_stem):
        tokens.update(w for w in found if words[w] <= GENERIC_MAX)
    return tokens


def label_roots() -> list[Path]:
    """This checkout, and the main checkout when this is a git worktree (the label sheet stays there)."""
    roots = [ROOT]
    try:
        common = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir").strip())
    except (subprocess.CalledProcessError, OSError):
        return roots
    if common.name == ".git" and common.parent.resolve() != ROOT.resolve():
        roots.append(common.parent)
    return roots


def load_label_paths(roots: list[Path]) -> list[str] | None:
    sheets = sorted(s for root in roots for s in root.glob(LABEL_GLOB))
    if not sheets:
        return None
    paths = []
    for sheet in sheets:
        with open(sheet, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        header = next((i for i, r in enumerate(rows) if r and r[0] == "影片相對路徑"), None)
        if header is None:
            continue
        paths.extend(r[0] for r in rows[header + 1:] if r and r[0])
    return paths


def added_lines(diff: str):
    """(file, line number in the new file, text) for every added line of a unified diff with -U0."""
    path, line_no = None, 0
    for raw in diff.splitlines():
        if raw.startswith("+++ "):
            target = raw[4:]
            path = target[2:] if target.startswith("b/") else None
        elif raw.startswith("@@"):
            m = re.search(r"\+(\d+)", raw)
            line_no = int(m.group(1)) if m else 0
        elif raw.startswith("+") and path is not None:
            yield path, line_no, raw[1:]
            line_no += 1


def find_personal(diff: str, tokens: set[str]) -> list[tuple[str, int]]:
    if not tokens:
        return []
    pattern = re.compile("|".join(re.escape(t) for t in sorted(tokens, key=len, reverse=True)))
    return [(path, n) for path, n, text in added_lines(diff) if pattern.search(text)]


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--staged", action="store_true", help="check the staged changes (default)")
    mode.add_argument("--all", action="store_true", help="check every tracked file path")
    args = ap.parse_args(argv)
    sys.stderr.reconfigure(encoding="utf-8")  # Git Bash and CI read UTF-8; Windows defaults to cp950

    if args.all:
        paths = git("ls-files", "-z").split("\0")
    else:
        paths = git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR").split("\0")
    problems = [f"  {p}: {why}" for p in paths if p and (why := blocked_reason(p))]

    if not args.all:
        label_paths = load_label_paths(label_roots())
        if label_paths is None:
            print(f"check_commit_safety: 找不到標記表（{LABEL_GLOB}），略過姓名檢查", file=sys.stderr)
        else:
            diff = git("diff", "--cached", "-U0", "--no-color", "--no-ext-diff", "--diff-filter=ACMR")
            for path, n in find_personal(diff, personal_tokens(label_paths)):
                problems.append(f"  {path}:{n}: 含標記表影片檔名裡的學生姓名（不顯示內容），請改用影片 ID")

    if problems:
        print("check_commit_safety: 這些內容不能 commit（AGENTS.md「Git 與本機檔案」）：", file=sys.stderr)
        print("\n".join(problems), file=sys.stderr)
        print("用 git restore --staged <檔案> 移出暫存區，或修改內容後再 commit。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
