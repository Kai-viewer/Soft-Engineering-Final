# 管院空間管理

軟體工程期末專案。空間查詢、空間借用、課程排課三個模組各自維護 FastAPI 路由、資料模型及 Jinja2 頁面，共用登入和 PostgreSQL。

線上版本：<https://soft-engineering-final.onrender.com>（Render 免費方案，閒置一段時間後第一次開啟約需一分鐘喚醒）。部署方式見[線上部署](#線上部署render--neon)。

## 繳交說明（助教測試用）

**組別**：第十一組　**GitHub**：<https://github.com/Kai-viewer/Soft-Engineering-Final>　**線上網址**：<https://soft-engineering-final.onrender.com>（Render 免費方案，閒置後第一次開啟約需一分鐘喚醒）

### 測試帳號（本機與線上相同）

| 角色 | 帳號 | 密碼 | 可以測試的功能 |
|---|---|---|---|
| 管理員 | `admin`（或 `admin@example.test`） | `123` | 教室管理、借用審核與衝突名單、設備庫存上限、所有課程與排課、拖曳編輯週曆 |
| 教師 | `teacher`（或 `teacher@example.test`） | `123` | 我的課程、新增課程、每週固定排課、申請借用 |
| 一般使用者 | `member`（或 `member@example.test`） | `123` | 空間查詢、申請借用、我的借用紀錄 |

### 資料庫與 `.env`

- 專案使用雲端資料庫 **Neon（PostgreSQL 17）**，資料表與測試資料已建立好，不需要重新匯入。能連到 Neon 的完整 `.env` 已依助教要求，另外放在 Moodle 作業繳交區，不放在 GitHub（`.gitignore` 已忽略 `.env`）。
- 使用方式：把繳交區的 `.env` 放到專案根目錄，執行「啟動網站」的指令即可，不要再執行 seed。
- 不想連 Neon 時，可用本機資料庫從零建立，見下方「本機啟動」。順序是：`alembic upgrade head` → `python -m app.seed` → `python -m app.spaces.seed`。
- `submission_schema.sql` 是目前資料表結構的 SQL 版本，只在全新的空資料庫使用；它只建立資料表，不含測試資料，測試資料由上面兩支 seed 匯入。已經有資料的 Neon 或 Render 資料庫請改用 Alembic 遷移。

### 快速啟動

```
git clone https://github.com/Kai-viewer/Soft-Engineering-Final.git
cd Soft-Engineering-Final
uv sync --locked
uv run --locked uvicorn app.main:app --reload
```

啟動前先放好 `.env`。網站在 <http://127.0.0.1:8000/>，登入頁在 <http://127.0.0.1:8000/login>。

### 組員與模組

| 組員 | 模組 |
|---|---|
| 蔡褍潔 | 模組一：空間查詢 |
| 陳芝妮 | 模組二：空間借用 |
| 陳奕凱 | 模組三：課程排課 |

## 本機啟動

先安裝 Git、[uv](https://docs.astral.sh/uv/getting-started/installation/) 並啟動 Docker Desktop 或已安裝的 Docker Engine。Windows 和 macOS 第一次取得專案時，可在終端執行下列指令。

```sh
git clone https://github.com/Kai-viewer/Soft-Engineering-Final.git
cd Soft-Engineering-Final
```

已下載或 clone 的組員，請先在終端進入專案根目錄。依使用的終端選擇下列其中一組指令建立 `.env`。如果已有 `.env`，指令會保留你的設定。

### Windows 命令提示字元（CMD）

```bat
if not exist .env copy .env.example .env
```

### Windows PowerShell

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
```

### macOS 終端機（zsh 或 bash）

```sh
if [ ! -e .env ]; then cp .env.example .env; fi
```

### 啟動資料庫與網站（Windows 和 macOS）

在同一個專案目錄依序執行。每一步成功後再執行下一步。

```text
uv sync --locked
docker compose up -d --wait db
uv run --locked alembic upgrade head
uv run --locked python -m app.seed
uv run --locked python -m app.spaces.seed
uv run --locked uvicorn app.main:app --reload
```

Alembic 建立資料表。app.seed 匯入測試帳號、示範教室和借用紀錄。app.spaces.seed 匯入管院空間資料、平面圖與教室位置。啟動後可開啟 [網站首頁](http://127.0.0.1:8000/)、[登入頁](http://127.0.0.1:8000/login) 或 [Swagger API 文件](http://127.0.0.1:8000/docs)。

如果 8000 已被占用，啟動網站時可加上 `--port 8001`，並改用 [8001 埠的網站首頁](http://127.0.0.1:8001/)。

### 網站測試帳號

使用範本的 `DEMO_PASSWORD=123` 並首次匯入後，可在網站登入：

| 角色 | 帳號 | 預設密碼 |
|---|---|---|
| 一般使用者 | `member` | `123` |
| 教師 | `teacher` | `123` |
| 管理員 | `admin` | `123` |

這組帳密與線上版相同，只供展示與測試。若要自訂本機密碼，可在首次匯入前修改 `.env` 的 `DEMO_PASSWORD`。再次執行 seed 會保留已存在帳號的密碼。

帳號欄可輸入 `member`、`teacher`、`admin`，或完整的 `member@example.test` 等電子郵件。管理員登入後會進入「教室管理」，其他角色回到首頁；從教室頁按「登入後預約」登入的使用者，會直接回到該教室的借用週曆。

### 登入失敗時

`app.seed` 只會建立不存在的帳號，不會改寫已存在帳號的密碼。如果資料庫裡的帳號是用別的 `DEMO_PASSWORD` 建的，用 `123` 會登入失敗。先確認帳號是否存在：

```powershell
uv run --locked python -c "from sqlalchemy import select; from sqlalchemy.orm import Session; from app.core.db import make_engine; from app.accounts.models import User; s=Session(make_engine()); print([(u.email, u.status) for u in s.scalars(select(User))])"
```

- 印出 `[]`：執行 `uv run --locked python -m app.seed` 建立帳號。
- 有三個 `@example.test` 帳號：用下列指令把三個測試帳號的密碼重設為 `123`。只會改目前 `DATABASE_URL` 指向的資料庫。

```powershell
uv run --locked python -c "from sqlalchemy import select; from sqlalchemy.orm import Session; from app.core.db import make_engine; from app.accounts.models import User; from app.accounts.router import password_hasher as h; s=Session(make_engine()); [setattr(u, 'password_hash', h.hash('123')) for u in s.scalars(select(User).where(User.email.like('%@example.test')))]; s.commit(); print('reset done')"
```

## 分工與模組

三個模組的路由已由 `app/main.py` 掛載。各模組在自己的 `router.py` 實作 API 和頁面，樣板放在 `app/templates/`（空間查詢模組放在 `app/spaces/templates/`）。資料表、資料模型與測試資料共用。

| 負責人 | 起點 | 功能 |
|---|---|---|
| A | `app/spaces/router.py` | 教室查詢與詳情、管理員教室增刪改、樓層標記、360° 檢視 |
| B | `app/bookings/router.py` | 借用週曆、預約和多物品選擇、審核、領用與歸還、借用紀錄 |
| C | `app/scheduling/router.py` | 教師志願、管理員課程調整與指派、週曆拖曳和衝突清單 |

`app/accounts/` 提供測試帳號的登入、登出、角色檢查與 `GET /api/accounts/me`。註冊與帳號審核介面尚未實作。新增寫入路由時，使用共用的登入角色依賴、檢查紀錄歸屬，並像登出一樣驗證 session 的 CSRF token。新頁面可繼承 `app/templates/base.html`。

導覽列依角色顯示：管理員看到「教室管理」，其他人看到「空間查詢」；「空間借用」和「課程排課」需要登入，未登入時會轉到登入頁。

### 空間查詢

不需登入即可使用。

- [空間查詢](http://127.0.0.1:8000/rooms)：依關鍵字、樓層、類型、容納人數、設備、可否借用與有無 360° 照片查詢管院教室。頁面上方有「管院 360° 總覽」，目前是示意用的校園全景，管理學院實景照片拍攝後替換。
- 教室詳情：設備、管理單位、借用方式與流程、該教室在樓層平面圖上的位置。有 360° 照片的教室會顯示全景檢視；登入後可開啟該教室的借用週曆。
- 樓層平面圖：已合併在空間查詢首頁，由上到下依序是平面圖、360° 總覽、各教室卡片。舊網址 `/rooms/floorplan` 會自動轉到首頁。選擇樓層後，Google 地圖衛星圖會標出該層每間教室的大約位置，並有出入口按鈕可切換樓層；下方是管理學院院辦的官方樓層平面圖（B1～5F）。每間教室是一個圓點，點開才展開教室資訊。平面圖與地圖有放大、縮小與重設按鈕，網頁和手機都能使用。
- 管理員在 [教室管理](http://127.0.0.1:8000/admin/rooms) 新增、修改或刪除教室，並上傳 360° 照片。已有借用或課程紀錄的教室刪除時會改為停用，保留歷史紀錄。「平面圖標記」可更換樓層平面圖，並點圖標記教室位置。管理員開啟查詢頁時會轉到教室管理。
- `GET /api/rooms` 與 `GET /api/rooms/{id}` 提供教室資料，借用和排課模組可用來取得 `rooms.id`。

空間資料來自國企系網站「教室空間」頁面，由 `app/spaces/tools/scrape_spaces.py` 整理成 `app/spaces/data/`，再由 `app.spaces.seed` 匯入。網站未列容納人數的 3 間辦公室（管429、管431、管5003~5119）不會匯入。本系統只收錄管理學院的空間，來源網站上其他學院的教室不會匯入；遷移 `0004`、`0005` 會從既有資料庫刪除所有教育學院教室，連同這些教室的借用申請、借用物品與排課紀錄。樓層平面圖取自管理學院院辦公告，大樓位置圖為 Google 地圖衛星影像截圖。地圖上的教室位置由官方平面圖座標換算，只代表大約位置。管理員上傳的檔案存放在 `app/spaces/uploads/`，不會加入 Git。

### 空間借用

登入後從導覽列開啟「空間借用」，畫面以台北時間顯示每間可借用教室的週曆。

- 在週曆選擇日期與節次（依暨大上課節次，08:10–17:20），填寫用途並勾選借用物品後送出。教室鑰匙會一併借出，其他物品可選數量，且不得超過該時段的剩餘庫存。時段不能早於現在，也不能和已確認的課程重疊。若該時段已有其他借用，系統會彈窗詢問是否仍要申請；確認後申請會列為「審核中」，並進入管理員的「衝突名單」。借用成功或失敗都會顯示在頁面上方。
- 一般使用者和教師送出的申請列為「審核中」；管理員自己的申請會直接通過（仍要申請已有借用的時段者例外）。「我的借用」列出自己的申請與狀態。
- 管理員在 [借用管理](http://127.0.0.1:8000/bookings/admin) 依狀態、教室、週次或關鍵字篩選申請，可核准、退件、註記領用與歸還，並調整物品的總庫存。「衝突名單」列出與其他借用或課程重疊的申請，管理員可直接通過或不通過。設備預設各 25 個，借用頁上方顯示目前剩餘數量。已核准但到結束時間仍未領用的申請會改為「已逾期」；已領用但超過結束時間未歸還的會顯示「尚未歸還」。

### 課程排課

啟動網站後，從導覽列開啟「課程排課」。登入後可查看以台北時間顯示的七日週曆。

- 教師可在「我的課程」新增、編輯或刪除自己的課程，並指定希望使用的教室與時段。新增或變更的課程會列為「待確認」。
- 管理員可在「所有課程」管理課程、指派教師及確認排課。在「所有課程」可按「編輯」展開，直接修改該筆課程。週曆開始拖曳時整張表會進入編輯模式，所有課程都可拖曳，按「儲存」才會寫入資料庫，按「取消」則全部還原。
- 新增課程時可勾選「固定每週這個時間與教室都借用」並填週數；若某週已有借用，會彈窗詢問是否仍要建立。只有「已確認」的課程才會和借用比對衝突。
- 「衝突清單」會列出同一位教師或同一間教室的重疊時段，包含待確認及已確認的課程，供管理員調整。
- 新增或編輯課程時會即時顯示課程長度；下課時間早於開課時間（例如上午／下午選錯）會立即提示。週曆以紅線標示目前時間，被拖曳移動的課程會短暫閃爍提示。

## 協作流程

每次修改都從最新的 `main` 開一個分支，完成後透過 Pull Request 合併，讓每位組員都留下自己的 commit 紀錄。

```sh
git switch main
git pull
git switch -c 分支名稱
# 修改程式，一件小事 commit 一次
git add 修改的檔案
git commit -m "說明這次改了什麼"
uv run --locked pytest -q
git push -u origin 分支名稱
```

推上去後在 GitHub 開 Pull Request 合併進 `main`。修改到共用檔案（`app/static/site.css`、`app/templates/base.html` 等）或別人的模組時，先在群組告知。

修改 CSS 或 JS 後，把樣板中對應網址的版本參數（例如 `site.css?v=ui-2`）加一，瀏覽器才會載入新檔案，不會沿用快取。


## 資料庫管理

- 每位組員在本機執行自己的 PostgreSQL 17 容器。三個模組使用同一個 `DATABASE_URL`，並以 `users.id` 和 `rooms.id` 作為共用外鍵。借用和排課時段採具時區的時間欄位，頁面以台北時間顯示。
- 本機資料存入 Compose 的 `postgres_data` volume。平時用 `docker compose stop db` 暫停，重啟後保留資料。帳號、示範教室、物品和借用紀錄的測試資料由 `app/seed.py` 建立；管院教室、設備、借用方式和樓層平面圖由 `app/spaces/seed.py` 建立。兩者重複執行都只會補上缺少的資料。
- 調整 schema 時，先更新模組的 `models.py`，再用 `uv run alembic revision --autogenerate -m "describe change"` 產生遷移。檢查產出的 upgrade/downgrade，和模型一起提交 PR。重新整理分支後用 `uv run alembic heads` 確認只有一個分支頭，再執行 `uv run alembic upgrade head`。若合併後已有兩個遷移分支頭，先用 `uv run alembic merge -m "merge schema branches" REV1 REV2` 建立合併遷移。執行前，將 `REV1` 和 `REV2` 換成實際的遷移版本 ID。
- `.env` 放本機設定並由 Git 忽略。若調整 PostgreSQL port，請同步修改 `POSTGRES_PORT` 和 `DATABASE_URL`。期末整合展示時，所有路由連到同一個 Demo 資料庫。

### 資料表

本機與線上使用同一套結構，由 `migrations/` 裡的 Alembic 遷移建立。共 10 張資料表，加上 Alembic 記錄版本用的 `alembic_version`。

```mermaid
erDiagram
    users ||--o{ sessions : "登入"
    users ||--o{ bookings : "申請借用"
    users ||--o{ courses : "授課"
    rooms ||--o{ room_facilities : "固定設備"
    rooms ||--o{ bookings : "被借用"
    rooms ||--o{ courses : "上課地點"
    borrow_methods ||--o{ rooms : "借用方式"
    bookings ||--o{ booking_items : "借用物品"
    equipment ||--o{ booking_items : "被借出"
```

| 資料表 | 模組 | 內容 | 主要欄位 |
|---|---|---|---|
| `users` | 帳號 | 使用者 | `email`（唯一）、`display_name`、`password_hash`、`role`（member／teacher／admin）、`status`（pending／approved／rejected） |
| `sessions` | 帳號 | 登入狀態 | `token_hash`（主鍵）、`user_id`、`csrf_token`、`expires_at` |
| `rooms` | 空間查詢 | 教室，三個模組共用 | `code`（唯一，如 管228）、`name`、`alias`、`building`、`floor`（B1 為 -1）、`capacity`、`category`、`bookable`、`active`、`manager`、`borrow_method`、`panorama_path`、`floor_plan_path`、`map_x`／`map_y` |
| `room_facilities` | 空間查詢 | 教室固定設備（投影機、麥克風…） | `room_id`、`name`、`quantity` |
| `borrow_methods` | 空間查詢 | 各管理單位的借用方式 | `code`（主鍵）、`name`、`description`、`url` |
| `floor_plans` | 空間查詢 | 樓層平面圖 | `building`、`floor`、`image_path`、`width`、`height` |
| `equipment` | 空間借用 | 可借出的物品 | `code`（唯一）、`name`、`total_quantity` |
| `bookings` | 空間借用 | 借用申請 | `room_id`、`requester_id`、`starts_at`、`ends_at`、`purpose`、`status`（pending／approved／rejected／expired／checked_out／returned）、`reviewed_by_id`、`checked_out_at`、`returned_at` |
| `booking_items` | 空間借用 | 每筆申請借的物品 | `booking_id` + `equipment_id`（複合主鍵）、`quantity` |
| `courses` | 課程排課 | 課程與排課時段 | `title`、`teacher_id`、`room_id`、`starts_at`、`ends_at`、`status`（requested 待確認／confirmed 已確認） |

- 時間欄位都是具時區的 `timestamptz`，以 UTC 儲存，頁面以台北時間顯示。
- `bookings` 與 `courses` 都有 `ends_at > starts_at` 的檢查，並在 `(room_id, starts_at)` 建索引，用來檢查時段重疊。
- 教室的固定設備（`room_facilities`）與可借出的物品（`equipment`）是兩張不同的表。
- 已有借用或課程紀錄的教室刪除時改為 `active = false`，保留歷史紀錄。

### 初始資料

執行 `app.seed` 與 `app.spaces.seed` 後，資料庫會有下列資料：

| 資料表 | 筆數 | 內容 |
|---|---|---|
| `users` | 3 | `member`、`teacher`、`admin` 三個測試帳號 |
| `rooms` | 41 | 39 間管理學院空間（教室 25、研討室 5、會議室 4、會議廳 3、研究室 2、辦公室 1、交誼空間 1），加上示範用的 DEMO-301、DEMO-402 |
| `room_facilities` | 223 | 各教室的固定設備 |
| `borrow_methods` | 6 | 國企系借教室系統、管院場所借用申請單、洽管院祕書、洽管理系所系辦、不開放借用、未註明 |
| `floor_plans` | 6 | 管理學院 B1、1F～5F 平面圖 |
| `equipment` | 3 | 教室鑰匙、投影筆、筆電；投影筆與筆電預設各 25 個 |
| `bookings`、`booking_items` | 1、2 | 一筆示範借用申請（借教室鑰匙與投影筆） |
| `courses` | 1 | 一堂示範課程「軟體工程」 |

### 用 Adminer 瀏覽資料庫

在專案根目錄執行：

```sh
docker compose up -d adminer
```

Adminer 使用 PostgreSQL 的連線帳密。開啟 [本機 Adminer](http://127.0.0.1:8080/) 後，依自己的 `.env` 填寫：

| 欄位 | 取值 | `.env.example` 預設值 |
|---|---|---|
| 系統 | 選 PostgreSQL | PostgreSQL |
| 伺服器 | Compose 資料庫服務名稱 | `db` |
| 使用者 | `POSTGRES_USER` | `se_app` |
| 密碼 | `POSTGRES_PASSWORD` | `se_local_db` |
| 資料庫 | `POSTGRES_DB` | `soft_engineering` |

登入後可點選 `rooms`、`bookings` 或 `courses`，再選取資料查看紀錄。

如果 8080 已被占用，在 `.env` 加上 `ADMINER_PORT=8081`，重新啟動 Adminer，再開啟對應的本機網址。用 `docker compose stop adminer` 可以只關閉管理介面。

## 線上部署（Render + Neon）

線上版本由 [Render](https://render.com) 執行網站、[Neon](https://neon.com) 提供 PostgreSQL。線上網站不需要 Docker；Docker 只用於本機開發。

### Neon 資料庫

| 項目 | 設定 |
|---|---|
| 平台 | [Neon](https://neon.com) Serverless PostgreSQL，免費方案 |
| 區域 | AWS `us-east-2`（美國俄亥俄） |
| 版本 | PostgreSQL 17，與本機 Docker 相同 |
| 資料庫 | `neondb` |
| 內容 | 與本機相同的 10 張資料表與初始資料，見[資料表](#資料表)與[初始資料](#初始資料) |

- 線上網站產生的借用申請、課程與教室修改都存在 Neon，與各組員本機的 Docker 資料庫彼此獨立。
- 可在 Neon Console 的 **Tables** 頁面瀏覽資料，或用 **SQL Editor** 直接查詢，例如 `SELECT code, name, capacity FROM rooms ORDER BY code;`。
- 在 Neon Console 按 **Connect**，關閉 **Connection pooling** 取得直接連線字串，把開頭的 `postgresql://` 改成 `postgresql+psycopg://`，保留結尾的 `?sslmode=require&channel_binding=require`。

### Render 網站

以 **Public Git Repository** 建立 Web Service，來源為本 repo：

| 欄位 | 設定 |
|---|---|
| Language | Python 3 |
| Branch | `main` |
| Region | Ohio (US East)，與 Neon 同區 |
| Build Command | `uv sync --locked --no-dev` |
| Start Command | `uv run --no-sync uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips="*"` |
| Health Check Path | `/` |

| 環境變數 | 值 |
|---|---|
| `DATABASE_URL` | Neon 的直接連線字串（`postgresql+psycopg://…`） |
| `COOKIE_SECURE` | `true` |

- Start Command 的 `--proxy-headers --forwarded-allow-ips="*"` 不可省略。Render 以 HTTPS proxy 轉送請求，少了這兩個參數，登入時的來源檢查會失敗並回傳 403。
- 連線字串與資料庫密碼不寫進 Git 或 README，只設定在 Render 的環境變數與繳交區的 `.env`。測試帳號的密碼是公開的展示用密碼，列在最上方的「繳交說明」。

### 初始化線上資料庫

第一次部署前，在本機把 `DATABASE_URL` 暫時指向 Neon，建立資料表並匯入資料。程式規定連到非本機資料庫時，`DEMO_PASSWORD` 至少要 12 個字元。

```powershell
$env:DATABASE_URL = "Neon 的直接連線字串"
$env:DEMO_MODE = "true"
$env:DEMO_PASSWORD = "至少12個字元的密碼"
uv run --locked alembic upgrade head
uv run --locked python -m app.seed
uv run --locked python -m app.spaces.seed
Remove-Item Env:DATABASE_URL, Env:DEMO_MODE, Env:DEMO_PASSWORD
```

Neon 免費方案閒置時會暫停，第一次連線可能要等十幾秒。連不上時可在連線字串結尾加 `&connect_timeout=10`，網路擋住 5432 埠時改用手機熱點。

### 更新線上版本

- 以公開網址建立的服務不會自動部署。`main` 合併新功能後，到 Render 的服務頁面按 **Manual Deploy → Deploy latest commit**。
- 若這次更新包含新的遷移檔，部署前先用上面的方式對 Neon 執行 `uv run --locked alembic upgrade head`。

### 免費方案的限制

- Render 免費方案閒置後會休眠，下次開啟要等約一分鐘。Demo 前先開一次網站。
- Render 免費方案沒有永久硬碟。管理員上傳的 360° 照片與平面圖，在重新部署或休眠重啟後會消失；repo 內建的平面圖不受影響。要長期保存，需加掛 Persistent Disk，並用環境變數 `UPLOAD_DIR` 指向該磁碟。
- 空間查詢頁的「管院 360° 總覽」目前直接讀取 Wikimedia Commons 的示意圖（Sdkb 攝，CC BY-SA 4.0），網頁上附有出處；換成管院實景時一併移除出處說明。

## 測試

`pytest` 預設使用臨時 SQLite，在 Windows 和 macOS 都可執行，無須啟動 Docker。

```text
uv run --locked pytest -q
```

啟動 PostgreSQL 容器後，可比對模型與本機資料庫的結構。

```text
uv run --locked alembic check
```

若要用 PostgreSQL 跑自動測試，將 `TEST_DATABASE_URL` 設為 `.env` 中 `DATABASE_URL` 的值。以下使用 `.env.example` 的預設連線字串。測試會在各自的暫存 schema 裡套用和回滾遷移。

### Windows 命令提示字元（CMD）

```bat
set "TEST_DATABASE_URL=postgresql+psycopg://se_app:se_local_db@127.0.0.1:55432/soft_engineering"
uv run --locked pytest -q
set "TEST_DATABASE_URL="
```

### Windows PowerShell

```powershell
$env:TEST_DATABASE_URL = 'postgresql+psycopg://se_app:se_local_db@127.0.0.1:55432/soft_engineering'
uv run --locked pytest -q
Remove-Item Env:TEST_DATABASE_URL
```

### macOS 終端機（zsh 或 bash）

```sh
TEST_DATABASE_URL='postgresql+psycopg://se_app:se_local_db@127.0.0.1:55432/soft_engineering' uv run --locked pytest -q
```
