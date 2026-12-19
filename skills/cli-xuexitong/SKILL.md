---
name: cli-xuexitong
description: >-
  学习通(超星)的命令行接口:课程列表、作业清单、截止倒计时、作业题目结构化提取、
  待办 markdown 导出,全部走真实 HTTP 接口、返回稳定 JSON。当用户要"查作业""看截止"
  "有哪些课""导出待办""这门作业题目是什么",或需要把学习通数据喂给脚本/流水线时使用。
  纯只读,不做提交、不做签到、不碰考试。需要点击/填写的操作(暂存答案、下载课件)
  请改用 xuexitong 浏览器技能。
license: MIT
compatibility: Python 3.9+。无需浏览器。首次使用需 `pip install cli-xuexitong`;作业列表需每门课一次性 seed enc 参数(见下)。
metadata:
  version: "1.0.0"
  homepage: https://github.com/Han-maker-wp/xuexitong-cli-skill
---

# 学习通 CLI（agent 原生接口）

把学习通变成一组**确定性命令**：结构化输入、结构化输出、状态落盘。适合 agent 调用，
也适合人直接在终端用。

## 什么时候用这个，什么时候用浏览器技能

| 任务 | 用哪个 |
|---|---|
| 查有哪些课、哪些作业没交、还剩多久 | **本 CLI**（一次命令，0.3 秒） |
| 导出待办清单成 markdown | **本 CLI** |
| 读某份作业的题目原文 | **本 CLI** |
| 批量喂给脚本/定时任务/看板 | **本 CLI**（`--json`） |
| 给作业暂存答案、上传附件 | 浏览器技能 `xuexitong` |
| 下载课件、查成绩、签到 | 浏览器技能 `xuexitong` |

**分工原则**：只读查询走 CLI，需要点击和写入的走浏览器。CLI 永远不提交任何东西。

## 安装

```bash
pip install cli-xuexitong        # 或 pip install -e ./cli（仓库内）
```

## 三步上手

```bash
# 1. 登录（AES 加密，cookie 落盘，之后免登录）
cli-xuexitong auth login -u 13800000000 -p '你的密码'
#    也可以用环境变量或账号文件：
#    XT_PHONE=... XT_PASSWORD=... cli-xuexitong auth login
#    cli-xuexitong auth login --account-file ./账号信息.md

# 2. 看课程
cli-xuexitong course list

# 3. 看作业
cli-xuexitong work list --all --status 未交
```

## 命令参考

### auth
| 命令 | 作用 |
|---|---|
| `auth login [-u 手机] [-p 密码] [--account-file F] [--force]` | 登录并保存 cookie |
| `auth status` | 当前是否已登录、手机号尾号、上次登录时间 |
| `auth logout` | 清除 cookie |

### course
| 命令 | 作用 |
|---|---|
| `course list [--refresh]` | 全部课程：name / courseId / clazzId / cpi / enc 状态 |
| `course find <关键词>` | 按名称或 ID 查课 |
| `course info <关键词>` | 单课详情 + enc 是否已缓存 |

### work
| 命令 | 作用 |
|---|---|
| `work list --course <课>` | 单门课的作业 |
| `work list --all [--status 未交]` | 扫全部已 seed 的课程 |
| `work show <workId> [--course <课>]` | 作业详情：题量/满分/分组/逐题题干/选项/已答内容 |
| `work export [--all] [--out F.md]` | 生成待办 markdown，返回文件路径 |
| `work due [--days N]` | 未交作业，按真实剩余时间升序（传 `--days N` 过滤 N 天内到期） |

### enc
| 命令 | 作用 |
|---|---|
| `enc list` | 已缓存的 enc 对 |
| `enc seed --url <work/list完整URL>` | 从地址栏完整 URL 一键提取并缓存 enc（推荐） |
| `enc seed --course <课> --stuenc X --enc Y` | 手动写入某门课的 enc（一次性） |
| `enc import <enc_map.json>` | 导入并合并 `chaoxing-mcp` 等已有 `enc_map.json` |
| `enc rm <课>` | 删除 |

### page / session
| 命令 | 作用 |
|---|---|
| `page <url>` | 用登录态抓任意 chaoxing 页面转文本（兜底逃生口） |
| `session list / show / rm` | 多账号 profile 管理 |

## enc 是什么，为什么要 seed

作业列表接口要求每门课带一对 `stuenc` / `enc` 参数。这对值对「课程 + 学生」是**固定**的，
但只能从浏览器里拿一次：

1. 浏览器打开该课程的**作业**标签页
2. 直接复制地址栏完整 URL（形如 `.../mooc2/work/list?courseId=..&stuenc=XXX&enc=YYY`）：
   ```bash
   cli-xuexitong enc seed --url "https://mooc1.chaoxing.com/mooc2/work/list?courseId=...&stuenc=XXX&enc=YYY"
   # 或手动传参：
   cli-xuexitong enc seed --course 高等数学 --stuenc XXX --enc YYY
   # 如果之前已用过 chaoxing-mcp，可直接整份导入：
   cli-xuexitong enc import ~/chaoxing-mcp/enc_map.json
   ```

seeded 一次，永久可用（`enc list` 可查）。没 seed 的课会被 `work list --all` 跳过并列在
`skipped` 里，不会静默漏掉。

## JSON 输出契约（agent 重点）

加 `--json`，stdout **只有一个 JSON 对象**：

```json
{"ok": true, "data": { ... }}
{"ok": false, "error": {"code": "not_found", "message": "...", "hint": "..."}}
```

进度信息走 stderr，不污染 stdout。

常用数据结构：

```jsonc
// course list
{"count": 38, "courses": [{"courseId":"...","clazzId":"...","cpi":"...","name":"...","teacher":"...","school":"...","url":"..."}], "enc_cached": ["..."]}

// work list
{"count": 25, "unsubmitted": 5, "items": [{"title":"...","status":"未交","remaining":"剩余2天","deadline":"2026-11-01 23:59","workId":"...","answerId":"...","url":"...","course":"...","courseId":"..."}], "skipped": []}

// work show
{"workId":"...","title":"...","meta":{"题量":"3","满分":"100"},"groups":["一. 单选题（共2题，60分）"],"questions":[{"qid":"501","no":"1","type":"单选题","stem":"...","options":[{"choice":"A","text":"...","selected":false}],"answer":"C"}],"url":"..."}
```

退出码：`0` 成功 / `1` 业务失败 / `2` 参数错误 / `3` 解析失败。

错误码：`not_logged_in`、`auth_failed`、`network_error`、`not_found`、`config_error`、`usage_error`、`parse_error`。

## 典型配方

```bash
# 今天还有哪些没交
cli-xuexitong --json work due | jq -r '.data.items[] | "\(.course)\t\(.title)\t\(.remaining)"'

# 导出周报
cli-xuexitong work export --all --out ./待办.md

# 取某份作业的全部题目给 agent 作答参考
cli-xuexitong --json work show 57098032 --course 数学 | jq '.data.questions'

# 交互模式（带补全和历史）
cli-xuexitong
```

## 纪律红线

1. **只读**。CLI 不提交作业、不保存草稿、不签到、不进考试。任何写入动作请走浏览器技能，并由用户手动确认。
2. **不碰凭据文件**。密码只从 `-p` / 环境变量 / 账号文件读取，不回显、不写日志（手机号只显示后四位）。
3. **不做答案判定**。`work show` 只把题目原文交出来，答题判断与审核权在人。

## 排错

| 现象 | 原因 / 处理 |
|---|---|
| `not_logged_in` | cookie 过期，`auth login --force` |
| `work list` 返回 0 条且课程在 `skipped` | 该课没 seed enc |
| `network_error` | 学习通 RST 首连是常态，已自动重试 4 次；仍失败检查网络 |
| 代理环境连不上 | 默认忽略系统代理（国内站点），需要时 `XT_TRUST_ENV=1` |
| Windows 控制台乱码 | 已强制 UTF-8 输出；若仍乱码 `chcp 65001` |
| 页面改版导致解析为空 | `work show --raw` 看全文；解析器在 `cli/cli_xuexitong/core/`，改一个函数即可 |
