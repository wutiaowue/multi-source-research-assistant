# 多源研报助手

[打开在线交互演示](https://wutiaowue.github.io/multi-source-research-assistant/)。演示使用浏览器内的样例数据，可以体验提问、追问、执行进度、报告预览及导出。附件仅展示文件名。实际研搜与文档解析可按下文启动本地版。

## 开发初衷

做行业调研时，资料经常散落在网页、业务数据库、知识库和手头的附件里。读扫描件和长文档、核对表格里的数字、整理口径，再把材料写成能分享的报告，这些步骤都要在不同工具中完成。多源研报助手把这些工作放进一个任务。输入调研问题、选择资料来源并上传附件，即可查看执行进度、追问已有结论，并下载 Markdown 或 PDF 研报。

## 首版功能

- 一个主智能体按需调度三个专家，分别使用 Tavily、MySQL 和 RAGFlow。
- MinerU 云端读取 PDF、DOC 和 DOCX，pandas 分析 XLSX。Markdown 和 TXT 以文本读取。
- WebSocket 推送进度。可在同一会话追问、取消当前任务和下载两种格式的报告。
- 会话历史保存在当前浏览器。后端重启后仍能查看历史对话和下载已有研报，续问需要新建会话。附件、解析结果和报告保存在本地 `workspace-data/`。

## 第二版开发

- 提交问题后先确认研究计划。可编辑问题、勾选资料来源并指定时间范围，确认后开始调研。时间范围留空时，沿用问题中的要求。
- 本地版的新研报可在关键结论旁显示证据链接。网页打开检索命中的原始地址，PDF 打开原件的对应页，Excel 打开工作表并高亮引用的原始行。
- PDF 页码来自 MinerU 云端返回的结构化数据。Excel 行引用覆盖助手读取的前 20 条数据行。查询或汇总没有对应证据编号时，研报可用文字注明来源与局限。
- Markdown 和 PDF 导出保留证据链接。打开附件证据时，需要原服务地址可访问，且附件仍存放在 `workspace-data/`。
- 本地版从 `workspace-data/history.sqlite3` 读取会话历史。新任务的问题、已选来源、时间范围、状态、报告正文和证据索引保存在 SQLite，PDF 和附件保存在同目录下。刷新页面或后端重启后，可从左侧打开已完成的报告。后端重启会中断未完成的任务和智能体上下文，追问时请新建会话。升级前的浏览器历史仍可在原浏览器中查看。
- 新研报的「数据口径检查」并列展示关键数字的原始单位、时间范围、统计口径、来源定义及证据。后端核对工具提供的来源片段，标记口径不一致、同口径数值冲突或证据不足。模型负责提取待比较项，来源缺项时保留核对提示。

## 本地启动

项目的后端锁文件面向 Windows x64。准备 Python `3.13.14`、uv `0.13.13`、Node.js `24.23.0` 和 pnpm `12.26.0`。
PDF 导出需要微软雅黑、等线或黑体中的一种。导出时会将使用的字形嵌入 PDF。

```powershell
Copy-Item .env.example .env
uv sync --locked
```

在 `.env` 填写 `DEEPSEEK_API_KEY` 才能运行研搜。按需配置 `TAVILY_API_KEY`、RAGFlow 地址与密钥，以及 MySQL 连接信息。`RAGFLOW_CHAT_ID` 可用于指定知识库聊天助手，留空时使用列表中第一个可用助手。

解析 PDF、DOC 和 DOCX 还需填写 `MINERU_API_TOKEN`。Token 在 [MinerU API 管理页面](https://mineru.net/apiManage/docs) 创建。助手读取这些附件时会将文件上传至 MinerU 云端，并保存返回的 Markdown 和结构化结果。项目用 HTTP 调用云端服务。

数据库专家查询 `monthly_sales`。使用管理员账号执行 [`sql/schema.sql`](sql/schema.sql) 可以建立演示表，再为项目使用的账号授予该表的 `SELECT` 权限。演示数据用于走通流程。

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

首次使用本地语音输入前，运行 `uv run --locked python -m app.voice` 下载并校验约 21 MB 的普通话模型。允许浏览器使用麦克风后，音频会在运行项目后端的机器上实时转写，项目不保存录音。静态演示使用浏览器提供的语音识别功能。

如果后端端口被占用，可以用 `--port` 指定其他端口，并在启动 Vite 的终端将 `RESEARCH_BACKEND_PORT` 设置为同一端口。

## 验证

```powershell
uv run --locked python -m unittest tests.test_data_scope
uv run --locked python -m tests.e2e
cd frontend
pnpm typecheck
pnpm build
```

集成测试使用脚本模型和 Tavily、RAGFlow、MinerU 云端测试响应，覆盖智能体委派、附件解析、进度、追问、取消和报告下载。
口径检查的固定输入见 [`tests/fixtures/data_scope.json`](tests/fixtures/data_scope.json)，覆盖统计口径、时间和单位差异、证据缺项、同口径一致及同口径数值冲突。

在 `frontend` 运行 `pnpm build:demo` 可生成独立的静态演示，输出目录为 `frontend/dist-demo/`。
