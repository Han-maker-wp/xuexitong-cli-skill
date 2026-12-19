# cli-xuexitong

学习通（超星）的命令行接口 —— 让 agent 用结构化命令而不是截图点击来使用学习通。

```bash
pip install -e .
cli-xuexitong auth login -u 13800000000 -p '***'
cli-xuexitong course list
cli-xuexitong work list --all --status 未交
cli-xuexitong --json work due
```

## 为什么是 CLI

GUI agent（截图 → 找坐标 → 点击）有三个结构性缺陷：像素级交互脆弱、依赖时序、界面一改就崩。
命令行接口反过来：结构化、确定性、可组合、`--help` 自描述。

本 CLI 不重实现学习通，而是**直接驱动网页版自己的 HTTP 接口**（登录 AES、课程列表、作业列表），
所以功能和网页一致，但输出是给程序看的。

## 架构

```
cli_xuexitong/
├── core/            协议与解析，无 CLI 依赖，可离线单测
│   ├── crypto.py    passport2 登录用的 AES-CBC
│   ├── session.py   cookie 持久化 / 重试 / 登录
│   ├── courses.py   课程列表 HTML 解析
│   ├── works.py     作业列表 + 详情页解析
│   ├── enc.py       每课 stuenc/enc 缓存
│   └── page.py      HTML → 文本
├── commands/        每个域一个 Click group
├── output.py        唯一输出契约：人类文本 或 {"ok": ...} JSON
├── paths.py         存储布局（项目模式 / 用户模式，多 profile）
└── cli.py           根命令 + REPL
```

分层规则：`commands/` 只依赖 `app.App`，`App` 只依赖 `core/`。解析逻辑全在 `core/`，
所以改版时只需改一个函数、跑一个测试。

## 存储布局

```
.xuexitong/                      # 项目模式：当前目录或任一父目录有它就用它
~/.xuexitong-cli/                # 用户模式（可用 XT_CLI_HOME 覆盖）
└── profiles/<name>/
    ├── cookies.json             # cookie jar
    ├── enc_map.json             # 每课 stuenc/enc（兼容 chaoxing-mcp 格式）
    ├── meta.json                # 手机号后四位、上次登录
    └── exports/                 # work export 生成的 markdown
```

一个命令一个进程也能用，因为状态在磁盘上。`--profile work` / `--profile school` 可隔离多账号。

## 测试

```bash
python -m pytest -q          # 94 tests, 全部离线
```

测试分两层：
- **解析层**（fixtures 驱动的纯函数测试）：课程 HTML、作业列表 HTML、作业详情 HTML。
  fixture 是从真实页面提取结构后脱敏的，保留了 `quit-course` 误匹配、`questionLi` 容器、
  textarea 里的 JS 模板这些真实坑。
- **命令层**（CliRunner）：`--json` 契约、错误码与退出码、profile 隔离、域名白名单。

不发网络请求，不需要账号。

## 设计约束

1. **只读**：没有 submit / save-draft / sign-in 命令。写入类操作留给浏览器技能。
2. **凭据不落日志**：密码只从参数/环境变量/账号文件读，手机号只显示后四位。
3. **不做优雅降级**：接口拿不到就报错并给下一步命令，不返回"看起来像成功"的空结果。
4. **输出可验证**：每个解析器都有 fixture 测试；页面改版会红一个测试，而不是静默出错。

## 已知边界

- 作业列表依赖每课一次性 seed 的 `stuenc`/`enc`，没 seed 的课会被跳过并明确列出。
- 作业详情页的题目容器支持 `div.questionLi` / `div.singleQuesId`（含旧版 `ul.Cy_ul` 与公式 `<img>`），若改版需同步 `core/works.py` 的解析器。
- 只覆盖网页版接口；手机端专属功能（如某些签到）不在范围内。
