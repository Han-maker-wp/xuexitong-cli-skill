# 学习通 CLI + Skill — AI Agent 的超星/学习通工具包

同一个仓库、同一套红线，两种形态：

- **CLI（`cli-xuexitong`）** — 确定性接口：查课程、查作业、看截止、读题目、导出待办。一条命令出结构化 JSON，不用浏览器、不会因为改版点空。
- **Skill（`skills/xuexitong`）** — 浏览器技能：AI 逐题作答并暂存、课件下载、成绩查询、签到辅助等需要点击和写入的操作。

> **分工一句话：只读走 CLI，写入走浏览器；提交权永远在人。**

---

## 🧩 Skill 侧能力

遵循 [Agent Skills 开放规范](https://agentskills.io) 的技能包(SKILL.md),让 AI Agent 熟练操作**网页版学习通**(i.chaoxing.com):

- 📋 **作业仪表盘**:遍历全部课程,汇总未完成作业与截止时间
- ✍️ **作业辅助作答**:AI 逐题作答单选/多选/判断/填空/简答/计算,**只暂存、绝不自动提交**,输出"答案审核单"由你审核后手动提交
- 📥 **课件资料下载**:一键拿到官网不给下载按钮的 PPT/PDF 直链
- 📊 **信息查询**:通知、成绩、章节进度、考试时间(只读)
- 🟡 **可选灰色功能**:视频任务点挂机、签到检测提醒(默认关闭,需你当场明确指令)

> **设计哲学:AI 只做辅助,提交权永远在人。**作业答案一律先暂存生成审核单,你看过、改过、自己点提交。

---

## ⚡ CLI：cli-xuexitong

同一份学习通，多了一层**确定性接口**：不截图、不点坐标、不做视觉定位，直接调网页版自己的 HTTP 接口，输出稳定 JSON。

```bash
pip install -e ./cli
cli-xuexitong auth login -u 13800000000 -p '***'
cli-xuexitong course list                    # 38 门课，含 teacher / enc 状态
cli-xuexitong work list --all --status 未交   # 未交作业 + 倒计时
cli-xuexitong work show 57098032 --course 数学 # 题目原文结构化（题号/题型/题干/已答）
cli-xuexitong work export --all               # 导出 markdown 待办
```

`--json` 输出 `{"ok": true, "data": ...}`，进度走 stderr，适合 agent 直接解析；无子命令进 REPL（带补全和历史）。

**三种用法怎么选**：

| 场景 | 用什么 |
|---|---|
| 查课、查作业、看截止、导出待办、读题目 | **CLI**（最快、最稳、可脚本化） |
| 暂存答案、上传附件、下载课件、签到 | **浏览器技能**（本仓库 `skills/xuexitong/`） |
| 把学习通接进 Claude Desktop 这类只认 MCP 的客户端 | [chaoxing-mcp](https://github.com/Han-maker-wp/chaoxing-mcp) |

CLI 是**纯只读**的：没有提交、没有暂存、没有签到。写入类操作仍然走浏览器技能，提交权始终在人。
细节见 [`skills/cli-xuexitong/SKILL.md`](skills/cli-xuexitong/SKILL.md) 与 [`cli/README.md`](cli/README.md)。

---

## 🔌 配套 MCP：chaoxing-mcp

如果只想要**秒查作业 / 盯截止日期**，连浏览器都不用开——配套的 [chaoxing-mcp](https://github.com/Han-maker-wp/chaoxing-mcp) 把学习通直接接进 AI 助手（标准 MCP 协议）：登录加密已逆向、cookie 持久化不掉线、查一次作业 0.3 秒。

**分工**：本 skill 负责完整流程（AI 作答、上传附件、暂存草稿），MCP 负责高频只读查询。"查作业"类请求优先走 MCP，其他操作照常走本 skill。

---

## 功能与风险分级

| 功能 | 风险 | 说明 |
|---|---|---|
| 作业/截止日期仪表盘 | 🟢 合规 | 只读查询（CLI 或浏览器技能均可） |
| 作业 AI 作答(暂存待审) | 🟢 合规 | 默认只点"暂时保存",提交永远由你手动完成 |
| 用户自备答案源(答案文件/自建接口,可选) | 🟡 灰色 | skill 不内置不爬取题库;接口你自己配,命中答案标注来源进审核单 |
| 课件资料下载 | 🟢 合规 | 官方接口,只是没有按钮 |
| 通知/成绩/进度/考试时间查询 | 🟢 合规 | 只读 |
| 视频任务点挂机 | 🟡 灰色 | 默认关闭;仅真实浏览器 1 倍速播放,不伪造协议;教师后台可见过程数据 |
| 签到检测+跨课程监控提醒 | 🟢 合规 | 只提醒;支持轮询监控(2 小时窗口、最新优先启发式) |
| 普通/手势签代点、签到码代填 | 🟡 灰色 | 用户明确指令;签到码由用户提供,不猜码 |
| 拍照/位置/二维码签到代操作 | 🟡 灰色 | 仅当**用户本人提供证据**(自己的照片/自取坐标/现场 enc)时代为提交;**agent 永不自行伪造证据** |
| agent 自动伪造签到证据(自选照片/坐标/猜码) | 🔴 拒绝 | 红线,无例外 |
| 进入有监考的正式考试 | 🔴 拒绝 | 红线,无例外 |
| 自动提交作业/考试 | 🔴 拒绝 | 红线,无例外 |
| 内置或爬取题库 | 🔴 拒绝 | 不做 |

## 真机验证状态(2026-09,真实学生账号)

| 模块 | 状态 |
|---|---|
| 登录检测/账密登录(无验证码) | ✅ 已验证 |
| 课程列表提取(42 门课) | ✅ 已验证 |
| 作业仪表盘(17 门课扫描,状态/截止/倒计时解析) | ✅ 已验证 |
| 题目提取(真实试卷 10 题:单选/判断/计算/公式图片/已答回显) | ✅ 已验证 |
| 答案回填匹配(按字母/文本定位选项) | ✅ 干跑验证 |
| 暂存→回读验证 | ✅ 流程就绪(实测当日无开放中的作业,机制与已交作业回显逻辑同源) |
| 资料直链(302→CDN) | ✅ 直链已验证;文件落盘依赖浏览器工具 |
| 活动/签到列表检测(进行中/已结束) | ✅ 已验证 |
| 视频任务点定位(章节树→knowledgeid→卡面) | ✅ 已验证 |

## 安装

技能本体在 [`skills/xuexitong/`](skills/xuexitong/),把**这个目录**拷进你的 Agent 客户端技能目录即可:

| 客户端 | 技能目录(全局) |
|---|---|
| ZCode | `~/.agents/skills/` |
| Claude Code | `~/.claude/skills/` |
| Codex CLI | `~/.agents/skills/`(也读 `~/.codex/`;**拷贝**,不要软链接,有已知 bug) |
| Trae | `~/.trae/skills/`(Windows: `%userprofile%\.trae\skills`;也兼容 `.agents/skills/`) |
| CodeBuddy(腾讯) | 项目内 `.codebuddy/skills/` |
| Hermes Agent | `~/.hermes/skills/` |
| 其他遵循 Agent Skills 规范的客户端 | 找到其 skills 目录整目录拷入 |

```bash
# 通用安装(以 ZCode 为例)
git clone https://github.com/Han-maker-wp/xuexitong-cli-skill.git
mkdir -p ~/.agents/skills
cp -r xuexitong-cli-skill/skills/xuexitong ~/.agents/skills/
```

**插件市场方式**(Claude Code / ZCode):

```
/plugin marketplace add Han-maker-wp/xuexitong-cli-skill
/plugin install xuexitong-cli-skill
```

> 前置条件:客户端里要有一个能操作浏览器的工具(browser-use / chrome-devtools MCP / Playwright MCP 任一),动作映射见 [`references/browser-adapters.md`](skills/xuexitong/references/browser-adapters.md)。登录用你自己的浏览器会话,本技能**不做协议逆向、不碰密码加密**。

## 使用示例(装好后直接对 Agent 说)

```text
看看我学习通有什么作业要交
把数学建模实践的课件全部下载下来
做一下大学数学C第1章的作业,答案先暂存我来检查
查一下我这学期各科成绩和章节进度
有签到吗?帮我盯着,开始了提醒我   ← 只提醒
这个拍照签到帮我交了,照片用我桌面这张  ← 灰色:用你本人照片代传
把第3章的视频挂完                   ← 灰色功能,需再次确认
```

## 工作原理

1. **复用真实登录态**:在你已登录的浏览器里操作,不逆向协议、不模拟加密登录——免验证码、不会因前端改版失效。
2. **跨域 iframe 导航**:学习通页面全是跨域 iframe,技能内置了实测校准的导航地图(课程入口、作业/资料/章节/活动各标签的 iframe 结构)。
3. **脚本化提取/回填**:`scripts/` 提供实战校准的页面脚本与答案源工具(课程清单/作业列表/题目提取/答案回填/可选答案源),选项按字母与显示文本匹配(平台会把 data 属性随机化),UEditor 富文本走 `setContent+sync`。
4. **29 条踩坑速查**:加密字体、公式图片、频率限制、渲染假死等实测坑全记录在 [`references/pitfalls.md`](skills/xuexitong/references/pitfalls.md)。

## 免责声明

- 本项目**仅供学习交流与技术研究所用**,与超星官方无任何关联。
- 使用前请了解并遵守你所在学校的规定与《学习通用户协议》。作业代答可能违反学术诚信要求;视频挂机、代签到属违反平台规则的行为,有**进度清零、封号、学术处分**风险,超星曾对自动化项目发出律师函。相关灰色功能默认关闭,启用后的后果由使用者自行承担。
- 本项目不提供、不内置、不爬取任何题库;AI 生成的答案可能出错——**这也是默认不自动提交、必须人工审核的原因**。
- 请勿将本技能用于有监考的正式考试。

## 已知限制

- 学习通页面改版可能导致选择器失效(技能内已附现场探测与自纠方法,欢迎提 Issue/PR 回报新结构)。
- 资料下载的文件落盘依赖浏览器工具;部分教师会关闭文件下载权限(`download` 字段为 null),此时无法下载。
- 数学公式的题面/选项是图片渲染,需要多模态读题;加密字体(`font-cxsecret`)同理。

## 致谢 / 参考

调研中参考了社区公开项目与文档:[OCS 网课助手](https://github.com/ocsjs/ocsjs)、[Samueli924/chaoxing](https://github.com/Samueli924/chaoxing)(活跃维护的协议版,其"覆盖率不足只保存""关闭任务点处理策略"等产品思路被本项目借鉴)、[LangHY/chaoxing-exam](https://github.com/LangHY/chaoxing-exam)(考试页选择器/原生点击链/看想分离读题/重做复盘等大量实测细节的来源)、[cxOrz/chaoxing-signin](https://github.com/cxOrz/chaoxing-signin)(签到监控启发式、拍照签云盘机制、位置签到自带坐标的设计来源)、[Agent Skills 规范](https://agentskills.io) 等。本项目与它们不同之处:**不刷协议、不做题库、人在回路**。

## License

MIT
