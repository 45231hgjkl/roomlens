# RoomLens · 教室镜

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

- **按任意时段筛空闲教室**：选周次 + 星期 + 节次组合，直接列出完全没课的教室
- **按容量/楼栋/关键字过滤**：找 180 座以上、在信息楼、编号带 "3" 的教室
- **整周占用总览**：一张网格看完整栋楼，哪节空一眼扫出来
- **点教室里看整周**：某间教室一周 7×12 节，红格是有课
- **导出 CSV**：把结果丢给 Excel 或发群里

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
python -m roomlens login -u 你的学号
# 终端会打印验证码图片路径（data/captcha.jpg），打开图片输入 4 位字符
```

会话写到 `data/cookies.json`，后续抓取直接复用，不用每次输验证码。

不方便交互登录时，两种替代方式：

```bash
# 直接给验证码
python -m roomlens login -u 学号 -c AB3D

# 或从浏览器里复制 cookie（打开教务系统 → F12 → Network → 任一请求的 Cookie）
python -m roomlens login --cookie "JSESSIONID=xxxx; ..."
```

### 2. 抓取

```bash
# 默认：当前学期，第 1-20 周，全部校区全部教学楼
python -m roomlens crawl

# 只抓最近四周的 A 教和 B 教
python -m roomlens crawl --weeks 1-4 --building F-A,F-B --term 2025-2026-1
```

抓取会按「教学楼 × 周次」并发请求 `kbxx_classroom_ifr`，默认并发 4、每次请求间隔 0.8 秒，可以在 `data/config.json` 里调。

### 3. 起来查

```bash
python -m roomlens serve
```

---

## 命令参考

| 命令 | 作用 |
|---|---|
| `roomlens login -u 学号` | 登录并缓存会话（含验证码交互） |
| `roomlens login --cookie "..."` | 用浏览器 cookie 直接建会话 |
| `roomlens crawl [--weeks 1-16] [--term ...] [--campus ...] [--building ...]` | 抓教室占用 |
| `roomlens seed [--weeks 20] [--reset]` | 写入演示数据 |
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
| `GET /api/overview` | 学期、周次、校区、教学楼、总量统计 |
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

**登录**：强智把账号密码拼成 `base64(用户名)%%%base64(密码)` 放进 `encoded` 字段 POST 给 `/jsxsd/xk/LoginToXk`，配合 `verifycode.servlet` 的图片验证码。RoomLens 用同名函数复刻了这个编码，并把会话持久化，避免重复过验证码。

**表格解析**：不同学校/版本的 `kbxx_classroom_ifr` 返回结构不一致，`parser.py` 先把 HTML 表格按 `rowspan`/`colspan` 展开成二维网格，再用表头语义判断是「行=教室，列=星期」还是「行=教室，列=节次」，最后从单元格里拆课程 / 教师 / 班级。解析不出来时会退化为保留原始文本。

**幂等**：`occupancy` 上有唯一索引，同一批数据重复抓取不会膨胀；每次抓取在 `crawl_run` 里留一条审计记录。

---

## 已知限制

- 教室**容量**目前解析自查询页的表格，多数强智部署不返回，因此 WebUI 的容量筛选在真实数据下可能全为 0；演示数据里是带容量的。
- 教学楼下拉如果由 JS 异步加载，`bootstrap` 只能读到静态 `<option>`，此时会退化成「按校区整体查询」（不传 `jzwid`），教室名里可能带楼名前缀，需要在 `data/config.json` 里用 `buildings` 手工指定楼栋 ID。
- 学期切换后需要重新 `crawl`，历史学期数据会保留在同一张表里按 `term` 区分。
- 验证码没有接 OCR，走的是人工输入或 cookie 注入——这两种最稳。
- 排课数据以教务系统为准，临时调课/借用教室未必及时反映。
- `probe/` 下的两个脚本是抓包阶段的探测脚本，保留下来作为协议参考，`p2` 的路径候选表就是 `qz_client.py` 里接口的来源。

## 使用边界

抓的是自己账号本来就能看的页面，别把并发调高到让教务系统报警——默认参数已经很保守了。数据仅供个人选自习室用。
