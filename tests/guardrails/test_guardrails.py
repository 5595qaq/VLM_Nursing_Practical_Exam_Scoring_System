"""Tests for the commit check (.githooks/check_commit_safety.py) and the Claude Code command hook
(.claude/hooks/guard_command.py). Standard library + pytest; git is needed for the repo tests."""
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


safety = _load("check_commit_safety", ROOT / ".githooks" / "check_commit_safety.py")
guard = _load("guard_command", ROOT / ".claude" / "hooks" / "guard_command.py")


# ---- check_commit_safety ---------------------------------------------------------------------------

@pytest.mark.parametrize("path", [
    "models/gazelle.pt", "backend/app/models/x.safetensors", "vlm_data/VID_0081.mp4",
    "sop-video-grading/runs/VID_0081/frame_0012.JPG", "a/b.png", ".env", "backend/.env.local",
    "secrets/sa.json", "x/secrets/key.json",
    "無菌抽藥技術_vial粉劑_影片標記表_已填.xlsx - SOP標記明細 (6).csv", "人工核對_0.22.csv", "標記表.xlsx",
])
def test_blocked_paths(path):
    assert safety.blocked_reason(path)


@pytest.mark.parametrize("path", [
    "README.md", "sop-video-grading/runs/VID_0081/rubric1.42/grading.json", ".env.example",
    "frontend/style.css", "sop-video-grading/rubric.json", "docs/secrets.md", "tests/data/labels.csv",
])
def test_allowed_paths(path):
    assert safety.blocked_reason(path) is None


def test_personal_tokens_take_the_name_part():
    paths = [r"root\20250522-臨床\1\20250522_王小明.mp4"] * 30  # one row per step
    paths += [r"root\粉劑-student\第1站\李大華-粉劑.mp4", r"root\粉劑-student\第2站\陳美玲-粉劑.mp4"]
    # a student with many videos is still a name (review: a frequency cutoff dropped them)
    paths += [rf"root\粉劑-student\第{i}站\張志強-粉劑.mp4" for i in range(1, 6)]
    assert safety.personal_tokens(paths) == {"王小明", "李大華", "陳美玲", "張志強"}  # no date, no 粉劑


def test_find_personal_reports_file_and_line_only():
    diff = ("diff --git a/x.md b/x.md\n--- a/x.md\n+++ b/x.md\n@@ -3,0 +4,2 @@\n"
            "+VID_0081 正確\n+王小明 的影片\n"
            "diff --git a/y.md b/y.md\ndeleted file mode 100644\n--- a/y.md\n+++ /dev/null\n@@ -1 +0,0 @@\n-王小明\n")
    assert safety.find_personal(diff, {"王小明"}) == [("x.md", 5)]
    assert safety.find_personal(diff, set()) == []


def test_added_line_starting_with_plus_plus_is_content():
    # an added line "++ x" shows as "+++ x"; it must not be read as a new file header
    diff = ("diff --git a/x.md b/x.md\n--- a/x.md\n+++ b/x.md\n@@ -1 +1,3 @@\n-old\n"
            "+++ b/elsewhere\n+王小明\n+tail\n")
    assert safety.find_personal(diff, {"王小明"}) == [("x.md", 2)]


def test_non_ascii_file_name_is_scanned(repo):
    root, run = repo
    run("config", "core.quotePath", "true")
    run("config", "diff.noprefix", "true")
    _label_sheet(root)
    (root / "人工筆記.md").write_text("王小明\n", encoding="utf-8")
    run("add", "人工筆記.md")
    assert safety.main(["--staged"]) == 1


@pytest.fixture
def repo(tmp_path, monkeypatch):
    if not shutil.which("git"):
        pytest.skip("git not installed")
    run = lambda *a: subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)
    run("init", "-q")
    run("config", "user.email", "t@example.com")
    run("config", "user.name", "t")
    monkeypatch.setattr(safety, "ROOT", tmp_path)
    return tmp_path, run


def _label_sheet(root):
    rows = ["標題", "", "影片相對路徑,步驟編號", r"a\b\1\20250522_王小明.mp4,1", r"a\b\1\20250522_王小明.mp4,2"]
    (root / "影片標記表 - SOP標記明細.csv").write_text("\n".join(rows), encoding="utf-8")


def test_staged_name_is_refused(repo, capsys):
    root, run = repo
    _label_sheet(root)
    (root / "notes.md").write_text("VID_0001 是王小明\n", encoding="utf-8")
    run("add", "notes.md")
    assert safety.main(["--staged"]) == 1
    err = capsys.readouterr().err
    assert "notes.md:1" in err and "王小明" not in err


def test_staged_weight_is_refused_and_clean_passes(repo, capsys):
    root, run = repo
    (root / "ok.md").write_text("VID_0001\n", encoding="utf-8")
    run("add", "ok.md")
    assert safety.main(["--staged"]) == 0
    assert "略過姓名檢查" in capsys.readouterr().err  # no label sheet here
    (root / "m.pt").write_bytes(b"\0")
    run("add", "m.pt")
    assert safety.main(["--staged"]) == 1


def test_all_mode_checks_tracked_files(repo):
    root, run = repo
    (root / "a.md").write_text("x\n", encoding="utf-8")
    run("add", "a.md")
    run("commit", "-qm", "a", "--no-verify")
    assert safety.main(["--all"]) == 0
    (root / "f.png").write_bytes(b"\0")
    run("add", "f.png")
    assert safety.main(["--all"]) == 1


def test_this_repo_has_no_blocked_files():
    assert safety.main(["--all"]) == 0


# ---- guard_command ----------------------------------------------------------------------------------

@pytest.fixture
def hooks_on(monkeypatch):
    monkeypatch.setattr(guard, "hooks_enabled", lambda cwd, g: True)


@pytest.mark.parametrize("cmd", [
    "git add -f models/gazelle.pt", "git add --force x", "git -C repo add -fA", "git status && git add -Af x",
    "cd x; git add -f y", "GIT_COMMIT=abc git add -f y", "env A=1 git add --force y",
    "git add --forc models/gazelle.pt", "git add \\\n  -f models/gazelle.pt",
])
def test_forced_add_blocked(cmd, hooks_on):
    assert guard.check(cmd, ".")[0] == "block"


@pytest.mark.parametrize("cmd", [
    "git add sop-video-grading/runs/VID_0081/", "git add -A", "git add -- -f", "git commit -m 'fix -f flag'",
    "echo git add -f", "git log --oneline -5", "python sop-video-grading/scripts/run_record.py VID_0081",
])
def test_harmless_commands_pass(cmd, hooks_on):
    assert guard.check(cmd, ".") is None


@pytest.mark.parametrize("cmd", [
    "git commit --no-verify -m x", "git commit -nm x", "git commit -an -m x",
    "git -c core.hooksPath=/dev/null commit -m x",
    "git commit -S -n -m x", "git commit --no-veri -m x", "git commit -m x \\\n  --no-verify",
    "git commit -m x `\r\n  --no-verify",
])
def test_commit_skipping_hooks_blocked(cmd, hooks_on):
    assert guard.check(cmd, ".")[0] == "block"


@pytest.mark.parametrize("cmd", ["git commit -m now", "git commit -m 'no -n here'", "git commit -F msg.txt",
                                 "git commit -S -m signed", "git commit -uno -m x", "git commit --no-verbose -m x",
                                 'git commit -m "$(cat <<\'EOF\'\nline -n\nEOF\n)"'])
def test_commit_with_message_passes(cmd, hooks_on):
    assert guard.check(cmd, ".") is None


@pytest.mark.parametrize("cmd,decision", [
    ("git config core.hooksPath /dev/null", "block"), ("git config --unset core.hooksPath", "block"),
    ("git config --global core.hooksPath x", "block"), ("git config core.hooksPath .githooks", None),
    ("git config --get core.hooksPath", None),
])
def test_hooks_path_changes(cmd, decision, hooks_on):
    result = guard.check(cmd, ".")
    assert (result[0] if result else None) == decision


def test_commit_without_shared_hooks_blocked(monkeypatch):
    monkeypatch.setattr(guard, "hooks_enabled", lambda cwd, g: False)
    decision, reason = guard.check("git commit -m x", ".")
    assert decision == "block" and "core.hooksPath .githooks" in reason


def test_grading_cli():
    base = "docker compose run --rm worker python -m app.sop_grading_cli /data/v.mp4 --video-id VID_0081"
    assert guard.check(base, ".")[0] == "ask"
    assert guard.check(base + " --steps 15,17", ".")[0] == "ask"
    assert guard.check(base + " --force", ".")[0] == "block"
    assert guard.check(base + " --allow-dirty", ".")[0] == "block"
    assert guard.check(base + " \\\n  --force", ".")[0] == "block"
    assert guard.check("python -m app.sop_grading_cli --help", ".") is None
    env_form = 'SOP_RUN_BY=me GIT_COMMIT=$(python sop-video-grading/scripts/git_commit.py) ' + base
    assert guard.check(env_form, ".")[0] == "ask"


BODY_OK = "## 修改內容\n\nx\n\n## Code review 結果\n\n- 找到 1 個問題，已修正\n\n## 測試\n\npytest ok\n"
BODY_EMPTY = "## 修改內容\n\nx\n\n## Code review 結果\n\n<!-- 找到哪些問題 -->\n\n## 測試\n"


def test_pr_create(tmp_path):
    assert guard.check(f"gh pr create --title t --body '{BODY_OK}'", ".") is None
    assert guard.check(f"gh pr create --title t --body '{BODY_EMPTY}'", ".")[0] == "block"
    assert guard.check("gh pr create --fill", ".")[0] == "block"
    assert guard.check("gh pr new --fill", ".")[0] == "block"
    assert guard.check("gh -R owner/repo pr create --fill", ".")[0] == "block"
    assert guard.check(f"gh pr create -R owner/repo --body '{BODY_OK}'", ".") is None
    (tmp_path / "body.md").write_text(BODY_OK, encoding="utf-8")
    assert guard.check("gh pr create -t t --body-file body.md", str(tmp_path)) is None
    heredoc = f"gh pr create --title t --body-file - <<'EOF'\n{BODY_OK}EOF"
    assert guard.check(heredoc, ".") is None
    assert guard.check("gh pr view 12", ".") is None


def _run_hook(event):
    return subprocess.run([sys.executable, str(ROOT / ".claude" / "hooks" / "guard_command.py")],
                          input=json.dumps(event), capture_output=True, text=True, encoding="utf-8")


def test_hook_protocol():
    blocked = _run_hook({"tool_name": "Bash", "tool_input": {"command": "git add -f m.pt"}, "cwd": str(ROOT)})
    assert blocked.returncode == 2 and "git add -f" in blocked.stderr
    asked = _run_hook({"tool_name": "Bash", "tool_input": {"command": "python -m app.sop_grading_cli v.mp4"}})
    out = json.loads(asked.stdout)["hookSpecificOutput"]
    assert asked.returncode == 0 and out["permissionDecision"] == "ask"
    assert _run_hook({"tool_name": "Bash", "tool_input": {"command": "ls"}}).returncode == 0


def test_hook_fails_closed(monkeypatch):
    def boom(command, cwd):
        raise RuntimeError("bug")
    monkeypatch.setattr(guard, "check", boom)
    monkeypatch.setattr(sys, "stdin", __import__("io").TextIOWrapper(__import__("io").BytesIO(
        json.dumps({"tool_input": {"command": "ls"}}).encode())))
    assert guard.main() == 2
