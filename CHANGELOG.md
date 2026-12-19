# 更新日志

## 2.1.0 (2026-12-19)

质量、安全与体验全面加固（CLI + 浏览器技能脚本 + CI）：

- **路径与离线测试隔离**：修复 `XT_CLI_HOME` 被父目录 `.xuexitong/` 覆盖的问题；无 cookie 时 `is_logged_in()` 立即短路返回 `False`，避免冗余网络请求
- **安全加固**：`page` / `work show` 与会话请求（含登录）改用严格 `urlparse` 域名白名单 + **逐跳预检重定向**（跟随 `Location` 前拦截外部域名 SSRF，同时按主机名判定 `passport2` 避免查询串误判）；`cookies.json` 原子写入并设 `0600` 权限且加载时跳过损坏非 dict 项；修复 `session rm`、全局 `--profile` 与 `--timeout <= 0` / 非有限值校验；修复账号 Markdown 紧凑表格行（`|密码|secret|`）误吞尾部 `|` 及空行跨行捕获下一行文本的问题
- **作业解析与截止排序**：修复 `normalize_url` / `parse_enc_url` / 图片 `src` 对 `&times=`、`&para=`、`&reg=` 等查询串的 HTML5 实体破坏（并兼容 `&#38;`/`&#x26;`/`&#X26;`）；`work show` 补充选择题/判断题/多空填空 `<textarea>` 全量提取、RCDATA 转义 UEditor HTML（如 `&lt;p&gt;&lt;br/&gt;&lt;/p&gt;`）清洗与不等式/泛型保护、旧版 `ul.Cy_ul` 词边界选中校验与公式 `<img>` 提取，修复嵌套 `questionLi`/`singleQuesId`、`Zy_TItle` 题干、嵌套 `clearfix`/`eidtDiv`、数字开头题干（如 `2024年`/`1.5倍速`）与无 `mark_table` 预览页解析；`work due` 按真实剩余分钟排序（支持 `分`/`时` 简写）、生效 `--days N` 过滤并在存在跳过/失败课程时明确告警；`work export` 原子写入、转义表格 `|` 且不漏列全状态
- **enc 一键配置**：新增 `enc seed --url <work/list URL>` 自动解析参数与 `enc import <enc_map.json>` 无缝迁移 `chaoxing-mcp` 缓存；修复离线 `enc list`/`rm`/数字 `seed` 触发交互登录、缺 `--stuenc`/`--enc` 时先触发登录、写入非法非数字 key、空白参数/导入空白 key 绕过校验及损坏非 dict 条目导致崩溃的问题
- **REPL 与凭据优先级**：修复 `--account-file` 被环境变量覆盖的问题；REPL 保留全局参数、修复管道模式 `xt>` 污染 JSON 输出、修复仅输 `--json` 触发递归 REPL，并在 `auth`/`session` 命令后刷新登录指示
- **浏览器脚本修复**：修复 `fill_answers.js` 选中校验正则误把 `num_option` 匹配为 `on` 导致的假阳性恒真 bug；修复 `fill_answers.js` / `extract_questions.js` / `answer_source.js` 选项正则误截断 `C`/`CPU`/`Dijkstra` 等首字母及非 `h3` 的 `.mark_name` 题干漏匹配问题；修复 `extract_questions.js` / `fill_answers.js` 题干内 `<ul><li>` 误判为选项、词边界选中判断、填空题 `null`/不足数组误清空旧值及主观题 `null`/纯空白/空 HTML（`<p><br></p>`）污染问题；修复 `fill_answers.js` 三级匹配优先级（防 `"1"` 误点 `"10"` / `"对"` 误点 `"不对"`）、数字 `0` 填空/计算题被清空及 `singleQuesId`/`名词解释题` 兼容；修复 `answer_source.js` 单选数字 `0`/`1` 误拒、单选多字母漏放、`{"answer": null}` 被转成 `"null"`、非对象 JSON/原型键防护、空白关键词误匹配及本地命中冗余 1s 休眠；修复 `list_works.js` `javascript:` 链接污染与 `onclick` 兜底、裸域名（放宽至任意 `*.chaoxing.com` 含根域与端口）/`//` URL 拼接、`list_courses.js` 兼容 `mooc2-ans.chaoxing.com`、拦截伪造域名与旧版 `classId`
- **自动化测试与 CI**：新增 43 个 CLI 回归测试（共 98 项）与 21 个 Node 脚本测试，升级 GitHub Actions 至 Node 24 原生 action 版本（零弃用告警）

## 2.0.1 (2026-10-21)

项目改名：`xuexitong-skill` → **`xuexitong-cli-skill`**（学习通 CLI + Skill）。

- 仓库 slug 改为 `xuexitong-cli-skill`（GitHub 仓库名不允许 `+`，显示名用「学习通 CLI + Skill」）
- README 结构重写：开头先讲 CLI / Skill 双形态与分工，再分节展开
- `.claude-plugin/plugin.json`、`.zcode-plugin/plugin.json` 的 name/homepage 同步更新，版本对齐 2.0.0
- 所有 homepage、clone 地址、marketplace 命令更新到新 slug

## 2.0.0 (2026-10-21)

新增 **cli-xuexitong**：学习通的 agent 原生命令行接口，把"截图点击"换成"结构化命令"。

- 七层命令树：`auth` / `course` / `work` / `enc` / `page` / `session` / REPL
- 直接驱动网页版真实接口（passport2 AES 登录、courselistdata、mooc2/work/list），不重实现功能
- 统一输出契约：`--json` 永远返回单个 `{"ok": true|false, ...}`，进度走 stderr；退出码 0/1/2/3 分级
- 状态落盘：`profiles/<name>/` 存 cookie、enc 缓存、导出；支持项目模式（`.xuexitong/`）与多账号 profile
- `work show` 结构化解析作业详情：题量/满分/分组/逐题题干/已答内容，自动剔除编辑器 JS 模板
- `work export` 生成 markdown 待办清单；`work due` 按截止时间排序
- 55 个离线测试（fixtures 驱动，不发网络请求），覆盖真实踩坑点：`quit-course` 误匹配、`questionLi` 容器、textarea 里的 JS
- 配套 `skills/cli-xuexitong/SKILL.md`，明确与浏览器技能的分工：只读走 CLI，写入走浏览器
- **红线不变**：CLI 纯只读，无提交/暂存/签到命令

## 1.3.0 (2026-09-12)

可选答案源模块(借鉴 Samueli924/chaoxing 的答案源架构,独立实现):

- 三层答案源优先级:用户答案文件(`my-answers.json`)→ 用户自配 HTTP 接口(兼容 tikuAdapter 格式)→ AI 推理
- 新增 `scripts/answer_source.js`:题面清洗(去题号/分值后缀)、本地缓存、判断题同义词归一(对/正确/√/true…)、题型-答案一致性校验(单选混入判断字面/多段答案即弃用)、接口限速
- 审核单标注每题答案来源与 `命中 N/M` 覆盖率统计
- **红线不变**:skill 不内置、不爬取、不分发任何题库;接口由用户自备,结果只进审核单

## 1.2.0 (2026-09-12)

吸收 2026 年仍活跃的社区项目实测经验(Samueli924/chaoxing、LangHY/chaoxing-exam、ocsjs):

- 题目提取兼容**考试页容器** `div.singleQuesId` 与题型标签 `.newZy_TItle`(此前只认作业页 questionLi)
- 回填点击改为**选项行原生点击**(span.parentElement.click(),LangHY 40/40 实测最稳),并加已选中防 toggle 保护
- 作答策略引入**"看想分离"读题法**(视觉只转录、推理单独做,实测显著降错率)
- 新增"提交与复盘"节:用户授权提交后读取标准答案生成错题复盘,重做需再次授权(人在回路版满分机制)
- 挂机遇关闭任务点:默认跳过汇报,重试≤3 次(借鉴 Samueli924 notopen 策略)
- 踩坑表扩至 29 条:新增 #popok jQuery 绑定、frame 懒加载 JS 就绪验证、填空格式敏感、重做后 frame 重定位、2025 滑块验证码交人工等

## 1.1.0 (2026-09-12)

签到模块 v2(吸收 [cxOrz/chaoxing-signin](https://github.com/cxOrz/chaoxing-signin) 的功能设计):

- 新增跨课程签到**监控模式**:轮询全部课程活动页,2 小时窗口、多活动取最新的启发式
- 签到代操作细化为逐类型流程:手势签(九宫格真实滑动)、拍照签(用户本人照片+云盘 0.jpg 机制)、位置签(用户自取坐标+地址)、二维码(enc 转述与旋转码限制说明)
- 红线措辞精化:**agent 永不自行伪造证据**(不自选照片/坐标/不猜码),用户本人提供证据+当场指令才代操作
- README 风险分级表相应调整,致谢补充

## 1.0.0 (2026-09-12)

首发版本。

- 作业仪表盘:全课程扫描,未完成+截止时间汇总
- 作业辅助作答:题目提取(单选/多选/判断/填空/简答/计算,支持公式图片与加密字体兜底)→ AI 作答 → 回填 → 只暂存 → 答案审核单
- 课件资料下载(downloadData 直链,真机验证)
- 通知/成绩/章节进度/考试时间只读查询
- 灰色模块(默认关闭):视频任务点挂机、签到检测提醒
- 真机校准:2026-09 泛亚新版课程模板(interaction 入口、frameLocator 跨域读写、work/list、dowork 新 DOM、22 条踩坑)
- 多客户端兼容:Claude Code / ZCode / Codex / Trae / CodeBuddy / Hermes,frontmatter 仅用 Agent Skills 标准字段
- 双插件市场清单(.claude-plugin / .zcode-plugin)
