---
name: sop-run
description: 執行 SOP 影片的付費評分（sop_grading_cli）並檢查紀錄。使用者要求「跑」某支影片（例如「幫我跑 VID_0081」），或疊代流程要付費評分時使用。
---

# 執行 SOP 評分

規則來源：AGENTS.md「SOP 評分與切分」。`sop_grading_cli` 每次執行都會跳出確認（`.claude/hooks/guard_command.py`），`--force`、`--allow-dirty` 會被擋下。

## 只執行評分

使用者只要求跑某支影片（例如「幫我跑 VID_0081」）時：

- 用標記表找出影片ID，再用 `python sop-video-grading/scripts/run_record.py` 確認同一版本還沒評過。
- 已知有問題的影片（`eval_grading.py` 的 `UNUSABLE_VIDEOS`、`LAST_RECORDED_STEP`）不要付費重跑。
- 執行 `sop_grading_cli`（下方「執行」）。使用者指定的影片就是同意執行的範圍；工作目錄有別人未 commit 的修改時，照下方規則先問使用者。
- 跑完確認紀錄正常寫進 `sop-video-grading/runs/`：檔案齊全（`record.json`、`segmentation.json`、`grading.json`、每個任務的對話紀錄）、`validate_grading.py --final` 通過（只評部分步驟時，沒評的步驟仍是待判定，這類錯誤不算；檢查舊版本的紀錄時，rubric 版本不符的錯誤也不算）、沒有學生姓名或原始影片路徑、commit 沒有 `-dirty`。
- 回報紀錄位置、token 用量與執行時間，並問使用者要不要 commit 紀錄。
- 不抽影格、不判斷結果對錯、不比對標記表，除非使用者另外要求；要進入疊代流程（`.claude/skills/sop-iterate/SKILL.md`）前先問使用者。

## 執行

- 用 `backend/app/sop_grading_cli.py`（指令見 README「命令列」），只重評受影響的步驟時用 `--steps`。
- 評分會呼叫付費模型：使用者沒有明確指定影片、要跑的影片比使用者指定的多，或單支影片預估超過 200 萬 input tokens 時，先問使用者（參考：VID_0081 是 11 分鐘的影片，切分約 52 萬、評分約 79 萬，合計約 131 萬）。
- 不得把標記表或參考答案的判定、說明放進評分 agent 的輸入；`labels_to_segmentation.py` 只能帶時間。
- 執行時帶 `SOP_RUN_BY` 與 `GIT_COMMIT`（用 README 的寫法，有未 commit 的修改會帶 `-dirty`），跑完把 `sop-video-grading/runs/` 的新紀錄一起 commit。規則有改就先遞增 rubric 或 SKILL.md 版本並 commit 再跑（疊代中用分支版本，見 AGENTS.md「多人協作」），否則會被當成重複或 dirty 而拒絕；不要用 `--force`、`--allow-dirty` 繞過。刻意重測穩定性時由使用者自己執行，並在紀錄中說明。
- 共用的工作目錄常有別人未 commit 的修改，`GIT_COMMIT` 會帶 `-dirty` 而被拒絕。不要為了跑評分而 commit、stash 或還原別人的修改，也不要用 `--allow-dirty` 繞過；先告訴使用者，由使用者決定等對方 commit，或改在乾淨的 `git worktree` 跑。Claude Code 開的 worktree（`claude -w`）會依 `.worktreeinclude` 複製 `.env` 與 `secrets/`；用 `git worktree add` 開的沒有，要另外指定 `--env-file` 與 `GCP_SA_KEY_PATH`。紀錄會寫在 worktree 的 `sop-video-grading/runs/`，跑完複製回原工作目錄再 commit。
- commit 紀錄時只加 `sop-video-grading/runs/<影片ID>/`，不要連同工作目錄裡其他人的修改一起提交。
