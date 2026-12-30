"""Run the production API against a scripted model and external search fixtures."""

import asyncio
import json
import os
from dataclasses import replace

import httpx
import pandas as pd
from docx import Document
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
from langchain_core.outputs import ChatGenerationChunk
from reportlab.pdfgen.canvas import Canvas

from app.agent.main_agent import build_agent
from app.config import ROOT, Settings
from app.main import create_app

TEST_ROOT = ROOT / ".integration-check" / "e2e"


class Model(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self.bind(**kwargs)

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        last = messages[-1]
        if "取消测试" in last.text:
            await asyncio.sleep(8)
        if last.text.endswith("研究问题：生成 2026 年 10 月国内零售销量持久化测试研报"):
            assert "本轮附件：样例.docx, 扫描样例.pdf, 销量.xlsx" in last.text
            assert "本轮允许使用的来源" not in last.text
        if last.text.endswith("研究问题：请复核"):
            assert "本轮附件：无" in last.text
            assert "会话已有附件：样例.docx, 扫描样例.pdf, 销量.xlsx" in last.text
            assert any("联调样例研报" in message.text for message in messages[:-1])
        if isinstance(last, ToolMessage):
            expected = {
                "search_web": "公开样例",
                "search_knowledge": "口径为国内零售",
                "read_uploaded_file": {
                    "read-word": "口径 173", "read-pdf": "PDF 527", "read-excel": "25",
                }.get(last.tool_call_id),
                "lookup_monthly_sales": "2400",
            }.get(last.name)
            if expected:
                assert expected in last.text, f"{last.name} did not return fixture data"
            if last.name == "search_web":
                assert "[[E1]]" in last.text
            if last.name == "search_knowledge":
                chunk = json.loads(last.text)["references"]["chunks"][0]
                assert chunk["citation"].startswith("[[M")
                assert "2026 年 10 月国内零售量 8000 辆" in chunk["content"]
            if last.tool_call_id == "read-pdf":
                assert "[[E2]] 第 2 页" in last.text
            if last.tool_call_id == "read-excel":
                assert "第 3 行 [[E5]]" in last.text, last.text
        return self._generate(messages, stop, **kwargs)

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        if "取消测试" in messages[-1].text:
            yield ChatGenerationChunk(message=AIMessageChunk(content="# 取消前的临时草稿"))
            await asyncio.sleep(8)
            return
        result = await self._agenerate(messages, stop, run_manager, **kwargs)
        message = result.generations[0].message
        async for chunk in stream_message(message):
            yield chunk


async def stream_message(message):
    if message.tool_calls:
        yield ChatGenerationChunk(message=AIMessageChunk(
            content=message.text, tool_calls=message.tool_calls, additional_kwargs=message.additional_kwargs,
        ))
        return
    text = message.text
    for start in range(0, len(text), 80):
        await asyncio.sleep(0.12)
        yield ChatGenerationChunk(message=AIMessageChunk(content=text[start:start + 80]))
    yield ChatGenerationChunk(message=AIMessageChunk(content="", usage_metadata=message.usage_metadata))


def call(name, call_id, **args):
    return AIMessage(content="", tool_calls=[{"name": name, "id": call_id, "args": args}])


def factory(settings, checkpointer):
    responses = [
        call("task", "delegate", description="查询公开信息", subagent_type="web-research"),
        call("search_web", "search", query="示例月报"),
        AIMessage(content="公开资料测试结果 [[E1]]",
                  usage_metadata={"input_tokens": 80, "output_tokens": 20, "total_tokens": 100}),
        call("task", "ask-db", description="查询 2026 年 10 月销量", subagent_type="database-research"),
        call("lookup_monthly_sales", "query", start_month="2026-10", end_month="2026-10"),
        AIMessage(content="业务表格测试结果"),
        call("task", "ask-rag", description="查询销量口径", subagent_type="knowledge-research"),
        call("search_knowledge", "retrieve", question="销量口径是什么？"),
        AIMessage(content="知识库测试结果"),
        call("read_uploaded_file", "read-word", filename="样例.docx"),
        call("read_uploaded_file", "read-pdf", filename="扫描样例.pdf"),
        call("read_uploaded_file", "read-excel", filename="销量.xlsx"),
        AIMessage(content=(
            "# 联调样例研报\n\n"
            "**资料来源**：公开资料、业务数据库、知识库\n"
            "**统计口径：** 国内零售，详见附件。\n"
            "**重要局限（请先阅读）**：联调样例。\n"
            "- 只展示一个月的数据。\n\n"
            "## 核心结论\n\n"
            "**销量**：见下表。\n"
            "**口径**：与附件一致。\n\n"
            "- 已核对附件与业务数据库的销量。\n"
            "- 统计口径有差异，数值分别列示。\n\n"
            "公开资料 [[E1]]、扫描件 [[E2]]、原始行 [[E5]]。未知编号 [[E999]]。\n\n"
            "| 月份 | 销量 |\n|---|---:|\n| 10 月 | 42 |\n\n"
            "```scope-check\n"
            '[{"group":"甲车企销量","value":"12000","unit":"辆","period":"2026-10","basis":"全球交付量",'
            '"definition":"全球市场向客户交付的车辆数量","evidence":"E1"},'
            '{"group":"甲车企销量","value":"8000","unit":"辆","period":"2026 年 10 月","basis":"国内零售量",'
            '"definition":"中国境内终端消费者的购车数量","evidence":"E2"}]\n```'
        ), usage_metadata={"input_tokens": 300, "output_tokens": 100, "total_tokens": 400}),
        AIMessage(content="# 追问结果\n\n已复核。[[E2]]"),
        AIMessage(content=(
            "【直接回答】\n毛利率是毛利占营业收入的比例。\n\n"
            "## 计算依据\n\n- 营业收入扣除营业成本可得毛利。\n- 用毛利除以营业收入得到毛利率。\n\n"
            "现有证据不足以核实具体业务的成本明细。"
        )),
    ]
    return build_agent(settings, checkpointer, model=Model(responses=responses))


class KnowledgeFixture:
    id = "fixture"

    @staticmethod
    def complete(path, *, json):
        assert path == "/chat/completions"
        assert json == {
            "chat_id": "fixture",
            "messages": [{"role": "user", "content": "销量口径是什么？"}],
            "store_history_messages": False,
            "stream": False,
        }
        return httpx.Response(200, request=httpx.Request("POST", "http://fixture.invalid"), json={
            "code": 0, "data": {"answer": "口径为国内零售。", "reference": {"chunks": [{
                "document_name": "销量口径手册",
                "content": "2026 年 10 月国内零售量 8000 辆，指中国境内终端消费者的购车数量。",
            }]}},
        })


TEST_TOKEN = "workspace-test-token"
AUTH_HEADERS = {"X-App-Token": TEST_TOKEN}
TEST_PUBLIC_URL = "https://research.invalid"


def make_app(data_dir=TEST_ROOT / "data"):
    TEST_ROOT.mkdir(parents=True, exist_ok=True)
    settings = replace(
        Settings.load(), app_token=TEST_TOKEN, allowed_hosts=("testserver", "localhost", "127.0.0.1"),
        public_base_url=TEST_PUBLIC_URL,
        deepseek_key="fixture", tavily_key="fixture",
        ragflow_key="fixture", ragflow_url="http://fixture.invalid",
        mineru_token="mineru-fixture",
        mysql_port=int(os.getenv("RESEARCH_TEST_MYSQL_PORT", "3307")),
        mysql_user=os.getenv("RESEARCH_TEST_MYSQL_USER", "research_reader"),
        mysql_password=os.getenv("RESEARCH_TEST_MYSQL_PASSWORD") or "fixture",
    )
    return create_app(data_dir=data_dir, agent_factory=factory, settings=settings)


def make_fixtures():
    TEST_ROOT.mkdir(parents=True, exist_ok=True)
    word = Document()
    word.add_heading("国内零售统计口径", 0)
    word.add_paragraph("新能源汽车月度简报")
    word.add_table(rows=1, cols=1).cell(0, 0).text = "口径 173"
    word.save(TEST_ROOT / "样例.docx")
    pdf = Canvas(str(TEST_ROOT / "扫描样例.pdf"))
    pdf.drawString(48, 720, "Cover")
    pdf.showPage()
    pdf.drawString(48, 720, "PDF 527")
    pdf.save()
    pd.DataFrame({"销量": [17, None, 25], "备注": ["正常", "<样例>", "复核"]}).to_excel(
        TEST_ROOT / "销量.xlsx", index=False, sheet_name="原始 销量&"
    )
