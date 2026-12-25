# 星光待辦

可愛貓咪風格、以「解任務拿積分」為核心的 Mobile-first PWA。介面為繁體中文，資料只存在這個瀏覽器的 localStorage，免登入。

預設主題是「星光黑貓」。冒險橘貓、糰子三花貓、麻糬布偶貓需在獎勵分頁用積分解鎖。

## 本機啟動

需要 Node.js 20 或更新版本。

```bash
cd star-cat-todo
npm install
npm run dev
```

開發伺服器預設在 `http://localhost:5173`。用手機同網段開啟時，把主機換成電腦的區網 IP。

正式建置與預覽：

```bash
npm run build
npm run preview
```

`npm run build` 會先做 TypeScript 檢查，再產出 `dist/`。`dist/manifest.webmanifest` 與 `dist/sw.js` 代表 PWA 已設定完成。

測試：

```bash
npm test
```

## 安裝到手機與離線

1. 用 Chrome 或 Safari 開啟已建置的網址（本機可用 `npm run preview`）。
2. iPhone：分享 → 加入主畫面。Android Chrome：選單 → 安裝應用程式／加到主畫面。
3. 第一次完整載入後，即可離線開啟。資料仍保存在該裝置的瀏覽器裡。

## 建議測試步驟

1. **localStorage**：新增一筆任務，重新整理頁面，確認任務、積分與主題都還在。開發者工具 Application → Local Storage 可看到鍵 `star-cat-todo:v1`。
2. **自訂分類**：在任務頁分類列尾端按「+ 新增分類」，輸入名稱並選顏色。確認篩選列、新增任務彈窗與分類分頁都看得到。刪除這個自訂分類後，原本的任務應回到「其他」。「其他」與預設分類沒有刪除按鈕。
3. **取消完成扣回積分**：完成「整理桌上發票」（+20⭐）。記下積分與 EXP，再按一次勾選取消完成，積分與 EXP 應回到完成前。
4. **解鎖並切換貓咪**：新增一筆自訂積分任務（例如 300），完成後到獎勵分頁解鎖「冒險橘貓」。確認角色、配色與稱號變成冒險家。再到成就分頁切回星光黑貓，稱號應回到魔法師。
5. **匯出與匯入**：成就分頁匯出 JSON，重設資料（需確認兩次），再匯入剛剛的檔案。匯入前會要求確認覆蓋。匯入錯誤檔案時應顯示格式錯誤，且不覆蓋現有資料。

## 換成自己的貓咪圖片

四隻貓咪的插圖已放在 `public/cats/`，路徑寫在 `src/config/characterAssets.ts`。若要換成自己的圖，覆蓋同名 PNG，或改那裡的相對路徑，例如 `./cats/star-idle.png`。路徑改回 `null` 時會使用內建 SVG。每個主題都有 `idle`（平常）與 `celebrate`（完成任務）兩個狀態。

## 資料

- 儲存鍵：`star-cat-todo:v1`
- 備份格式：`{ app: "star-cat-todo", version: 1, exportedAt, data }`
- 等級：從 Lv.1 開始，離開 Lv.N 需要 `N × 100` EXP。完成任務獲得的 EXP 等於該任務積分。
