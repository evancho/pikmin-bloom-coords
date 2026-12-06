# bloom-coords

從 Pikmin Bloom 明信片截圖找出地點名稱和座標的命令列工具，給本機的 Hermes 助理呼叫。
跟網頁版 Bloom Pin 是分開的獨立 Python 專案（用 uv 管理），不會被打包進 GitHub Pages。

流程：

1. **讀圖**：把明信片（和選填的地圖截圖）縮到長邊 1600px，送給本機的 OpenAI 相容視覺模型。
   明信片用兩種不同的提示各讀一次（第二次只看紫色字幕卡的裁切），原樣抄下地名，保留 ø å æ ü é 等字母、不翻譯；
   地圖截圖讀出上面的地名標籤和地形。模型只回 JSON，用 pydantic 驗證，格式錯會再要求一次。
2. **組查詢字串**：原名、去掉類型字的名稱、當地語言的類型字（例如 church → 挪威文 kirke）、
   加上明信片地區和地圖地名的組合，去重後最多 12 個。
3. **查座標**：Nominatim（每秒最多 1 次）＋ Photon，每個查詢取前 5 筆，結果存在 SQLite 快取 30 天。
4. **評分**：名稱相似度、OSM 類型、國家、明信片地區、離地圖地名的距離、地形（Overpass 查 2 公里內海岸線等）、
   幾個來源落在 2 公里內，加權後以 2 公里分群排名；`data/examples.jsonl` 裡回報過的正確答案會加分。
5. **輸出**：主答案、兩個備選、信心分數和理由；每次執行都存一份到 `data/runs/<run_id>.json`。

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

# 4. 跑測試（全部離線，不用模型也不用網路）
uv run pytest

# 5. 跑評估：只用手抄 OCR 的案例（不用視覺模型，要網路查座標）
uv run bloom-coords eval --dir tests\fixtures\ocr-cases

# 6. 跑評估：完整截圖（要先開好視覺模型伺服器，見下一節）
uv run bloom-coords eval --dir tests\fixtures
```

### 視覺模型伺服器

任何支援 `/v1/chat/completions` 圖片輸入（`image_url` data URL）的 OpenAI 相容伺服器都可以，例如：

| 伺服器 | 預設網址 | 備註 |
| --- | --- | --- |
| llama.cpp `llama-server` | `http://127.0.0.1:8080/v1` | 本工具的預設值；視覺模型要加 `--mmproj` |
| LM Studio | `http://127.0.0.1:1234/v1` | 設 `BLOOM_LLM_BASE_URL` |
| Ollama | `http://127.0.0.1:11434/v1` | 設 `BLOOM_LLM_BASE_URL` |

模型要選支援看圖的（例如 Qwen2.5-VL、Qwen3-VL、Gemma 3 這類），而且要能讀多國文字。
沒有設定 `BLOOM_LLM_MODEL` 時，會用 `/v1/models` 回傳的第一個模型。

## 環境變數

都是選填，沒設就用 `config.toml` 的值。

| 變數 | 預設 | 說明 |
| --- | --- | --- |
| `BLOOM_LLM_BASE_URL` | `http://127.0.0.1:8080/v1` | 視覺模型伺服器網址（要含 `/v1`） |
| `BLOOM_LLM_MODEL` | `/v1/models` 的第一個 | 模型 id |
| `BLOOM_LLM_API_KEY` | （空） | 伺服器有要求才填；不會寫進任何紀錄檔 |
| `BLOOM_LLM_TIMEOUT` | `180` | 單次模型請求的逾時秒數 |
| `BLOOM_TERRAIN` | 開 | 設 `0`／`off` 關掉 Overpass 地形檢查（等同 `--no-terrain`） |
| `BLOOM_USER_AGENT` | `bloom-coords/0.1 (personal use)` | 查 Nominatim／Overpass 時送出的 User-Agent |
| `BLOOM_NOMINATIM_URL` | `https://nominatim.openstreetmap.org/search` | 想用自架 Nominatim 時改 |
| `BLOOM_PHOTON_URL` | `https://photon.komoot.io/api/` | 想用自架 Photon 時改 |
| `BLOOM_OVERPASS_URL` | `https://overpass-api.de/api/interpreter` | Overpass 伺服器 |
| `BLOOM_HOME` | `engine` 資料夾 | `data/`（紀錄、快取、回報）和 `config.toml` 所在位置 |
| `BLOOM_CONFIG` | `<BLOOM_HOME>\config.toml` | 指定另一份設定檔 |

PowerShell 設定方式：

```powershell
# 只對目前視窗有效
$env:BLOOM_LLM_BASE_URL = "http://127.0.0.1:1234/v1"
$env:BLOOM_LLM_MODEL = "qwen2.5-vl-7b-instruct"

# 永久設定（之後新開的視窗才會生效）
setx BLOOM_LLM_BASE_URL "http://127.0.0.1:1234/v1"
```

## 指令

都在 `engine` 資料夾裡用 `uv run` 執行。

### run：找一張明信片的座標

```powershell
uv run bloom-coords run --image C:\截圖\postcard.jpg
uv run bloom-coords run --image C:\截圖\postcard.jpg --map C:\截圖\map.jpg
uv run bloom-coords run --image C:\截圖\postcard.jpg --map C:\截圖\map.jpg --json
```

- `--map`：地圖截圖，選填，但有給準很多（地圖上的地名可以分辨同名地點）。
- `--json`：把完整結果以 JSON 印到標準輸出（給程式讀）；沒加就印人看的摘要。
- `--no-terrain`：不查 Overpass 地形。公用 Overpass 伺服器有時很慢（每群最多等 30 秒），急的時候可以關掉。

### feedback：回報正確答案

```powershell
# 主答案是對的
uv run bloom-coords feedback --run-id 20261206-135027-ffab9f --correct

# 主答案錯了，給正確座標（名稱選填）
uv run bloom-coords feedback --run-id 20261206-135027-ffab9f --lat 69.6806 --lon 18.7442 --name "Kvaløy kirke"
```

寫進 `data/examples.jsonl`（同一個 run_id 再回報會覆蓋）。之後遇到名稱相近或同一區的明信片，
靠近這些座標的候選會加分。

### eval：跑整個資料夾、算命中率

```powershell
uv run bloom-coords eval --dir tests\fixtures
uv run bloom-coords eval --dir tests\fixtures --json
```

主答案離正確座標 1 公里內算命中。報表會列出每張圖的結果、距離、信心，沒命中的會寫原因
（讀圖失敗、沒有候選、正確答案在第幾名、主答案差幾公里等）。

## Hermes 怎麼呼叫

讓 Hermes 執行下面這行指令，讀標準輸出的 JSON 就好。用 `--project` 指到 engine 資料夾，
這樣不用先 `cd`，圖片路徑請給絕對路徑：

```powershell
uv run --project C:\path\to\pikmin-bloom-coords\engine bloom-coords run --image "C:\path\to\postcard.jpg" --map "C:\path\to\map.jpg" --json
```

- 標準輸出固定是 UTF-8 的 JSON（地名裡的 ø、日文等不會變亂碼）。
- 結束碼 `0`：成功，JSON 就是結果。
- 結束碼 `2`：失敗（找不到檔案、連不到視覺模型等），JSON 是 `{"error": "原因"}`。
- `uncertain` 為 `true` 時（信心低於 0.6），建議 Hermes 把主答案和備選一起給使用者確認，
  確認後再呼叫 `feedback`，下次同區的明信片就會更準。
- 第一次查某個地點要打網路 API（Nominatim 每秒限 1 次，加上 Overpass），通常十幾秒到一兩分鐘；
  同樣的查詢 30 天內走快取，幾乎是立即回應。

用 Python 呼叫的例子：

```python
import json
import subprocess

ENGINE = r"C:\path\to\pikmin-bloom-coords\engine"
IMAGE = r"C:\path\to\postcard.jpg"

cmd = ["uv", "run", "--project", ENGINE, "bloom-coords", "run", "--image", IMAGE, "--json"]
proc = subprocess.run(cmd, capture_output=True, encoding="utf-8")
result = json.loads(proc.stdout)
if proc.returncode != 0:
    print("失敗：", result["error"])
else:
    best = result["best"]
    print(best["name"], best["lat"], best["lon"], best["maps_url"])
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
  "uncertain_reason": null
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
```

## 設定檔 `config.toml`

權重、門檻、API 網址都在這裡，改完不用重裝。主要幾項：

- `[weights]`：各項評分的權重（名稱、類型、國家、明信片地區、地圖距離、地形、來源一致、回報範例）。
  加權平均時，不適用的項目（例如沒有地圖截圖時的地圖距離）會自動略過，不會拉低分數。
- `[scoring]`：分群半徑（2 公里）、兩次讀圖不一致時的信心折扣、`uncertain_threshold`（0.6）等。
- `[geocode]`：Nominatim／Photon 網址、User-Agent、每秒請求上限、查詢數上限、快取天數。
- `[terrain]`：要不要查 Overpass、搜尋半徑、只查前幾群、逾時。
- `[vision]`：模型網址、模型 id、縮圖長邊、逾時、要不要做字幕卡裁切的第二次讀圖。

信心分數 = 評分總分 × 讀圖把握度修正 × 與第二名的差距修正，範圍 0–1。

## 資料檔

| 路徑 | 內容 | 進 git？ |
| --- | --- | --- |
| `data/runs/<run_id>.json` | 每次執行的完整結果（含除錯用的分群資訊） | 否（已加進 `.gitignore`） |
| `data/cache.sqlite` | Nominatim／Photon／Overpass 回應快取（30 天） | 否 |
| `data/examples.jsonl` | `feedback` 回報的正確答案 | 預設會；這是公開 repo，不想公開就自己加進 `.gitignore` |

## 測試資料格式

`tests/fixtures/` 裡每張圖配一個同名 `.json`：

```json
{"name": "Kvaløy kirke", "lat": 69.6806, "lon": 18.7442, "map": "map-kaldfjord.jpg"}
```

- `name`、`lat`、`lon`：正確答案。`map`：選填，同資料夾的地圖截圖檔名。
- 沒有圖片、只想測座標查詢時，可以在 JSON 裡放 `ocr` 欄位（手抄的讀圖結果，格式同上面範例的
  `reads`／`map`），例如 `kaldfjord-ocr.json` 和 `ocr-cases/` 裡的檔案。這類案例不需要視覺模型。
- `uv run pytest` 完全離線：視覺模型用假回應，Nominatim／Photon 用 `tests/fixtures/http/`、
  `tests/fixtures/ocr-cases/http/` 裡錄好的回應重播。要更新錄音：

```powershell
uv run python scripts\record_http.py tests\fixtures\kaldfjord-ocr.json
```

## 已知限制

- 實際準確度取決於本機視覺模型讀字幕的能力；測試只用假模型和手抄 OCR 驗證過查詢與評分。
- 中文介面的明信片有時只顯示譯名（例如波蘭的 Bielice 顯示成中文音譯）。程式內建少量譯名對照表，
  不在表裡又沒讀到原文時，正確答案可能排第二，結果會標成 `uncertain`。
- Nominatim 公用服務只適合個人少量使用（每秒 1 次）；大量使用請自架或換服務。
- 公用 Overpass 伺服器常常很慢或回 502，這時地形分數會略過，不影響其他評分。
