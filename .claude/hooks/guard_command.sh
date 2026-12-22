#!/bin/sh
# Runs guard_command.py with the first Python 3.10+ found (python3 may be a Windows Store stub).
# No Python: exit 1, a non-blocking hook error shown to the user; the git pre-commit hook still checks commits.
dir=$(dirname "$0")
for py in python3 python; do
  if command -v "$py" >/dev/null 2>&1 && "$py" -c "import sys; sys.exit(sys.version_info < (3, 10))" 2>/dev/null; then
    exec "$py" "$dir/guard_command.py"
  fi
done
echo "guard_command: 找不到 Python 3.10 以上，AGENTS.md 的指令檢查沒有執行" >&2
exit 1
