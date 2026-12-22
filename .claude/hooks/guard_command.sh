#!/bin/sh
# Runs guard_command.py with the first Python 3.10+ found (python3 may be a Windows Store stub).
# No Python: exit 2 (fail closed), so no command runs unchecked; install Python 3.10+ to continue.
dir=$(dirname "$0")
for py in python3 python; do
  if command -v "$py" >/dev/null 2>&1 && "$py" -c "import sys; sys.exit(sys.version_info < (3, 10))" 2>/dev/null; then
    exec "$py" "$dir/guard_command.py"
  fi
done
echo "guard_command: 找不到 Python 3.10 以上，無法檢查指令，所以擋下（請安裝 Python 3.10 以上）" >&2
exit 2
