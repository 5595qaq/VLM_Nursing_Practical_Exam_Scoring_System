# 專案工作規則

## 溝通

- 使用繁體中文回覆。
- 完成修改時，說明修改內容、驗證結果，以及仍存在的限制。

## Git 與本機檔案

- 模型權重（例如 `*.pt`）只保留在本機，不得提交到 Git。
- 特別保留 `models/gazelle.pt` 與 `backend/app/models/gazelle_dinov2_vitb14_inout.pt` 的忽略設定，不得將它們加入版本控制。
- 不得使用 `git add -f` 強制加入被忽略的模型檔。
- 提交前檢查暫存區，避免包含模型權重、憑證、秘密資訊或產生的影片。
- 每個 clone 先執行一次 `git config core.hooksPath .githooks`：pre-commit（`.githooks/check_commit_safety.py`）會擋下模型權重、影片、影格圖片、標記表、`.env`、`secrets/`，以及標記表影片檔名裡的學生姓名；CI 也會檢查檔案類型。Claude Code 另有 `.claude/settings.json` 的 hook，擋 `git add -f`、`--no-verify`、`sop_grading_cli --force／--allow-dirty`、沒寫 review 結果的 `gh pr create`，付費評分前一律詢問。不要繞過這些檢查；誤擋時告訴使用者。

## Code review

- 每次修改完成後，開 PR 前必須先做 code review（例如 `/code-review`），對象是這個分支相對 `main` 的完整變更；沒有做過 review 不得開 PR。
- review 找到的問題要修正；決定不修的，寫明理由。修正後重新執行受影響的測試；修正幅度大時再 review 一次。
- PR 描述要寫 review 的結果：找到哪些問題、哪些已修正、哪些不修以及理由。
- 修改涉及 `backend/app/api/`、上傳或影片處理（ffmpeg、GCS 路徑）、`.github/workflows/`、Dockerfile、依賴、憑證讀取或 `.claude/`、`.githooks/` 的防呆時，另外執行 `/security-review`，結果一併寫進 PR 描述。

## 多人協作

這個專案由多人同時修改 SOP 規則。每個人（以及每個 AI agent）開始工作前都要讀完這一節；CI（`check_versions.py`）與 PR 範本會檢查其中幾項，沒通過不得合併。

### 分工

- **依標準組分工**：每人認領 `sop-video-grading/criteria/` 的一個檔（一組標準，例如 `08-hand-posture.md`、`06-plunger.md`；清單見 `criteria/README.md`），用 GitHub issue 登記（標題如 `[SOP] criteria/06-plunger`），開始前先看有沒有人認領。同一個檔同時只能有一個進行中的分支。`.github/CODEOWNERS` 填上負責人後，GitHub 會自動請他 review 改到該檔的 PR。
- 只改自己的 `criteria/` 檔與 `rubric.json` 裡那些標準的條目。**共用部分**——評分 `SKILL.md`（輸入、動作、final 格式、不要做的事；評分 agent 每個任務都會讀）、`sop-video-skill/SKILL.md` 與 `references/`——要改時先在 issue 說明，PR 標出並通知其他標準組的負責人。
- 一個 PR 只處理一組步驟，一輪疊代就開 PR，不要累積多輪。
- 每人用自己的 clone 或 `git worktree`，不要共用工作目錄；分支從最新的 `main` 開。

### 版本號：疊代時用分支版本，合併前才改正式版本

- 分支上改了規則，版本寫成「`main` 的版本 + `-<主題>.<輪次>`」，例如 SKILL.md `0.29-10b.1`、rubric `1.16-10b.1`；每輪遞增輪次（`.2`、`.3`…）。主題只用小寫英文、數字，和分支主題相同，不同人不得重複。
- 分支版本的評分紀錄照常 commit 到 `sop-video-grading/runs/`，它們的資料夾和正式版本分開，不會和別人撞號。
- **合併前**（一次完成）：
  1. `git rebase origin/main`，解完衝突。
  2. 把版本改成下一個正式版本（`main` 的版本 +1，例如 `0.30`）。期間有別人先合併，就再 rebase 並往上加。
  3. 把 `changelog.d/` 裡的所有片段（包括別人不改版本的修改留下的）移到 `CHANGELOG.md` 的新版本標題下，刪除片段檔。
  4. 用正式版本對這個 PR 負責的步驟重跑最後一輪的影片並 commit 紀錄。rebase 沒帶進別人對同一個 criteria 檔或共用部分的修改時，可以只跑 1 支確認，在 PR 寫明理由。
- 評分端的 `CHANGELOG.md` 以評分 SKILL.md 版本為標題（例如 `## 0.30（rubric 1.17）`），所以改 rubric 時評分 SKILL.md 也要遞增；只改 SKILL.md 時 rubric 不動。sop-video-skill 的版本獨立。

### 不會衝突的紀錄方式

- **CHANGELOG**：疊代期間不改 `CHANGELOG.md`，改在 `sop-video-grading/changelog.d/` 或 `sop-video-skill/changelog.d/` 新增自己分支的檔案（見其中的 `README.md`）。不改版本的修改也寫片段，下一個正式版本合併時一併移入。
- **實驗紀錄**：每輪寫成 `sop-video-grading/experiments/YYYY-MM-DD-<主題>.md`，不再往 `EXPERIMENTS.md` 後面加。需要老師決定的事項寫在 `sop-video-grading/DECISIONS.md`，狀態「待決定」（唯一的清單）。
- **標準決策**：老師、組長或使用者的決定寫成 `DECISIONS.md` 的一筆（原本、改成、理由、落實），編號依 criteria 組分開（`D-08-03`），只改自己那組的章節。依決定改 `criteria/`、`rubric.json` 或共用 `SKILL.md` 時，同一個 PR 把那一筆改成已落實並寫上版本；最新標準仍以 `criteria/` 與 `rubric.json` 為準。
- **評分紀錄**：資料夾依影片與版本分開，不會衝突。commit 時只加 `sop-video-grading/runs/<影片ID>/`。

### 合併之後

- Git 沒有衝突不代表規則沒有衝突：別人的 PR 合併後，rebase 並抽查自己步驟在之前已一致的影片上是否仍一致（`sop-iterate` 第 6 步的回歸）。
- 依合併順序，後合併的人負責解衝突、改版本與重跑。
- 要跑付費評分前，先用 `run_record.py` 查紀錄，並在步驟的 issue 留言登記要跑的影片，避免兩個人重複付費。
- 標準答案資料集維持由一位維護者寫入；人工核對 CSV 由負責該步驟的人處理。

## 文件同步

- 修改程式、API、資料格式、設定、環境變數、依賴、目錄結構、CI workflow 或操作流程時，必須在同一個分支同步更新受影響的文件，包括 `README.md`、`TESTING.md`、`sop-video-skill/SKILL.md`、`sop-video-skill/CHANGELOG.md` 等。
- 提交或開 PR 前，檢查 `README.md` 的功能說明、指令、設定表與目錄結構是否仍與程式一致；不一致就一併修正。
- 確認不需要更新文件時，在完成說明或 PR 描述中寫明原因。

## SOP 評分與切分

適用於修改 `sop-video-grading/`、`sop-video-skill/` 的規則、prompt、rubric，或使用者要求評估切分／評分結果時。流程寫在 skill 裡（Claude Code 會在需要時載入；其他 agent 直接讀檔）：

- 使用者只要求「跑」某支影片（例如「幫我跑 VID_0081」）：`.claude/skills/sop-run/SKILL.md`，不進入疊代流程。
- 疊代（參考答案、付費評分、比對、歸因、改規則、回歸、紀錄）與何時算穩定：`.claude/skills/sop-iterate/SKILL.md`。
- 規則穩定後的人工核對頁面與核對結果：`.claude/skills/sop-review-page/SKILL.md`。
- 步驟 10（10b）的判定與核對：`.claude/rules/step10.md`（處理 `sop-video-grading/`、`sop-video-skill/` 時自動載入）。

### 資料來源

- 人工標記表：根目錄的 `無菌抽藥技術_vial粉劑_影片標記表_已填.xlsx - SOP標記明細.csv`（檔名後面可能帶「 (6)」這類編號）。每次疊代先讀它，取得目標影片與步驟的判定、時間與說明。
- 標記表含學生姓名（在影片檔名裡），已被 `.gitignore` 忽略，不得提交。commit 訊息、PR、文件與 artifact 一律用影片 ID（例如 `VID_0083`），不寫姓名。
- 影格會拍到學生的臉：抽出的圖片只能放在 repo 之外的工作資料夾（例如 `vlm_data/`）或被忽略的 `sop-video-grading/review/`，不得 commit，也不得放進 PR 或 artifact。
- 標記表不一定正確（時間錯、漏標、判定與標準不符都出現過），只能當參考，不能直接當標準答案。
- 已知有問題的影片（影片檔本身的問題，系統因此判錯不必修改規則或程式；清單在 `eval_grading.py` 的 `UNUSABLE_VIDEOS`、`LAST_RECORDED_STEP`，說明在 issue #148）：**VID_0065 不使用**（03:00 起畫面轉 90 度），不要評分、疊代、驗證、算一致率或付費重跑；**VID_0016 只到步驟 22**（06:09.9 結束），步驟 23 之後不計入，找到完整原檔前不要付費重跑。之後發現不能用的影片也加在 `UNUSABLE_VIDEOS`。
- **影片分組（暫定，使用者 2026-11-11）**：調整組 30 支是 `eval_grading.py` 的 `TUNING_SET`，標記表裡其他影片是測試組。疊代只用調整組，測試組只在規則穩定後驗證一次，結果不拿來改規則。
- 標準答案資料集由人工另外維護（Google 試算表，連結不公開，不得寫進 repo、commit、PR 或 artifact；需要時向維護者索取）。Claude 不直接修改它，也不修改標記表；發現的更正列入人工核對清單，由人寫進資料集。
- 評分紀錄：`sop-video-grading/runs/`（見 README「評分紀錄」）。多位同事共用，跑之前先用 `python sop-video-grading/scripts/run_record.py` 查同一影片、同一版本是否已經評過；評過的直接用紀錄裡的 `grading.json` 比對，不要重跑。

## 測試與驗證

常用指令（完整說明見 `TESTING.md`）：

```bash
pytest tests/sop_skill tests/sop_grading tests/guardrails -q   # 不需要資料庫
python sop-video-grading/scripts/check_versions.py --base origin/main
pytest backend/tests -q   # 需要 PostgreSQL 測試庫（DATABASE_URL 結尾 _test）；Windows 在 Docker 容器內跑，見 TESTING.md
```

- 修改後依影響範圍執行測試，涵蓋修改功能及可能受影響的功能；不得只因修改功能的測試通過，就認定其他功能不受影響。
- 例外：SOP 疊代期間只改規則文字（`SKILL.md`、`criteria/`、`rubric.json` 的文字、`sop-video-skill/references/`）時，測試留到開 PR 前再跑；改到程式或資料格式時照上一條。
- 修改共用程式、API、資料格式、設定或依賴時，檢查使用它們的模組並擴大測試範圍；影響範圍不明時，執行完整測試。
- 跨模組流程變更時，執行相關整合測試，必要時驗證從影片上傳、處理到評分結果的完整流程。
- 僅修改文件或註解且不影響程式行為時，可只驗證內容與格式；若文件包含操作指令或設定範例，仍應確認其正確性。
- 完成時說明實際執行的測試及結果，並列出未驗證的部分；若因環境、依賴或外部服務無法執行測試，明確說明原因，不得宣稱測試通過。
