# bloom-coords

從 Pikmin Bloom 明信片截圖找出地點名稱和座標的命令列工具，給本機的 Hermes 助理呼叫。
跟網頁版 Bloom Pin 是分開的獨立 Python 專案（用 uv 管理），不會被打包進 GitHub Pages。

流程：

1. **讀圖**：把明信片（和選填的地圖截圖）縮到長邊 1600px，送給本機的 OpenAI 相容視覺模型。
   整張、說明框裁切、標題放大、第二溫度各讀一次；地圖截圖分開讀出路名／地名／水體。
   有 `examples.jsonl` 時會塞幾筆相似的已確認案例當 few-shot。模型只回 JSON。
2. **本機地標庫**：用讀到的名稱模糊比對 `landmarks.jsonl`，命中就直接當候選並大幅加分。
3. **組查詢字串**：原名、英文名、候選人名、當地語言類型字、地區／地圖地名組合，最多 12 個。
4. **查座標**：Nominatim＋Photon（可用讀圖國家限制範圍）＋ Wikidata；全部走 `cache.sqlite`。
5. **評分**：名稱、類型、國家、地區、地圖距離、地圖標籤 Overpass 交叉驗證、地形、來源一致、
   地標庫、回報範例；Wikipedia geosearch 命中再小幅加分。以 2 公里分群排名。
6. **輸出與存檔**：主答案、兩個備選、信心和理由；截圖存到 `images\`；`feedback` 同時更新
   `examples.jsonl` 和 `landmarks.jsonl`。

所有執行時產生的資料（截圖、回報、紀錄、快取）都放在 **repo 外面** 你指定的資料夾，
不會進 git，也不會出現在 GitHub 上。

## 在 Windows 上安裝

需要：Windows 10/11、[uv](https://docs.astral.sh/uv/)、一個本機的 OpenAI 相容視覺模型伺服器。
Python 不用另外裝，uv 會自動下載（需要 3.11 以上）。

在 PowerShell 執行：

```powershell
# 1. 安裝 uv（擇一）
winget install --id=astral-sh.uv -e
# 或
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# 裝完請重開 PowerShell，確認：
uv --version

# 2. 取得程式碼（已經 clone 過就 git pull）
git clone https://github.com/evancho/pikmin-bloom-coords.git
cd pikmin-bloom-coords\engine

# 3. 建立虛擬環境、安裝套件
uv sync

# 4. 跑測試（全部離線，不用模型也不用網路，也不會寫到你的資料夾）
uv run pytest

# 5. 設定資料夾（見下一節，這裡用環境變數；設完要重開 PowerShell）
setx BLOOM_DATA_DIR "D:\OneDrive\bloom-coords"

# 6. 跑評估：只用手抄 OCR 的案例（不用視覺模型，要網路查座標）
uv run bloom-coords eval --dir tests\fixtures\ocr-cases

# 7. 跑評估：完整截圖（要先開好視覺模型伺服器，見後面）
uv run bloom-coords eval --dir tests\fixtures
```

## 設定資料夾

`run`、`feedback`、`eval` 都需要一個資料夾。讀取順序（前面的優先）：

1. 命令列參數 `--data-dir`
2. 環境變數 `BLOOM_DATA_DIR`
3. `engine\config.local.toml` 裡的 `data_dir`

三種都沒設時，指令會直接報錯並說明怎麼設定，**不會**偷偷寫回 repo 裡；
指定的資料夾在 repo 裡面也會被拒絕。資料夾不存在時會自動建立，路徑可以有中文和空格。

**方法一：命令列參數**（每次都要帶）

```powershell
uv run bloom-coords run --data-dir "D:\OneDrive\bloom-coords" --image "C:\截圖\postcard.png"
```

**方法二：環境變數**（設一次，之後新開的視窗都有效；Hermes 也會繼承）

```powershell
setx BLOOM_DATA_DIR "D:\OneDrive\bloom-coords"
# 只想在目前視窗試用：
$env:BLOOM_DATA_DIR = "D:\OneDrive\bloom-coords"
```

**方法三：設定檔**（`config.local.toml` 已在 `.gitignore`，不會被 commit）

```powershell
copy config.local.example.toml config.local.toml
notepad config.local.toml
```

把 `data_dir` 改成：

```toml
data_dir = 'D:\OneDrive\bloom-coords'
```

Windows 路徑請用**單引號**（裡面的 `\` 不用跳脫），或把 `\` 改成 `/`。用雙引號時 `\O` 這類寫法是
TOML 格式錯誤，程式會提醒你改用單引號。`config.local.toml` 也可以覆蓋 `config.toml` 的其他設定，
例如 `[vision]` 的 `model`。

### 和別人共用資料夾

建議資料夾放在你自己的 OneDrive（例如 `D:\OneDrive\bloom-coords`），再從 OneDrive 網頁對資料夾按
「分享」→ 指定對方、權限選「可以編輯」。對方那邊照下一節加捷徑就能看到同一批截圖和回報。

### 別人分享的 OneDrive 資料夾

`--data-dir` 要給電腦上的路徑，不能給 `https://1drv.ms/...` 這類分享連結（會直接報錯）。
別人分享給你的資料夾，先在 OneDrive 網頁按「新增捷徑到我的檔案」，電腦上的 OneDrive 資料夾
就會出現它，再用那個路徑，例如 `D:\OneDrive\<捷徑名稱>\bloom-coords`。

對方要給你「可以編輯」的權限才寫得進去。只有檢視權限時，電腦上寫檔看起來成功，
但 OneDrive 會顯示同步錯誤、網頁上看不到新檔案。可以這樣確認：

```powershell
uv run bloom-coords eval --dir tests\fixtures\ocr-cases
# 然後到 OneDrive 網頁看資料夾裡有沒有出現 cache.sqlite，工作列的 OneDrive 圖示沒有紅色叉叉
```

### 資料夾裡有什麼

| 路徑 | 內容 |
| --- | --- |
| `images\` | 每次 `run` 自動複製的截圖，用地標命名（規則見下一節） |
| `examples.jsonl` | `feedback` 回報的正確答案；之後名稱相近或同一區的明信片會加分，也會挑幾筆當視覺模型 few-shot |
| `landmarks.jsonl` | 本機地標庫（名稱、別名、原文名、國家、座標）；`run` 時模糊比對命中就大幅加分 |
| `runs\<run_id>.json` | 每次執行的完整結果（含存檔路徑和除錯用的分群資訊），`feedback` 靠它找回那次結果 |
| `cache.sqlite` | Nominatim／Photon／Wikidata／Wikipedia／Overpass 回應快取（30 天），刪掉也沒關係，只是下次會比較慢 |
| `eval\` | `eval --save-report` 留下的命中率報表（`latest.json` 與帶時間戳的副本） |

### OneDrive 注意事項

資料夾放在 OneDrive 裡沒問題，程式有針對同步做處理：

- `cache.sqlite` 開啟 WAL 模式並設定 busy timeout（5 秒）。被同步程式鎖住時會先重試，還是不行就
  這次略過快取直接查，指令照常完成，原因寫在輸出 JSON 的 `warnings`。
- `examples.jsonl`、`runs\` 和截圖都先寫到同資料夾的暫存檔（`.xxx.tmp`），寫完才改名，
  OneDrive 不會同步到半截的檔案。
- 改名遇到檔案被鎖住會重試幾次；最後還是失敗就保留原檔名，寫進 `warnings`，不會讓整個指令失敗。

## 截圖命名規則

`run` 預設會把截圖**複製**（不是移動，原始檔案不會被修改）到 `images\`，保留原本的副檔名和畫質：

| 情況 | 檔名 |
| --- | --- |
| 一般 | `Kvaløy kirke_明信片.png`、`Kvaløy kirke_地圖.jpg` |
| 同名檔案已存在 | `Kvaløy kirke_明信片_2.png`、`_3`…（絕對不會覆蓋舊檔） |
| 結果不確定（`uncertain`） | `未確定_Kvaløy kirke_明信片.png` |
| 完全查不到地點 | 用讀到的名稱：`未確定_Kaldfjord Church_明信片.png` |
| 連名稱都沒讀到 | `未辨識_20261206-213005_明信片.png` |

- 地標名稱用 `best.name` 的原文，保留 ø、å、中文、日文等字母。
- 移除 Windows 不允許的字元 `\ / : * ? " < > |`，去掉頭尾空白和句點，
  避開 `CON`、`PRN`、`AUX`、`NUL`、`COM1`～`COM9`、`LPT1`～`LPT9` 等保留名稱（會加上 `_`），名稱最長 80 個字元。
- 不想存圖時加 `--no-save-image`。存好的路徑記在輸出 JSON 的 `saved_images`，也寫進 `runs\<run_id>.json`。

`feedback` 會自動改檔名（一樣遵守上面的規則和流水號）：

- `--correct`：去掉「未確定_」前綴。
- 有給 `--name`：改成新的地標名稱。
- 只給 `--lat --lon`：用 Nominatim 反查座標的地名（優先找 50 公尺內有名稱的景點，
  沒有就用「道路, 村鎮」），再用它改名；反查失敗就保留原檔名，只去掉「未確定_」。

## 視覺模型伺服器

任何支援 `/v1/chat/completions` 圖片輸入（`image_url` data URL）的 OpenAI 相容伺服器都可以，例如：

| 伺服器 | 預設網址 | 備註 |
| --- | --- | --- |
| llama.cpp `llama-server` | `http://127.0.0.1:8080/v1` | 本工具的預設值；視覺模型要加 `--mmproj` |
| LM Studio | `http://127.0.0.1:1234/v1` | 設 `BLOOM_LLM_BASE_URL` |
| Ollama | `http://127.0.0.1:11434/v1` | 設 `BLOOM_LLM_BASE_URL` |

模型要選支援看圖的（例如 Qwen2.5-VL、Qwen3-VL、Gemma 3 這類），而且要能讀多國文字。
沒有設定 `BLOOM_LLM_MODEL` 時，會用 `/v1/models` 回傳的第一個模型。

### 連線方式（代理、HTTP 502）

連視覺模型的請求有幾點跟一般 Python 程式不一樣：

- **不走代理**：httpx 預設會讀 `HTTP_PROXY`／`HTTPS_PROXY`，沒設的話在 Windows 上還會讀
  「設定 → 網路 → Proxy」的系統代理（Clash、v2rayN 之類開了「系統代理」就會寫進去），
  而且不管代理的例外清單，連 `127.0.0.1` 也送進代理，代理連不到就回 **HTTP 502**。
  curl 不讀系統代理，所以直接用 curl 會成功。現在引擎連視覺模型一律不走代理（`trust_env=False`），
  查 Nominatim／Photon／Overpass 還是照系統代理走，不受影響。
- **不重用連線**：每個請求都開新連線並送 `Connection: close`，避免 llama-server 關掉閒置連線後，
  下一個請求剛好用到斷掉的連線而失敗。
- **重試**：遇到 HTTP 502、503（例如模型還在載入）、504，或連線被拒、中途斷線，關掉舊連線後重試 3 次，
  間隔 1、2、4 秒；可在 `config.toml` 的 `[vision]` 用 `retries`、`retry_backoff_s` 調整。
  其他錯誤（例如 500）不重試。
- **錯誤訊息**：失敗時 `warnings`（兩次讀圖有一次失敗）或錯誤 JSON（全部失敗）會寫出
  HTTP 狀態碼、回應內容前 300 字、伺服器的 `Server` 標頭、實際用的 `base_url` 和試了幾次，
  看得出是代理回的還是 llama-server 回的。

連不上、或想確認有沒有被代理擋住，先跑 `doctor`（見下面「指令」）。

### 讀圖怎麼提高準確率

每次明信片最多會讀四次（都能關）：

1. 整張圖（溫度 `temperature`，預設 0）
2. 紫色說明框裁切（`caption_crop_second_pass`）
3. 同一張圖再用第二個溫度讀一次（`double_read`、`second_temperature`，預設 0.7）
4. 自動裁出標題文字區、放大 2 倍再讀（`title_zoom_pass`、`title_zoom`）

模型要回：地標原文名、英文名、文字系統／語言、國家／城市、景觀類型，每項附信心分數，
並至少給 3 個 `candidates`。兩次以上都出現的名稱會加分。若資料夾裡有 `examples.jsonl`，
會挑 3～5 筆相似的已確認案例塞進 prompt（`[learning].fewshot`）。

## 環境變數

除了 `BLOOM_DATA_DIR`（沒設時改用 `--data-dir` 或 `config.local.toml`）以外都是選填，沒設就用 `config.toml` 的值。

| 變數 | 預設 | 說明 |
| --- | --- | --- |
| `BLOOM_DATA_DIR` | （無） | 資料夾：截圖、回報、紀錄、快取，必須在 repo 外面 |
| `BLOOM_LLM_BASE_URL` | `http://127.0.0.1:8080/v1` | 視覺模型伺服器網址（要含 `/v1`） |
| `BLOOM_LLM_MODEL` | `/v1/models` 的第一個 | 模型 id |
| `BLOOM_LLM_API_KEY` | （空） | 伺服器有要求才填；不會寫進任何紀錄檔 |
| `BLOOM_LLM_TIMEOUT` | `180` | 單次模型請求的逾時秒數 |
| `BLOOM_TERRAIN` | 開 | 設 `0`／`off` 關掉 Overpass 地形檢查（等同 `--no-terrain`） |
| `BLOOM_USER_AGENT` | `bloom-coords/0.1 (personal use)` | 查 Nominatim／Overpass 時送出的 User-Agent |
| `BLOOM_NOMINATIM_URL` | `https://nominatim.openstreetmap.org` | 想用自架 Nominatim 時改 |
| `BLOOM_PHOTON_URL` | `https://photon.komoot.io` | 想用自架 Photon 時改 |
| `BLOOM_OVERPASS_URL` | `https://overpass-api.de/api/interpreter` | Overpass 伺服器 |
| `BLOOM_HOME` | `engine` 資料夾 | `config.toml`、`config.local.toml` 所在位置 |
| `BLOOM_CONFIG` | `<BLOOM_HOME>\config.toml` | 指定另一份主設定檔 |

PowerShell 設定方式：

```powershell
# 只對目前視窗有效
$env:BLOOM_LLM_BASE_URL = "http://127.0.0.1:1234/v1"
$env:BLOOM_LLM_MODEL = "qwen2.5-vl-7b-instruct"

# 永久設定（之後新開的視窗才會生效）
setx BLOOM_LLM_BASE_URL "http://127.0.0.1:1234/v1"
```

## 指令

都在 `engine` 資料夾裡用 `uv run` 執行；`run`、`feedback`、`eval` 都可以加 `--data-dir`。

### run：找一張明信片的座標

```powershell
uv run bloom-coords run --image C:\截圖\postcard.jpg
uv run bloom-coords run --image C:\截圖\postcard.jpg --map C:\截圖\map.jpg
uv run bloom-coords run --image C:\截圖\postcard.jpg --map C:\截圖\map.jpg --json
```

- `--map`：地圖截圖，選填，但有給準很多（地圖上的地名可以分辨同名地點）。
- `--json`：把完整結果以 JSON 印到標準輸出（給程式讀）；沒加就印人看的摘要。
- `--no-save-image`：不要把截圖複製到 `images\`。
- `--no-terrain`：不查 Overpass 地形。公用 Overpass 伺服器有時很慢（每群最多等 30 秒），急的時候可以關掉。

### feedback：回報正確答案

```powershell
# 主答案是對的（去掉檔名的「未確定_」）
uv run bloom-coords feedback --run-id 20261206-135027-ffab9f --correct

# 主答案錯了，給正確座標和名稱（截圖改成新名稱）
uv run bloom-coords feedback --run-id 20261206-135027-ffab9f --lat 69.6806 --lon 18.7442 --name "Kvaløy kirke"

# 只給座標（反查地名後改檔名）
uv run bloom-coords feedback --run-id 20261206-135027-ffab9f --lat 69.6806 --lon 18.7442
```

寫進資料夾的 `examples.jsonl`（同一個 run_id 再回報會覆蓋），同時更新 `runs\<run_id>.json` 裡的
截圖路徑。加 `--json` 會輸出 `example`、`saved_images`、`renamed`（改了哪些檔名）和 `warnings`。

### eval：跑整個資料夾、算命中率

```powershell
uv run bloom-coords eval --dir tests\fixtures
uv run bloom-coords eval --dir tests\fixtures --json --save-report
uv run bloom-coords eval --dir tests\fixtures --baseline D:\OneDrive\bloom-coords\eval\latest.json
```

- 命中率分兩種：主答案離正確座標 **1 公里內**、**10 公里內**。
- 每題列出前 3 名（名稱、距離、信心）。
- `--save-report`：把報表存到資料夾的 `eval\latest.json`（另存一份帶時間戳）。
- `--baseline`：和上一版 JSON 比較，顯示 Δ hits、新命中／新失手；沒給時若資料夾裡有
  `eval\latest.json` 會自動拿來比。
- 測試集請放 OCR 手抄案例（`tests\fixtures\ocr-cases`）和已確認的案例（可把
  `examples.jsonl`／`landmarks.jsonl` 對應的 JSON 放進評估資料夾）。
- `eval` 會用資料夾裡的快取，但不會把測試圖片存進 `images\`。

### doctor：檢查視覺模型連線

```powershell
uv run bloom-coords doctor
uv run bloom-coords doctor --image C:\截圖\postcard.jpg
uv run bloom-coords doctor --json
```

不需要資料夾，也不會寫任何檔案。會印出：

1. 系統代理設定，以及預設的 httpx 會不會把送到視覺模型的請求送進代理。
2. 有代理時，先用預設 httpx（會走代理）打一次 `GET /v1/models` 當對照。
3. 用引擎的連線方式（不走代理）打 `GET /v1/models`，列出模型。
4. 送一張圖到 `POST /v1/chat/completions`：預設是內建的「Tashiro Island」文字測試圖，
   會檢查模型有沒有讀對；用 `--image` 改送你的明信片。

每一步都列出 HTTP 狀態碼、耗時、試了幾次，失敗時附回應內容，最後一行是結論。
全部成功結束碼是 `0`，否則是 `1`。範例（系統代理擋住本機的情況）：

```text
視覺模型：http://127.0.0.1:8080/v1
系統代理：http=http://127.0.0.1:7890、https=http://127.0.0.1:7890
預設 httpx 會把本機模型的請求送進代理：http://127.0.0.1:7890
引擎連線：不走代理、不重用連線、502/503/504 或斷線重試 3 次（間隔 1、2、4 秒）
✗ 對照：預設 httpx GET http://127.0.0.1:8080/v1/models：HTTP 502，35 ms
✓ 引擎 GET http://127.0.0.1:8080/v1/models：HTTP 200，4 ms
    模型：qwen2.5-vl-7b-instruct
✓ 引擎 POST http://127.0.0.1:8080/v1/chat/completions：HTTP 200，1980 ms
    讀到：Tashiro Island（正確）
結論：系統代理（http://127.0.0.1:7890）會攔截送到本機模型的請求，預設 httpx 經過它得到 HTTP 502；引擎已經改成不走代理，連線正常。
```

## Hermes 怎麼呼叫

讓 Hermes 執行下面這行指令，讀標準輸出的 JSON 就好。用 `--project` 指到 engine 資料夾，
這樣不用先 `cd`，圖片路徑請給絕對路徑。資料夾可以用 `--data-dir` 帶：

```powershell
uv run --project C:\path\to\pikmin-bloom-coords\engine bloom-coords run --data-dir "D:\資料\bloom-coords" --image "C:\path\to\postcard.jpg" --map "C:\path\to\map.jpg" --json
```

或是已經用 `setx BLOOM_DATA_DIR ...` 設好環境變數（Hermes 要重開才會讀到），就不用帶：

```powershell
uv run --project C:\path\to\pikmin-bloom-coords\engine bloom-coords run --image "C:\path\to\postcard.jpg" --json
```

- 標準輸出固定是 UTF-8 的 JSON（地名裡的 ø、日文等不會變亂碼）。
- 結束碼 `0`：成功，JSON 就是結果；`saved_images` 是存好的截圖路徑，`warnings` 是非致命的問題
  （例如快取被鎖住、改名失敗、兩次讀圖有一次失敗）。
- 結束碼 `2`：失敗（沒設定資料夾、找不到檔案、連不到視覺模型等），JSON 是 `{"error": "原因"}`；
  視覺模型失敗時還會多一個 `vision`，內容是最後一次請求的 `base_url`、`url`、`status_code`、
  `body`（回應前 300 字）、`server`、`error`、`attempts`、`elapsed_ms`、`trust_env`。
- `uncertain` 為 `true` 時（信心低於 0.6），建議 Hermes 把主答案和備選一起給使用者確認，
  確認後再呼叫 `feedback`，截圖會改成正確的名稱，下次同區的明信片也會更準。
- 第一次查某個地點要打網路 API（Nominatim 每秒限 1 次，加上 Overpass），通常十幾秒到一兩分鐘；
  同樣的查詢 30 天內走快取，幾乎是立即回應。

用 Python 呼叫的例子（用環境變數指定資料夾）：

```python
import json
import os
import subprocess

ENGINE = r"C:\path\to\pikmin-bloom-coords\engine"
IMAGE = r"C:\path\to\postcard.jpg"
env = {**os.environ, "BLOOM_DATA_DIR": r"D:\資料\bloom-coords"}

cmd = ["uv", "run", "--project", ENGINE, "bloom-coords", "run", "--image", IMAGE, "--json"]
proc = subprocess.run(cmd, capture_output=True, encoding="utf-8", env=env)
result = json.loads(proc.stdout)
if proc.returncode != 0:
    print("失敗：", result["error"])
else:
    best = result["best"]
    print(best["name"], best["lat"], best["lon"], best["maps_url"])
    print("截圖存在：", result["saved_images"].get("postcard"))
```

## 範例輸出

`uv run bloom-coords run --image tests\fixtures\postcard-kaldfjord.jpg --map tests\fixtures\map-kaldfjord.jpg --json`
（明信片上只寫「Kaldfjord Church」，光查這個名字會先跑出英國根西島的 Church Lane；正確答案是挪威的 Kvaløy kirke）：

```json
{
  "run_id": "20261206-135027-ffab9f",
  "ocr": {
    "reads": [
      {
        "name_raw": "Kaldfjord Church",
        "place_type": "church",
        "locality_hints": ["Kvaløya"],
        "country_guess": "Norway",
        "language_guess": "en",
        "map_labels": [],
        "terrain": [],
        "confidence": 0.92
      },
      "…（第二次讀圖，欄位相同）"
    ],
    "map": {
      "name_raw": "Kaldfjord",
      "map_labels": ["Kaldfjord"],
      "terrain": ["coastline", "fjord"],
      "country_guess": "Norway",
      "confidence": 0.8
    },
    "names_agree": true,
    "name_variants": ["Kaldfjord Church"],
    "read_confidence": 0.9,
    "source": "llm"
  },
  "queries": [
    "Kaldfjord Church", "Kaldfjord kirke", "Kaldfjord Church Kvaløya",
    "Kaldfjord, Kvaløya", "Kaldfjord kirke Kvaløya", "Kaldfjord", "Kvaløya"
  ],
  "best": {
    "name": "Kvaløy kirke",
    "country": "Norge",
    "lat": 69.68059,
    "lon": 18.74418,
    "maps_url": "https://www.google.com/maps?q=69.68059,18.74418",
    "confidence": 0.897,
    "reasons": [
      "名稱相似度 0.77（Kvaløy kirke）",
      "類型相符：amenity=place_of_worship（預期 church）",
      "國家相符：NO",
      "地址含明信片地區：Kvaløya",
      "離地圖地名「Kaldfjord」0.5 公里",
      "2 公里內有海岸線（地形吻合）",
      "8 個來源／查詢字串的結果落在 2 公里內"
    ]
  },
  "alternatives": [
    {
      "name": "Kvaløya",
      "country": "Norge",
      "lat": 69.70215,
      "lon": 18.80143,
      "maps_url": "https://www.google.com/maps?q=69.70215,18.80143",
      "confidence": 0.497,
      "reasons": ["名稱相似度 0.31（Kvaløya）", "類型不符：place=island（預期 church）", "…"]
    },
    {
      "name": "Kvaløya",
      "country": "Norge",
      "lat": 60.13325,
      "lon": 5.0961,
      "maps_url": "https://www.google.com/maps?q=60.13325,5.09610",
      "confidence": 0.474,
      "reasons": ["…", "離地圖地名「Kaldfjord」258.0 公里", "…"]
    }
  ],
  "uncertain": false,
  "uncertain_reason": null,
  "saved_images": {
    "postcard": "D:\\資料\\bloom-coords\\images\\Kvaløy kirke_明信片.jpg",
    "map": "D:\\資料\\bloom-coords\\images\\Kvaløy kirke_地圖.jpg"
  },
  "warnings": []
}
```

（`input`、`created_at` 欄位和部分理由在這裡省略。）不加 `--json` 時印的是摘要：

```text
run_id：20261206-135027-ffab9f
讀到的名稱：Kaldfjord Church（兩次一致，把握度 0.90）
主答案：Kvaløy kirke（Norge）69.68059, 18.74418  信心 0.90
  https://www.google.com/maps?q=69.68059,18.74418
  - 名稱相似度 0.77（Kvaløy kirke）
  - …
備選 1：Kvaløya（Norge）69.70215, 18.80143  信心 0.50
備選 2：Kvaløya（Norge）60.13325, 5.09610  信心 0.47
截圖已存：D:\資料\bloom-coords\images\Kvaløy kirke_明信片.jpg
截圖已存：D:\資料\bloom-coords\images\Kvaløy kirke_地圖.jpg
```

## 設定檔 `config.toml`

權重、門檻、API 網址都在這裡，改完不用重裝（只想在自己電腦上改的，寫在 `config.local.toml`）。主要幾項：

- `[weights]`：各項評分的權重。加權平均時，不適用的項目會自動略過，不會拉低分數。

  | 權重 | 預設 | 何時有分數 |
  | --- | --- | --- |
  | `name` | 0.25 | 名稱相似度 |
  | `type` | 0.10 | OSM／Wikidata 類型是否符合明信片類型 |
  | `country` | 0.10 | 國家是否符合讀圖猜測 |
  | `locality` | 0.20 | 地址是否含明信片／地圖讀到的地區 |
  | `map` | 0.15 | 離地圖截圖上的地名多近 |
  | `map_names` | 0.15 | 地圖標籤在候選 2 公里內 OSM 命中比例（沒有 `--map` 時略過） |
  | `terrain` | 0.05 | Overpass 地形（可關） |
  | `agreement` | 0.15 | 2 公里內有幾個來源／查詢字串的結果 |
  | `examples` | 0.10 | `examples.jsonl` 有相近地名或同一區時的**額外加分**（加在平均之後） |
  | `landmark` | 0.35 | 命中本機地標庫時的特徵（沒命中時略過，不會拉低其他項） |

- `[scoring]`：分群半徑（2 公里）、兩次讀圖不一致時的信心折扣、`uncertain_threshold`（0.6）等。
- `[geocode]`：Nominatim／Photon 網址、User-Agent、每秒請求上限、查詢數上限、
  `country_filter`（用讀圖國家限制搜尋範圍）、快取天數與鎖住時的重試。
- `[wiki]`：要不要查 Wikidata（`wbsearchentities` + 座標 P625）和 Wikipedia geosearch、
  速率限制。地標類（教堂、橋、湖…）優先於聚落。
- `[mapcheck]`：用地圖截圖的路名／地名／水體，查候選附近 OSM 有沒有同名。
- `[learning]`：地標庫模糊比對門檻、few-shot 筆數。
- `[terrain]`：要不要查 Overpass、搜尋半徑、只查前幾群、逾時。
- `[vision]`：模型網址、模型 id、縮圖長邊、逾時、重試、雙溫度、標題放大讀圖。

信心分數 = 評分總分 × 讀圖把握度修正 × 與第二名的差距修正，範圍 0–1。

## 測試資料格式

`tests/fixtures/` 裡每張圖配一個同名 `.json`（這些是 repo 原本公開的範例截圖，不是個人資料）：

```json
{"name": "Kvaløy kirke", "lat": 69.6806, "lon": 18.7442, "map": "map-kaldfjord.jpg"}
```

- `name`、`lat`、`lon`：正確答案。`map`：選填，同資料夾的地圖截圖檔名。
- 沒有圖片、只想測座標查詢時，可以在 JSON 裡放 `ocr` 欄位（手抄的讀圖結果，格式同上面範例的
  `reads`／`map`），例如 `kaldfjord-ocr.json` 和 `ocr-cases/` 裡的檔案。這類案例不需要視覺模型。
- `uv run pytest` 完全離線：視覺模型用假回應，Nominatim／Photon 用 `tests/fixtures/http/`、
  `tests/fixtures/ocr-cases/http/` 裡錄好的回應重播。測試一律用 pytest 的暫存資料夾，
  不會讀你的 `config.local.toml`／`BLOOM_DATA_DIR`，也不會寫進 repo（測試結束時會檢查）。
  要更新錄音：

```powershell
uv run python scripts\record_http.py tests\fixtures\kaldfjord-ocr.json
```

## 已知限制

- 實際準確度取決於本機視覺模型讀字幕的能力；測試只用假模型和手抄 OCR 驗證過查詢與評分。
- 中文介面的明信片有時只顯示譯名（例如波蘭的 Bielice 顯示成中文音譯）。程式內建少量譯名對照表，
  不在表裡又沒讀到原文時，正確答案可能排第二，結果會標成 `uncertain`。
- 只給座標的 `feedback` 反查到的是座標附近的地名，不一定是明信片上的名稱；在意名稱時請加 `--name`。
- Nominatim 公用服務只適合個人少量使用（每秒 1 次）；大量使用請自架或換服務。
- 公用 Overpass 伺服器常常很慢或回 502，這時地形分數會略過，不影響其他評分。
