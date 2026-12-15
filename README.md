# 月底會不會破產？大學生超支風險模擬器

用自己的記帳資料，預測這個月會不會超過預算，並依消費習慣產生省錢策略。
模型：保險精算的集體風險模型（frequency–severity）＋ 蒙地卡羅模擬（numpy、pandas），網頁：Streamlit。

## 本機執行
```bash
pip install -r requirements.txt
streamlit run app.py
```

## 部署到 Streamlit Community Cloud
1. 在 GitHub 建一個新的 repository（Public），把這個資料夾的檔案上傳上去（`web/` 可以不用傳）。
2. 到 https://share.streamlit.io 用 GitHub 登入，按「Create app」。
3. 選剛剛的 repository、branch 選 `main`、Main file path 填 `app.py`，按 Deploy。
4. 等幾分鐘，得到 `https://xxxx.streamlit.app` 的公開網址。

## 檔案
| 檔案 | 用途 |
|---|---|
| `app.py` | 網頁畫面 |
| `model.py` | 模型：模擬、回測、省錢策略 |
| `importer.py` | 智慧匯入 CSV／Excel／貼上的資料 |
| `data.csv` | 範例資料（只有日期、金額、分類） |
| `pig.svg`、`pig.css` | 存錢筒小豬圖 |
| `web/` | 舊版（JavaScript，claude.ai artifact） |
