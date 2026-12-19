# TEST.md — cli-xuexitong

测试策略：**解析层用 fixture 做纯函数测试，命令层用 CliRunner 测契约。全程不发网络请求。**

## 怎么跑

```bash
cd cli
python -m pytest -q
```

```
98 passed
```

仓库根目录另有浏览器脚本单测（Node 20+ 内置 `node:test`，零依赖）：

```bash
node --test tests/test_skill_scripts.js   # 21 passed
```

## 分层

| 层 | 文件 | 测什么 | 数量 |
|---|---|---|---|
| 解析 | `tests/test_courses.py` | 课程列表 HTML → 结构化课程 | 6 |
| 解析 | `tests/test_works.py` | 作业列表 / 详情页 → 结构化作业与题目 | 13 |
| 存储 | `tests/test_enc.py` | enc 缓存增删查、多 profile 隔离、兼容旧格式 | 7 |
| 基础 | `tests/test_core_utils.py` | AES 往返、HTML→文本、账号文件解析、CJK 表格对齐 | 14 |
| 命令 | `tests/test_cli.py` | `--json` 契约、错误码、退出码、域名白名单 | 15 |
| 回归与安全 | `tests/test_improvements.py` | `XT_CLI_HOME` 隔离、逐跳重定向 SSRF 防护（含登录）、URL 查询参数防实体破坏（含 `&#X26;`/`&#38;`）、紧凑/跨行密码解析、多空填空与 `<textarea>` RCDATA HTML 清洗、enc 空白/损坏/导入校验、`--timeout` / `--profile` / `session rm` 校验、截止排序与 `--days`、REPL | 43 |
| 浏览器脚本 | `tests/test_skill_scripts.js` | `answer_source.js` 校验与 JSON 解析（含单选数字 `0`/`1` 与非对象防护）、`list_works.js` / `list_courses.js`（含 `mooc2-ans`/apex/端口/`javascript:` 链接与伪造域名拦截）、`extract_questions.js`（`.mark_name` 题干与词边界选中校验）、`fill_answers.js` 精确优先级、`num_option` 词边界校验与空值/空 HTML 防护 | 21 |

## fixture 里的真实坑

fixture 从真实页面提取结构后**脱敏**（课程名/题目全部替换），但刻意保留了三处会踩的坑：

1. **`<li class="quit-course">` 被误判为课程卡片**
   早期用 `\bcourse\b` 匹配 class，`-` 也是单词边界，于是每张卡片被"退课"按钮切成两半，
   课程名丢失、只剩 `course-<id>` 占位符。fixture 保留了 `quit-course` 节点，
   `test_names_are_real_not_placeholders` 专门守这条。

2. **题目容器是 `div.questionLi` 而不是 `li`**
   详情页的题目不是列表项，`<li>` 假设导致解析出 0 道题。fixture 用真实容器名。

3. **`<textarea>` 里装的是编辑器 JS 模板**
   未作答的题目，textarea 的默认值是 `var wordNum = ""; if (wordNum == "") {...}`。
   直接取文本会把 JS 当答案。`_clean_answer()` 过滤，`test_detail_answers` 断言为空。

另外还覆盖：属性顺序变化、相对 URL 归一化、重复 workId 去重、`已过期` 状态、缺失教师字段。

## 端到端验证（人工，需要真实账号）

自动化测试不碰网络，所以另做了一次真实账号验证（2026-10-21）：

| 步骤 | 结果 |
|---|---|
| `auth login --account-file 账号信息.md` | ✅ 登录成功，12 cookies 落盘，手机号仅显示后四位 |
| `course list` | ✅ 38 门课，课程名/教师全部正确，0 个占位符 |
| `enc list` | ✅ 导入 chaoxing-mcp 的 10 条 enc，格式兼容 |
| `work list --all` | ✅ 扫 10 门课，25 条作业，状态/倒计时/workId 正确 |
| `work show <id>` | ✅ 题目、题型、分组、meta 正确；未答题目标注"未作答" |
| `work export --all` | ✅ 生成 markdown，5 条未交 / 10 条已交，缺 enc 的课单列 |
| REPL（管道输入） | ✅ 多命令连续执行，profile 状态保持 |

> 验证过程中发现并修掉的真实缺陷：课程名解析丢失（`quit-course` 误匹配）、
> 作业详情正文被 500 字符弹窗模板淹没（改为按容器切片）、题目容器假设错误（`li` → `div.questionLi`）、
> REPL 传错 `--project` 导致读不到 cookie。这些都在上面的测试里补了回归用例。
