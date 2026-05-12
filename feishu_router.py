"""飞书消息路由 — 解析指令 → 调用对应 Agent → 返回结果

指令体系:
    @研究员 xxx     → researcher
    @程序员 xxx     → coder
    @审查员 xxx     → reviewer
    @汇总员 xxx     → summarizer
    @规划师 xxx     → planner
    @全部 xxx       → 5 子 Agent 并行 + 汇总
    xxx (默认)      → 主 Agent（全能助手）
"""

import asyncio
import json
import re

from agents import AGENTS
from feishu_client import build_card_markdown, reply_message
from llm_client import call_llm

# 主 Agent 系统提示词（"我"的角色）
MAIN_AGENT_PROMPT = (
    "你是一个全能的 AI 助手，运行在飞书工作台中。你是团队的技术顾问，"
    "擅长编程、架构设计、问题排查、技术选型。\n"
    "回答风格：简洁、直接、给出可操作的方案，拒绝废话。\n"
    "格式：要点优先，必要时给出代码示例。"
)

# 指令 → Agent 映射
ROUTE_TABLE = {
    "@研究员": "researcher",
    "@研究员": "researcher",
    "@程序员": "coder",
    "@审查员": "reviewer",
    "@汇总员": "summarizer",
    "@规划师": "planner",
}


def parse_command(text: str) -> tuple[str | None, str]:
    """解析消息中的 @Agent 指令

    返回: (agent_key, cleaned_text)
        agent_key 为 None 表示默认主 Agent
    """
    for keyword, agent_key in ROUTE_TABLE.items():
        if keyword in text:
            cleaned = text.replace(keyword, "").strip()
            return agent_key, cleaned
    return None, text


async def route_message(msg_id: str, text: str):
    """核心路由：解析消息 → 调用 Agent → 回复飞书"""
    text = text.strip()

    # ── 指令：列出可用 Agent ────────────────────
    if text in ("帮助", "help", "指令", "@帮助"):
        await _send_help(msg_id)
        return

    # ── @全部：5 子 Agent 并行 ──────────────────
    if "@全部" in text:
        prompt = text.replace("@全部", "").strip()
        await _handle_all_agents(msg_id, prompt)
        return

    # ── 路由到指定子 Agent ─────────────────────
    agent_key, prompt = parse_command(text)
    if agent_key:
        await _handle_sub_agent(msg_id, agent_key, prompt)
        return

    # ── 默认：主 Agent（"我"）──────────────────
    await _handle_main_agent(msg_id, text)


# ── 各处理器 ────────────────────────────────────────

async def _handle_main_agent(msg_id: str, text: str):
    """主 Agent — 飞书里的'我'"""
    msgs = [
        {"role": "system", "content": MAIN_AGENT_PROMPT},
        {"role": "user", "content": text},
    ]
    data = await call_llm(msgs)
    reply = data["choices"][0]["message"]["content"]
    card = build_card_markdown("🤖 主 Agent", reply, "blue")
    await reply_message(msg_id, card)


async def _handle_sub_agent(msg_id: str, agent_key: str, prompt: str):
    """单个子 Agent"""
    cfg = AGENTS[agent_key]
    msgs = [
        {"role": "system", "content": cfg["system_prompt"]},
        {"role": "user", "content": prompt},
    ]
    data = await call_llm(msgs)
    reply = data["choices"][0]["message"]["content"]
    emoji_map = {
        "researcher": "🔍", "coder": "💻", "reviewer": "🔎",
        "summarizer": "📝", "planner": "📋",
    }
    title = f"{emoji_map.get(agent_key, '')} {cfg['name']} ({agent_key})"
    card = build_card_markdown(title, reply, "green")
    await reply_message(msg_id, card)


async def _handle_all_agents(msg_id: str, prompt: str):
    """5 子 Agent 并行执行 + 汇总"""
    if not prompt:
        await reply_message(msg_id, build_card_markdown(
            "错误", "请提供具体的任务描述，例如：@全部 比较 Python 和 Go 的适用场景", "red"
        ))
        return

    async def run_one(key: str, cfg: dict) -> str:
        msgs = [
            {"role": "system", "content": cfg["system_prompt"]},
            {"role": "user", "content": prompt},
        ]
        data = await call_llm(msgs)
        return f"**【{cfg['name']}】**\n{data['choices'][0]['message']['content']}"

    tasks = [run_one(k, v) for k, v in AGENTS.items()]
    results = await asyncio.gather(*tasks)

    parts = []
    for i, r in enumerate(results):
        parts.append(r)
    combined = "\n\n---\n\n".join(parts)

    # 追加汇总
    summary_data = await call_llm([
        {
            "role": "system",
            "content": "请把以下 5 个子 Agent 的分析汇总成一个简洁的结论。分三部分：一句话总结、核心要点、最终建议。",
        },
        {"role": "user", "content": f"原始问题：{prompt}\n\n各 Agent 分析：\n{combined[:8000]}"},
    ])
    final = summary_data["choices"][0]["message"]["content"]

    card = build_card_markdown(
        "🌟 多 Agent 协作结果",
        combined[:15000] + f"\n\n---\n\n### 📌 汇总结论\n\n{final}",
        "purple",
    )
    await reply_message(msg_id, card)


async def _send_help(msg_id: str):
    """帮助信息"""
    help_text = """**Agent 指令大全**

发送消息时带上对应指令即可调用：
- **@研究员** — 调研分析、收集信息
- **@程序员** — 编写代码、技术方案
- **@审查员** — 代码审查、找 Bug
- **@汇总员** — 归纳总结、提炼要点
- **@规划师** — 任务拆解、制定计划
- **@全部** — 5 个 Agent 同时上阵 + 汇总
- **帮助** — 显示此菜单

默认（不加指令）由主 Agent 回答。

示例：
`@程序员 写一个 Python 快速排序`
`@全部 评估从 Flask 迁移到 FastAPI 的方案`"""
    card = build_card_markdown("📖 Agent 指令帮助", help_text, "yellow")
    await reply_message(msg_id, card)
