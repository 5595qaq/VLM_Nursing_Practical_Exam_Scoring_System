---
name: sop-review-page
description: SOP 規則穩定後產生人工核對頁面（review_page.py），並讀取使用者匯出的核對結果 CSV 決定下一輪。疊代流程判定穩定後，或使用者交回核對結果時使用。
---

# 人工核對

規則來源：AGENTS.md「SOP 評分與切分」。

規則穩定後，用 `sop-video-grading/scripts/review_page.py` 產生人工核對頁面交給使用者（用法見 README「人工核對頁面」），至少包含：

- 參考答案與標記表或標準答案資料集不一致的步驟：寫成 `--items` 的 step 建議，`why` 要有判定理由與 mm:ss 時間點（頁面會變成可點的跳轉）。
- 這次新增或修改的標準，以及修改前後的文字：寫成 `--items` 的 standard 項目。

`--items` 的 JSON 放在被忽略的 `sop-video-grading/review/`，不寫學生姓名。使用者匯出的結果 CSV（決定為同意建議／同意標記表／改判／待老師確認）是下一輪的依據：讀完後依決定修改規則或列入待老師確認，不要自己推翻使用者的決定。

使用者確認的標準寫進 `rubric.json` 與 `changelog.d/` 片段；需要老師決定的寫進 `DECISIONS.md`（狀態「待決定」），並在下次 SOP 評分工作開始時提醒使用者。未經人工核對的參考答案與標準，在文件中都要標明是暫定。
