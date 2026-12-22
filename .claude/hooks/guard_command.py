"""Claude Code PreToolUse hook for Bash and PowerShell: the AGENTS.md rules that allow no exception.

Blocks (exit 2, the reason goes back to Claude):
- ``git add`` with ``-f``/``--force``: ignored files (model weights, labels, frames) stay ignored.
- ``git commit`` with ``--no-verify``/``-n``, or with ``-c core.hooksPath=...``, or while this clone has
  not enabled the shared hooks (``git config core.hooksPath .githooks``): the pre-commit check
  (.githooks/check_commit_safety.py) must run on every commit.
- ``sop_grading_cli`` with ``--force`` or ``--allow-dirty``: a deliberate rerun is the user's own command.
- ``gh pr create`` whose body has no filled ``## Code review`` section: review comes before the PR.
Asks the user (permission prompt, also in auto mode):
- any other ``sop_grading_cli`` run, since it calls the paid model.

Input is the hook JSON on stdin; see https://code.claude.com/docs/en/hooks. Standard library only.
"""
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

SEPARATORS = {";", "&", "&&", "|", "||", "(", ")", "\n"}
GIT_OPTS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}
# git commit short options that take a value (the rest of the cluster, or the next word)
COMMIT_VALUE_SHORTS = set("mFCct")
# git commit short options whose optional value can only be attached (-S<keyid>, -u<mode>)
COMMIT_ATTACHED_SHORTS = set("Su")
GH_OPTS_WITH_VALUE = {"-R", "--repo", "--hostname"}
REVIEW_RE = re.compile(r"^##\s*Code review[^\n]*\n(.*?)(?=^##\s|\Z)", re.MULTILINE | re.DOTALL | re.IGNORECASE)


def segments(command: str) -> list[list[str]]:
    """Words of each simple command, split at ; & | && || and parentheses (quotes respected)."""
    # a line continuation (bash "\\", PowerShell "`") joins two lines into one command
    command = re.sub(r"(\\|`)\r?\n", " ", command.replace("\r\n", "\n"))
    lex = shlex.shlex(command, posix=True, punctuation_chars=";&|()\n")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        words = list(lex)
    except ValueError:  # unbalanced quotes (a heredoc, PowerShell escapes): fall back to plain splitting
        words = command.replace(";", " ; ").replace("|", " | ").split()
    out, cur = [], []
    for w in words:
        if w in SEPARATORS or set(w) <= set(";&|()\n"):
            if cur:
                out.append(cur)
            cur = []
        else:
            cur.append(w)
    if cur:
        out.append(cur)
    return out


PREFIX_WORDS = {"env", "sudo", "command", "exec", "time", "nohup", "&"}  # & is PowerShell's call operator


def program_index(words: list[str]) -> int:
    """Index of the word that is the program run: after VAR=value assignments and wrappers such as env."""
    i = 0
    while i < len(words) and (words[i] in PREFIX_WORDS or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[i])):
        i += 1
    return i


def is_program(word: str, name: str) -> bool:
    base = word.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return base in (name, name + ".exe")


def git_call(words: list[str]):
    """(global option words, subcommand, its arguments) when the words run git, else None."""
    i = program_index(words)
    if i >= len(words) or not is_program(words[i], "git"):
        return None
    globals_, j = [], i + 1
    while j < len(words):
        w = words[j]
        if w in GIT_OPTS_WITH_VALUE:
            globals_ += words[j:j + 2]
            j += 2
        elif w.startswith("-"):
            globals_.append(w)
            j += 1
        else:
            return globals_, w, words[j + 1:]
    return None


def is_long_option(arg: str, full: str, shortest: int) -> bool:
    """git accepts any unambiguous prefix of a long option: --no-veri means --no-verify."""
    name = arg.split("=", 1)[0]
    return len(name) >= shortest and full.startswith(name)


def add_is_forced(args: list[str]) -> bool:
    for a in args:
        if a == "--":
            return False
        if is_long_option(a, "--force", 3) or (re.fullmatch(r"-[A-Za-z]+", a) and "f" in a):
            return True
    return False


def commit_skips_hooks(args: list[str]) -> bool:
    skip_next = False
    for a in args:
        if skip_next:
            skip_next = False
            continue
        if a == "--":
            return False
        if is_long_option(a, "--no-verify", len("--no-veri")):  # --no-ver is ambiguous with --no-verbose
            return True
        if a.startswith("--"):
            continue
        if re.fullmatch(r"-[A-Za-z].*", a):
            for k, ch in enumerate(a[1:]):
                if ch == "n":
                    return True
                if ch in COMMIT_VALUE_SHORTS:
                    skip_next = k == len(a) - 2  # the value is the next word
                    break
                if ch in COMMIT_ATTACHED_SHORTS:
                    break
    return False


def hooks_enabled(cwd: str, globals_: list[str]) -> bool:
    repo = cwd
    if "-C" in globals_:
        k = globals_.index("-C")
        if k + 1 < len(globals_):
            repo = str(Path(cwd, globals_[k + 1]))
    try:
        value = subprocess.run(["git", "config", "--get", "core.hooksPath"], cwd=repo, capture_output=True,
                               text=True, encoding="utf-8", timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return False
    return value.replace("\\", "/").rstrip("/").endswith(".githooks")


def gh_pr_create(words: list[str]) -> bool:
    """True for gh pr create / gh pr new, global flags such as -R owner/repo allowed anywhere."""
    p = program_index(words)
    if p >= len(words) or not is_program(words[p], "gh"):
        return False
    rest, k = [], p + 1
    while k < len(words) and len(rest) < 2:
        w = words[k]
        if w in GH_OPTS_WITH_VALUE:
            k += 2
        elif w.startswith("-"):
            k += 1
        else:
            rest.append(w)
            k += 1
    return rest in (["pr", "create"], ["pr", "new"])


def changes_hooks_path(args: list[str]) -> bool:
    """git config that sets or unsets core.hooksPath to anything but .githooks."""
    if not any(a.lower() == "core.hookspath" for a in args):
        return False
    if any(a in ("--get", "--get-all", "--list", "-l") for a in args):
        return False
    k = next(i for i, a in enumerate(args) if a.lower() == "core.hookspath")
    value = args[k + 1] if k + 1 < len(args) else None
    return any(a.startswith("--unset") for a in args) or value is None or \
        value.replace("\\", "/").rstrip("/") not in (".githooks", "./.githooks")


def pr_body(words: list[str], command: str, cwd: str) -> str | None:
    """The PR body given to gh pr create, or None when there is none to check."""
    for k, w in enumerate(words):
        nxt = words[k + 1] if k + 1 < len(words) else None
        if w in ("--body", "-b") and nxt is not None:
            return nxt
        if w.startswith("--body="):
            return w.split("=", 1)[1]
        if w in ("--body-file", "-F") and nxt is not None:
            if nxt == "-":
                return command  # a heredoc or pipe: the body is in the command text
            try:
                return Path(cwd, nxt).read_text(encoding="utf-8")
            except OSError:
                return None
        if w.startswith("--body-file="):
            try:
                return Path(cwd, w.split("=", 1)[1]).read_text(encoding="utf-8")
            except OSError:
                return None
    return None


def review_filled(body: str) -> bool:
    m = REVIEW_RE.search(body)
    if not m:
        return False
    text = re.sub(r"<!--.*?-->", "", m.group(1), flags=re.DOTALL)
    return bool(text.strip())


def check(command: str, cwd: str) -> tuple[str, str] | None:
    """('block' or 'ask', reason) for the first rule the command breaks, else None."""
    asks = []
    for words in segments(command):
        call = git_call(words)
        if call:
            globals_, sub, args = call
            if sub == "add" and add_is_forced(args):
                return "block", ("不得用 git add -f／--force 強制加入被忽略的檔案（AGENTS.md「Git 與本機檔案」）。"
                                 "被忽略的檔案（模型權重、標記表、影格、.env）一律不提交。")
            if sub == "config" and changes_hooks_path(args):
                return "block", "不要改動 core.hooksPath：pre-commit 檢查要在每次 commit 執行（只允許設成 .githooks）。"
            if sub == "commit":
                if commit_skips_hooks(args):
                    return "block", "不得用 --no-verify／-n 略過 pre-commit 檢查（.githooks/check_commit_safety.py）。"
                if any(g.lower().startswith("core.hookspath") for g in globals_):
                    return "block", "不得用 -c core.hooksPath 覆寫 pre-commit 檢查。"
                if not hooks_enabled(cwd, globals_):
                    return "block", ("這個 clone 還沒啟用共用的 git hooks，commit 前不會檢查權重、影格、標記表與姓名。"
                                     "先執行 git config core.hooksPath .githooks（README「協作規則與防呆」），再 commit。")
        if any("sop_grading_cli" in w for w in words):
            if any(w in ("--force", "--allow-dirty") or w.startswith(("--force=", "--allow-dirty=")) for w in words):
                return "block", ("不要用 --force／--allow-dirty 繞過重複或 dirty 檢查（.claude/skills/sop-run/SKILL.md「執行」）。"
                                 "刻意重測穩定性時，請使用者自己執行並在紀錄中說明。")
            if not any(w in ("--help", "-h") for w in words):
                asks.append("sop_grading_cli 會呼叫付費模型：確認影片在使用者同意的範圍內，"
                            "並已用 run_record.py 查過同一版本沒有評過（.claude/skills/sop-run/SKILL.md「執行」）。")
        if gh_pr_create(words):
            body = pr_body(words, command, cwd)
            if body is None or not review_filled(body):
                return "block", ("PR 描述要有填好的「## Code review 結果」一節（AGENTS.md「Code review」）："
                                 "先對分支相對 main 的完整變更做 /code-review，把找到、修正與不修的問題寫進去，"
                                 "再用 --body 或 --body-file 帶入 PR 範本的內容。")
    if asks:
        return "ask", asks[0]
    return None


def main() -> int:
    for stream in (sys.stdin, sys.stdout, sys.stderr):  # Claude Code speaks UTF-8; Windows defaults to cp950
        stream.reconfigure(encoding="utf-8")
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    command = (event.get("tool_input") or {}).get("command") or ""
    try:
        result = check(command, event.get("cwd") or ".")
    except Exception as exc:  # fail closed: a broken guard must not let the command through unchecked
        print(f"guard_command 檢查失敗（{type(exc).__name__}: {exc}），指令未執行；請回報這個錯誤。", file=sys.stderr)
        return 2
    if result is None:
        return 0
    decision, reason = result
    if decision == "block":
        print(reason, file=sys.stderr)
        return 2
    json.dump({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                      "permissionDecisionReason": reason}}, sys.stdout, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
