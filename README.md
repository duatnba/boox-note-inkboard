# Boox Note InkBoard（南投縣埔里鎮電子紙儀表板）

為初代 **Onyx Boox Note (10.3" 1404×1872 / Android 6.0.1 / armeabi-v7a)** 打造的免費、超省電電子紙資訊儀表板與 KOReader 整合方案。

## 專案結構
- `renderer/generate_dashboard.py`：Python 產圖引擎，抓取 Open-Meteo 埔里天氣並計算台灣農曆／干支／24 節氣，輸出 `1404×1872` 點對點灰階 PNG。
- `.github/workflows/update-dashboard.yml`：GitHub Actions 每小時自動更新並發佈到 GitHub Pages（完全免費、不洗版 commit 紀錄）。
- `android-app/`：專為 **Android 6.0.1 (API 23)** 撰寫的極簡原生 App（內建現代根憑證解決舊系統 HTTPS 過期問題、支援定時刷新、夜間休眠、以及一鍵切換 KOReader）。

## 啟用 GitHub Actions 自動更新（3 步驟）
1. 在 GitHub 建立一個 **Public** Repository（例如 `boox-note-inkboard`）。
2. 將本專案 push 到 `main` 分支：
   ```powershell
   git init
   git branch -M main
   git add .
   git commit -m "Initial Boox Note InkBoard"
   git remote add origin https://github.com/<你的帳號>/boox-note-inkboard.git
   git push -u origin main
   ```
3. 到 GitHub Repo 頁面 → **Settings → Pages → Build and deployment → Source** 選擇 **GitHub Actions**。
4. 稍候約 1 分鐘，你的儀表板就會發佈在：
   - 預覽網頁：`https://<你的帳號>.github.io/boox-note-inkboard/`
   - 圖片網址：`https://<你的帳號>.github.io/boox-note-inkboard/dashboard.png`
   - 設定檔網址：`https://<你的帳號>.github.io/boox-note-inkboard/manifest.json`
5. 在 Boox Note 上的 **InkBoard** App 輕觸畫面 → 點「**設定**」→ 填入 `https://<你的帳號>.github.io/boox-note-inkboard` 即可每小時自動同步！
