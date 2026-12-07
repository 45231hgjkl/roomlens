# RoomLens · 教室镜

**在线演示 → https://45231hgjkl.github.io/roomlens/**

> 从华东理工大学强智教务系统抓教室占用数据，落到本地 SQLite，用一个随时可查的 WebUI 回答一个问题：**现在哪个教室空着。**

```
   ┌─────────────┐     ┌──────────────┐     ┌───────────┐     ┌────────┐
   │  教务处     │ ──▶ │  roomlens    │ ──▶ │  SQLite   │ ──▶ │ WebUI  │
   │ jsxsd (强智)│     │  crawl 抓取  │     │ 本地索引  │     │ 查询   │
   └─────────────┘     └──────────────┘     └───────────┘     └────────┘
```

*名字：Room + Lens —— 给整栋教学楼的教室状态加一枚镜头。*

---

## 它解决什么

教务系统只提供「按教学楼查某周的教室占用表」，页面慢、要登录、还不好筛选。RoomLens 把这些表格抓下来一次性索引进本地库，之后：

- **一键定位到今天**：按校历把日期换算成「第几周星期几」，点一下直接跳到今天的空教室
- **按任意时段筛空闲教室**：选周次 + 星期 + 节次组合，直接列出完全没课的教室
- **按容量/楼栋/关键字过滤**：找 180 座以上、在信息楼、编号带 "3" 的教室
- **整周占用总览**：一张网格看完整栋楼，哪节空一眼扫出来
- **点教室里看整周**：某间教室一周 7×12 节，红格是有课
- **导出 CSV**：把结果丢给 Excel 或发群里
- **深色模式**：跟随系统偏好，也能手动切换并记住选择
- **手机可用**：375px 下自动收成单列，抽屉铺满屏，触控区放大

---

## 快速开始（不需要教务账号）

```bash
git clone <repo> && cd roomlens
pip install -e .

python -m roomlens seed          # 写入合成演示数据（176 间教室 × 20 周）
python -m roomlens serve         # 打开 http://127.0.0.1:8770
```

`seed` 生成的是**合成数据**，只用来验证链路和看界面，不代表真实排课。

---

## 接真实数据

### 1. 登录一次，保存会话

```bash
python -m roomlens login -u 你的学号 --ocr
```

`--ocr` 需要 `ddddocr`（装着 onnxruntime，只出 64 位 wheel）。想自动化就这么装：

```bash
uv venv .venv311 --python 3.11
uv pip install --python .venv311/Scripts/python.exe ddddocr httpx beautifulsoup4 lxml pillow
.venv311/Scripts/python.exe -m roomlens login -u 你的学号 --ocr
```

不加 `--ocr` 就走人工：终端打印验证码图片路径（`data/captcha.jpg`），打开输入 4 位字符。

会话写到 `data/cookies.json`，后续抓取直接复用，不用每次过验证码。另外两种替代方式：

```bash
# 直接给验证码
python -m roomlens login -u 学号 -c AB3D

# 或从浏览器里复制 cookie（打开教务系统 → F12 → Network → 任一请求的 Cookie）
python -m roomlens login --cookie "JSESSIONID=xxxx; SERVERID=166"
```

### 2. 抓取

```bash
# 默认：当前学期，第 1-20 周，全部校区全部教学楼
python -m roomlens crawl

# 只抓前四周，只在奉贤（校区 id 是 1=徐汇 2=奉贤 3=金山）
python -m roomlens crawl --weeks 1-4 --campus 2
```

抓取会先按校区打 `getJxlByAjax` 拿教学楼清单，再按「教学楼 × 周次」并发请求 `kbxx_classroom_ifr`。默认并发 4、每次请求间隔 0.8 秒，可在 `data/config.json` 里调。

### 3. 起来查

```bash
python -m roomlens serve
```

---

## 命令参考

| 命令 | 作用 |
|---|---|
| `roomlens login -u 学号 [--ocr]` | 登录并缓存会话（OCR 或人工输入验证码） |
| `roomlens login --cookie "..."` | 用浏览器 cookie 直接建会话 |
| `roomlens crawl [--weeks 1-16] [--term ...] [--campus ...] [--building ...]` | 抓教室占用 |
| `roomlens seed [--weeks 20] [--reset]` | 写入演示数据 |
| `roomlens reset [-y]` | 清空本地库（保留会话文件） |
| `roomlens serve [--host] [--port]` | 启动 WebUI（默认 127.0.0.1:8770） |
| `roomlens stat` | 看本地库规模与抓取历史 |
| `roomlens export --week 3 --weekday 2 --periods 1-4 --out free.csv` | 导出空闲教室 |

配置优先级：环境变量 `ROOMLENS_*` > `data/config.json` > 内置默认值。

```bash
# 例：换端口 + 提高并发
ROOMLENS_PORT=9000 ROOMLENS_CONCURRENCY=6 python -m roomlens serve
```

---

## 数据模型

```sql
campus(id, name)
building(id, campus_id, name)
classroom(id, building_id, campus_id, name, room_no, capacity)
occupancy(classroom_id, term, week, weekday, period_start, period_end,
          course, teacher, class_name, raw, fetched_at)
crawl_run(...)   -- 每次抓取的审计记录
```

一条 `occupancy` 表示「某教室在第 N 周星期 X 的第 a-b 节被占用」。判断空闲就是：目标节次区间内**不存任何一条覆盖它的 occupancy**。

---

## HTTP API

| 端点 | 说明 |
|---|---|
| `GET /api/overview` | 学期、周次、校区、教学楼、总量统计，附今天的周次换算 |
| `GET /api/today` | 今天 = 第几周星期几（「今天」按钮的数据源） |
| `GET /api/free?week=3&weekday=2&periods=1,2,3,4` | 该时段完全空闲的教室 |
| `GET /api/busy?week=3&weekday=2&period=1` | 该节有课的教室与课程 |
| `GET /api/grid?week=3` | 整栋楼 7×12 占用网格 |
| `GET /api/room?classroom_id=...&week=3` | 单间教室整周明细 |
| `GET /api/runs` | 抓取历史 |
| `GET /api/health` | 健康检查 |

`periods` 支持 `1,2,5` 与 `1-4` 两种写法，也可混用。交互式文档在 `/api/docs`。

---

## 目录结构

```
roomlens/
├── roomlens/
│   ├── config.py     配置与路径
│   ├── models.py     数据模型 + 节次/星期解析
│   ├── parser.py     强智表格解析（rowspan 展开、布局自适应）
│   ├── qz_login.py   登录：encoded 构造、验证码、cookie 复用
│   ├── qz_client.py  教室查询页 / 占用抓取
│   ├── crawler.py    并发编排 + 限速 + 落库
│   ├── store.py      SQLite 读写与查询
│   ├── mockdata.py   合成演示数据
│   ├── api.py        FastAPI
│   └── web/          index.html / style.css / app.js（零构建）
├── probe/            抓包阶段的探测脚本（保留作协议参考）
└── pyproject.toml
```

---

## 实现要点

**登录**：强智的登录不是简单 base64。`onSubmint()` 先 POST `/jsxsd/xk/LoginToXk?flag=sess`，服务端返回 `scode#sxh`；前端把明文 `学号%%%密码` 的前 20 个字符逐个输出，每个字符后插入 `scode` 开头 `sxh[i]` 个字符（`scode` 同步前移），第 20 位之后原样追加，结果塞进 `encoded` 字段。`weave_encoded()` 复刻了这段插噪逻辑——这是本项目最关键的一处协议还原。

**验证码**：`verifycode.servlet` 出 62×22 的 JPEG，4 位字符。`ocr_captcha()` 先放大 4 倍 + 二值化再喂 ddddocr，实测长度命中率 12/12；识别失败会自动刷新重试。没装 ddddocr 时退化到人工输入。

**教学楼**：查询页的 `jzwid` 下拉初始是空的，靠 `onChangeXq` 打 `POST /jsxsd/kbcx/getJxlByAjax`（参数 `xqid`）拿 `[{dm, dmmc}]`。抓取前先补齐楼栋清单，才能按楼精确查询——否则只能整个校区拉一次，返回 900KB 的大表。

**表格解析**：`kbxx_classroom_ifr` 是两行表头（星期 + `01~02节`）的大表，一门连上 4 节的课会以 colspan 横跨两个时段列。`parser.py` 先按 rowspan/colspan 展开成二维网格，用**列占比**判定表头行（43 列里 42 列是节次才算表头，避免把数据行里的「(1-8周)」误认成节次），再按 origin 单元格的 colspan 合并成 `[period_start, period_end]`。最后 `_merge_adjacent()` 把同一门课相邻的节次段拼成一段。

**幂等**：`occupancy` 上有唯一索引，同一批数据重复抓取不会膨胀；每次抓取在 `crawl_run` 里留一条审计记录。

---

## 已知限制

- **周次起点**来自 `roomlens/termdate.py` 里的校历表（2026-2027 秋：2026-09-07 第 1 周周一）。换学年要补一行，或在 `data/config.json` 写 `"term_start": "YYYY-MM-DD"` 覆盖——否则「今天」按钮会提示不知道起点。
- 教室**容量**教务系统不提供，库里 `capacity` 全为 0，WebUI 的容量筛选目前只对演示数据生效。
- 金山校区（id=3）的课表接口返回空，实际抓不到教室。
- 验证码 OCR 依赖 `ddddocr`（含 onnxruntime，只出 64 位 wheel），32 位 Python 装不上，需要单独建 64 位 venv。
- 学期切换后需要重新 `crawl`，历史学期数据会保留在同一张表里按 `term` 区分。
- 排课数据以教务系统为准，临时调课/借用教室未必及时反映。
- `probe/` 下的脚本是协议探测过程的留存（登录页结构、插噪串、表格结构、教学楼接口），其中 `p4_login_flow.py` 是完整登录链路的独立对照实现。

## 使用边界

抓的是自己账号本来就能看到的页面，别把并发调到让教务系统报警——默认参数已经很保守了。数据仅供个人选自习室用。
