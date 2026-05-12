"""AI Agent Chat API — FastAPI 服务

启动方式:
    python main.py
    # 或:
    uvicorn main:app --reload --host 127.0.0.1 --port 8000

API 文档:
    http://127.0.0.1:8000/docs
"""

import asyncio

import httpx
from fastapi import FastAPI, HTTPException

from agents import AGENTS
from config import DEEPSEEK_API_KEY, DEEPSEEK_BASE_URL, DEEPSEEK_MODEL, HOST, PORT
from database import (
    create_session,
    delete_session,
    get_messages,
    get_sessions,
    init_db,
    save_message,
    update_session_title,
)
from models import (
    AgentTaskRequest,
    AgentTaskResponse,
    ChatRequest,
    ChatResponse,
    SubTaskResult,
)

app = FastAPI(
    title="Agent Chat API",
    description="AI Agent 聊天接口，支持 DeepSeek 模型、SQLite 持久化、多 Agent 协作",
    version="0.4.0",
)


# ── 共享工具 ─────────────────────────────────────────

async def call_llm(
    messages: list[dict],
    temperature: float = 0.7,
    timeout: int = 60,
) -> dict:
    """调用 DeepSeek API，返回完整响应 JSON"""
    url = f"{DEEPSEEK_BASE_URL}/chat/completions"
    headers = {
        "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": DEEPSEEK_MODEL,
        "messages": messages,
        "temperature": temperature,
    }

    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            resp = await client.post(url, json=payload, headers=headers)
            if resp.status_code != 200:
                detail = resp.text[:500]
                raise HTTPException(
                    status_code=502,
                    detail=f"上游 API 返回 {resp.status_code}: {detail}",
                )
            return resp.json()
        except httpx.TimeoutException:
            raise HTTPException(status_code=504, detail="上游 API 响应超时")
        except httpx.RequestError as e:
            raise HTTPException(status_code=502, detail=f"请求上游 API 失败: {e}")


# ── 启动 ─────────────────────────────────────────────

@app.on_event("startup")
def startup():
    init_db()


@app.get("/health")
async def health_check():
    return {"status": "ok", "model": DEEPSEEK_MODEL}


# ── 会话 ─────────────────────────────────────────────

@app.get("/api/sessions")
async def list_sessions():
    return get_sessions()


@app.get("/api/sessions/{session_id}/messages")
async def session_messages(session_id: int):
    msgs = get_messages(session_id)
    if not msgs:
        raise HTTPException(status_code=404, detail="会话不存在或无消息")
    return msgs


@app.delete("/api/sessions/{session_id}")
async def remove_session(session_id: int):
    msgs = get_messages(session_id)
    if not msgs:
        raise HTTPException(status_code=404, detail="会话不存在")
    delete_session(session_id)
    return {"deleted": session_id}


# ── 聊天 ─────────────────────────────────────────────

@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    """单轮聊天 — 自动拼接历史上下文，持久化消息"""
    session_id = req.session_id
    if session_id and not get_messages(session_id):
        raise HTTPException(status_code=404, detail="会话不存在")

    if not session_id:
        title = (
            req.messages[0].content[:30] + "..."
            if len(req.messages[0].content) > 30
            else req.messages[0].content
        )
        session_id = create_session(title)

    # 构建上下文
    history = get_messages(session_id) if req.session_id else []
    history_dicts = [
        {"role": h["role"], "content": h["content"]} for h in history
    ]
    new_dicts = [m.model_dump() for m in req.messages]
    full_messages = history_dicts + new_dicts

    # 保存用户消息
    new_user_msgs = [m for m in req.messages if m.role == "user"]
    if new_user_msgs:
        for m in new_user_msgs:
            save_message(session_id, m.role, m.content)
        update_session_title(
            session_id,
            new_user_msgs[-1].content[:50] + ("..." if len(new_user_msgs[-1].content) > 50 else ""),
        )

    data = await call_llm(full_messages, req.temperature)
    choice = data["choices"][0]
    reply = choice["message"]["content"]
    save_message(session_id, "assistant", reply)

    return ChatResponse(
        reply=reply,
        model=data.get("model", DEEPSEEK_MODEL),
        usage=data.get("usage", {}),
        session_id=session_id,
    )


# ── 多 Agent 协作 ────────────────────────────────────

@app.post("/api/agent/execute", response_model=AgentTaskResponse)
async def agent_execute(req: AgentTaskRequest):
    """多 Agent 并行协作 — 把任务拆给子 Agent，并行执行，最后汇总

    请求体示例:
    {
      "title": "比较三个 Python Web 框架",
      "subtasks": [
        {"agent": "researcher", "prompt": "调研 FastAPI 的性能和适用场景"},
        {"agent": "researcher", "prompt": "调研 Flask 的性能和适用场景"},
        {"agent": "researcher", "prompt": "调研 Django 的性能和适用场景"},
        {"agent": "summarizer", "prompt": "等前三个完成，我会给你结果进行汇总"},
        {"agent": "planner", "prompt": "基于汇总结果，给出框架选型建议"}
      ]
    }
    """
    # 1. 校验子 Agent 名称
    for st in req.subtasks:
        if st.agent not in AGENTS:
            valid = ", ".join(AGENTS.keys())
            raise HTTPException(
                status_code=400,
                detail=f"未知 Agent '{st.agent}'，可选: {valid}",
            )

    # 2. 并行执行所有子任务
    async def run_one(st) -> SubTaskResult:
        agent_cfg = AGENTS[st.agent]
        msgs = [
            {"role": "system", "content": agent_cfg["system_prompt"]},
            {"role": "user", "content": st.prompt},
        ]
        data = await call_llm(msgs, req.temperature)
        reply = data["choices"][0]["message"]["content"]
        return SubTaskResult(
            agent=st.agent,
            agent_name=agent_cfg["name"],
            prompt=st.prompt,
            result=reply,
            usage=data.get("usage", {}),
        )

    results: list[SubTaskResult] = list(
        await asyncio.gather(*[run_one(st) for st in req.subtasks])
    )

    # 3. 主 Agent 汇总
    total_tokens = sum(r.usage.get("total_tokens", 0) for r in results)

    summary_parts = []
    for r in results:
        summary_parts.append(
            f"【{r.agent_name}({r.agent})】\n{r.result[:800]}"
        )
    results_text = "\n\n---\n\n".join(summary_parts)

    summary_msgs = [
        {
            "role": "system",
            "content": (
                "你是主 Agent 协调员。请把以下子 Agent 的执行结果汇总成一个清晰的报告。\n"
                "格式：\n"
                "## 一句话总结\n"
                "（20字以内概括结论）\n\n"
                "## 核心发现\n"
                "（3-5 条要点）\n\n"
                "## 最终建议\n"
                "（1-2 句行动建议）"
            ),
        },
        {
            "role": "user",
            "content": f"任务：{req.title}\n\n以下是 {len(results)} 个子 Agent 的结果：\n\n{results_text}",
        },
    ]
    summary_data = await call_llm(summary_msgs, temperature=0.3, timeout=120)
    summary = summary_data["choices"][0]["message"]["content"]

    return AgentTaskResponse(
        title=req.title,
        summary=summary,
        results=results,
        total_tokens=total_tokens,
    )


# ── Agent 列表 ───────────────────────────────────────

@app.get("/api/agents")
async def list_agents():
    """列出所有可用的子 Agent 及其能力描述"""
    return {
        name: {"name": cfg["name"], "description": cfg["description"]}
        for name, cfg in AGENTS.items()
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=HOST, port=PORT)
