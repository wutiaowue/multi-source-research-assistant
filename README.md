# 多源研报助手

[打开在线交互演示](https://wutiaowue.github.io/multi-source-research-assistant/)。演示使用浏览器内的样例数据，可以体验提问、追问、执行进度、报告预览及导出。附件仅展示文件名。实际研搜与文档解析可按下文启动本地版。

## 开发初衷

做行业调研时，资料经常散落在网页、业务数据库、知识库和手头的附件里。读扫描件和长文档、核对表格里的数字、整理口径，再把材料写成能分享的报告，这些步骤都要在不同工具中完成。多源研报助手把这些工作放进一个任务。输入问题，按需上传附件，点击发送或按 Enter 即可开始研搜。首问和追问都直接进入任务队列。

## 使用方式

- 可以直接在问题里限定来源和时间，例如「仅依据附件总结本季度风险」或「用 2026 年 10 月的公开月报和业务数据库核对销量」。Shift + Enter 或 Ctrl + Enter 可换行。
- 主智能体结合本轮问题、会话上下文和本轮附件判断研究意图。可先读附件，材料足够时直接写报告。需要补充证据时，通过 DeepAgents 的 `task` 按需委派网络搜索、数据库或知识库专家，也可同时使用多种来源。
- 后端按配置开放 Tavily、MySQL 和 RAGFlow。缺少配置或检索失败时，进度或报告会说明证据缺口。静态演示使用固定样例模拟这些步骤，不调用外部检索服务。
- 本地版通过 MinerU 云端解析 PDF、DOC 和 DOCX，用 pandas 分析 XLSX，直接读取 Markdown 和 TXT。WebSocket 推送进度，连接断开时自动轮询。可以取消当前任务，同一会话一次只执行一个任务。
- 提交接口仍为 `POST /api/tasks`。表单必填 `question`，附件用可重复的 `files` 字段，追问附带 `session_id`。旧客户端的 `sources` 和 `time_range` 字段会被忽略。

## 报告与历史

- 本地版在关键结论旁显示证据链接。网页打开检索命中的原始地址，PDF 打开原件的对应页，Excel 打开工作表并高亮引用的原始行。
- PDF 页码来自 MinerU 云端返回的结构化数据。Excel 行引用覆盖助手读取的前 20 条数据行。查询或汇总没有对应证据编号时，研报可用文字注明来源与局限。
- Markdown 导出中的附件证据使用站内路径。若需要在 PDF 中点击附件证据，在 `.env` 设置 `PUBLIC_BASE_URL` 为工作区的公开站点地址（例如 `http://127.0.0.1:5173`）。打开附件证据需要登录工作区，附件须仍存放在 `workspace-data/`。
- 本地版将问题、附件名、任务状态、报告正文和证据索引保存到 `workspace-data/history.sqlite3`，附件、解析结果和导出文件也保存在 `workspace-data/` 下。刷新后可恢复会话。后端重启会中断未完成的任务和智能体上下文，已完成的报告仍可查看和下载，继续研究需新建会话。
- 旧的 SQLite 记录和原浏览器里的历史仍可打开，包括带来源或时间范围的记录。静态演示的历史保存在浏览器中。
- 「数据口径检查」并列展示关键数字的原始单位、时间范围、统计口径、来源定义及证据。后端核对工具提供的来源片段，标记口径不一致、同口径数值冲突或证据不足。模型负责提取待比较项，来源缺项时保留核对提示。

## AI 日报

从侧栏进入「AI 日报」页面，可查看最新一期或选择历史日期。再次点击侧栏的「AI 日报」可继续此前的会话和草稿。数据来自 [AIHOT 日报](https://aihot.news/daily) 的[公开 API](https://aihot.news/agent?tab=api)。新闻只用接口明确给出的原文链接，缺少来源或链接时显示「来源待确认」。原始发布时间缺失时留空。公开静态演示内置标注过的样例。

本地任务每天北京时间 08:30（UTC 00:30）读取最新一期和最近 30 期的日期索引，分别带上已存的 ETag。项目通过 `workspace-data/daily.sqlite3` 保存最近一次成功的日报、日期索引和末次错误。失败时保留上次成功数据。打开历史日期时，服务端向 AIHOT 查询该期，短暂复用最近看过的一期并按上游缓存规则验证更新。这样可以查看历史期次，同时避免将上游内容积累为持久历史库。请按 [AIHOT 公开使用规则](https://aihot.news/terms) 在允许的本地、公益非商业或组织内部范围使用。公开镜像、批量再分发等用途需要事先取得书面授权。

**常驻后端**　在本地 `.env` 设置 `AI_DAILY_SCHEDULER=1` 并重启 FastAPI。服务在每日北京时间 08:30 抓取，晚启动会尝试补跑距启动最近的一个调度时段。共享同一 SQLite 文件的后端进程对同一时段只会执行一次。后端运行时无需打开网页。

**Windows 系统调度**　若 FastAPI 不常驻，将 `AI_DAILY_SCHEDULER` 保持为 `0`，使用有权注册计划任务的账号执行下列命令。任务由 Windows 调度，网页和 FastAPI 可以关闭。默认使用当前账号，需保持该账号已登录。需在注销后继续执行时，在任务计划程序中为任务配置有权读项目目录、写 `workspace-data/` 且能访问 AIHOT 的运行账号，选择「不管用户是否登录都要运行」。

```powershell
uv sync --locked
.\scripts\register-daily-news.ps1
Get-ScheduledTaskInfo -TaskName MultiSourceResearch-AIDaily
```

首次部署可在项目根目录手动抓取一次，也可在任务计划程序中手动运行已注册的任务。

```powershell
uv run --locked python -m app.daily_news
# 或 Start-ScheduledTask -TaskName MultiSourceResearch-AIDaily
```

手动命令成功返回 0，失败返回 1。遇到上游限流时按返回的 `Retry-After` 等待。之后启动项目，确认日报内容和最近成功抓取时间，也可用 `Invoke-RestMethod http://127.0.0.1:8000/api/daily` 检查。测试真实抓取时可用 `--data-dir` 指定隔离目录。对不运行常驻 Web 进程的平台，可将同一个命令加入平台的定时任务，设为每日 UTC 00:30，并让它与 API 使用同一持久卷。GitHub Pages 只发布样例演示，可在私有后端部署上述定时任务来接入真实数据。

## 目录结构

```text
app/
├── main.py                     FastAPI 入口、路由和生命周期
├── config.py                   根路径、.env 和 Settings
├── agent/
│   ├── llm.py, prompts.py, main_agent.py
│   └── subagents/              web.py, database.py, knowledge.py
├── api/                        tasks.py, files.py, health.py, history.py, daily.py
├── services/                   state.py, context.py, tasks.py, reports.py, daily.py
├── tools/                      tavily.py, mysql.py, ragflow.py, attachments.py
├── documents/                  attachments.py, mineru_cloud.py, reports.py
└── data_scope.py, evidence.py, history.py, voice.py, daily_news.py
frontend/src/
├── main.tsx, App.tsx, types.ts, styles.css, demo.ts
├── components/                 Composer.tsx, Sidebar.tsx, DailyNews.tsx, Conversation.tsx, ReportPreview.tsx
├── hooks/                      useTasks.ts, use-voice-input.ts
└── lib/                        api.ts, history.ts, report-format.ts, local-voice.ts, voice-processor.js
sql/                            MySQL 演示表
scripts/                        Windows 日报任务注册
tests/                          单元测试、集成测试和口径样例
workspace-data/                 SQLite 历史、报告、附件和语音模型
```

## 本地启动

项目的后端锁文件支持 Windows 和 Linux x86-64。准备 Python `3.13.14`、uv `0.13.13`、Node.js `24.23.0` 和 pnpm `12.26.0`。
Windows 默认查找微软雅黑、等线或黑体。可设置环境变量 `REPORT_FONT` 指定中文 TrueType 字体文件，例如 Noto Sans SC 的 TTF 文件。导出时会将使用的字形嵌入 PDF。

```powershell
Copy-Item .env.example .env
uv sync --locked
```

在 `.env` 填写 `DEEPSEEK_API_KEY` 才能运行研搜。按需配置 `TAVILY_API_KEY`、RAGFlow 地址与密钥，以及 MySQL 连接信息。`RAGFLOW_CHAT_ID` 可用于指定知识库聊天助手，留空时使用列表中第一个可用助手。

为 `APP_TOKEN` 设置独立的高强度随机值（可用 `uv run --locked python -c "import secrets; print(secrets.token_urlsafe(32))"` 生成），打开工作区时输入该值。命令行客户端通过 `X-App-Token` 请求头认证，`/api/health` 可直接访问。所有令牌持有者共享同一工作区及其历史。远程部署使用 HTTPS，让前端和后端通过同一个公开站点访问。将该站点的域名加入 `APP_ALLOWED_HOSTS`（逗号分隔，无端口），反向代理须保留公开请求的 `Host` 并向后端传递原始协议。

解析 PDF、DOC 和 DOCX 还需填写 `MINERU_API_TOKEN`。Token 在 [MinerU API 管理页面](https://mineru.net/apiManage/docs) 创建。助手读取这些附件时会将文件上传至 MinerU 云端，并保存返回的 Markdown 和结构化结果。项目用 HTTP 调用云端服务。

数据库专家查询 `monthly_sales`。使用管理员账号执行 [`sql/schema.sql`](sql/schema.sql) 可以建立演示表，再为项目使用的账号授予该表的 `SELECT` 权限。演示数据用于走通流程。

也可以用 Docker Compose 创建本地测试库。在 `.env` 设置单独的 `MYSQL_ROOT_PASSWORD`，运行 `docker compose up -d --wait db`。首次启动会导入示例表。端口只绑定本机，与 `MYSQL_PORT` 一致。通过 `docker compose exec db mysql -u root -p` 进入管理终端，创建研报助手所用的账号并对 `research.monthly_sales` 授予 `SELECT`，然后将这个只读账号的连接信息填入 `.env`。

在两个终端分别启动后端和前端。

```powershell
uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```powershell
cd frontend
pnpm install --frozen-lockfile
pnpm dev
```

打开 `http://127.0.0.1:5173`。

安装 [just](https://just.systems/man/en/) 后，可以用 `just dev-backend`、`just web`、`just test` 和 `just e2e` 执行同样的启动和测试命令。

`STREAM_DRAFT=1` 默认开启。研搜期间，对话会显示工具步骤和根智能体正在生成的文本，并标为「草稿 · 口径核对中」。工具调用会清空该轮草稿。完成口径核对后，对话显示收尾短句、摘要和「展开全文」。只有核对后的报告会写入历史和导出文件。需要关闭草稿时，在后端 `.env` 设置 `STREAM_DRAFT=0` 并重启服务。

首次使用本地语音输入前，运行 `uv run --locked python -m app.voice` 下载并校验约 21 MB 的普通话模型。允许浏览器使用麦克风后，音频会在运行项目后端的机器上实时转写，项目不保存录音。静态演示使用浏览器提供的语音识别功能。

如果后端端口被占用，可以用 `--port` 指定其他端口，并在启动 Vite 的终端将 `RESEARCH_BACKEND_PORT` 设置为同一端口。

## 验证

```powershell
uv run --locked python -m unittest discover -s tests -v
uv run --locked python -m tests.e2e
cd frontend
pnpm typecheck
pnpm build
pnpm build:demo
```

测试使用脚本模型驱动实际的 DeepAgents 委派，核对公网、纯附件、多专家、来源不可用和旧客户端提交的调用记录。集成测试还覆盖附件解析、进度、追问、取消、证据定位、报告下载和服务重启后的历史。Tavily、RAGFlow、MinerU 和 MySQL 默认使用测试响应。配置 `RESEARCH_TEST_MYSQL_PASSWORD` 后，集成测试改用 MySQL 测试库，可通过 `RESEARCH_TEST_MYSQL_USER` 和 `RESEARCH_TEST_MYSQL_PORT` 指定账号及端口。

口径检查的固定输入见 [`tests/fixtures/data_scope.json`](tests/fixtures/data_scope.json)，覆盖统计口径、时间和单位差异、证据缺项、同口径一致及同口径数值冲突。

在 `frontend` 运行 `pnpm build:demo` 可生成独立的静态演示，输出目录为 `frontend/dist-demo/`。

修改历史和任务接口的响应结构后，在 `frontend` 运行 `pnpm gen:types` 更新类型。该命令通过本地 uv 读取 OpenAPI，无需启动后端服务。

每次推送到 `main` 时，[部署静态演示](https://github.com/wutiaowue/multi-source-research-assistant/actions/workflows/deploy-demo.yml) 会自动执行类型检查和演示构建，成功后将 `frontend/dist-demo/` 发布到 GitHub Pages。也可以在该工作流页面选择 `main` 手动重新部署。无需再向 `gh-pages` 分支提交构建产物。

## 许可

本仓库自主编写的软件与随附文档采用 [MIT 许可](LICENSE)。第三方服务、内容、模型和字体的使用说明见 [NOTICE](NOTICE)。
