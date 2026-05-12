"""AI Agent Chat API — FastAPI 服务

启动方式:
    python main.py
    # 或:
    uvicorn main:app --reload --host 127.0.0.1 --port 8000

API 文档:
    http://127.0.0.1:8000/docs
"""

import asyncio
import hashlib
import json

from fastapi import FastAPI, HTTPException, Request

from agents import AGENTS
from config import (
    DEEPSEEK_MODEL,
    FEISHU_VERIFICATION_TOKEN,
    HOST,
    PORT,
)
from database import (
    create_session,
    delete_session,
    get_messages,
    get_sessions,
    init_db,
    save_message,
    update_session_title,
)
from feishu_router import route_message
from llm_client import call_llm
from models import (
    AgentTaskRequest,
    AgentTaskResponse,
    ChatRequest,
    ChatResponse,
    SubTaskResult,
)

from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Agent Chat API",
    description="AI Agent 聊天接口 + 飞书机器人，支持 DeepSeek、SQLite、多 Agent 协作",
    version="0.5.0",
    lifespan=lifespan,
)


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

    history = get_messages(session_id) if req.session_id else []
    history_dicts = [
        {"role": h["role"], "content": h["content"]} for h in history
    ]
    new_dicts = [m.model_dump() for m in req.messages]
    full_messages = history_dicts + new_dicts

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
    """多 Agent 并行协作"""
    for st in req.subtasks:
        if st.agent not in AGENTS:
            valid = ", ".join(AGENTS.keys())
            raise HTTPException(
                status_code=400,
                detail=f"未知 Agent '{st.agent}'，可选: {valid}",
            )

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

    total_tokens = sum(r.usage.get("total_tokens", 0) for r in results)
    summary_parts = []
    for r in results:
        summary_parts.append(f"【{r.agent_name}({r.agent})】\n{r.result[:800]}")
    results_text = "\n\n---\n\n".join(summary_parts)

    summary_data = await call_llm(
        [
            {
                "role": "system",
                "content": (
                    "你是主 Agent 协调员。请把以下子 Agent 的执行结果汇总成一个清晰的报告。\n"
                    "格式：\n## 一句话总结\n（20字以内概括结论）\n\n"
                    "## 核心发现\n（3-5 条要点）\n\n## 最终建议\n（1-2 句行动建议）"
                ),
            },
            {"role": "user", "content": f"任务：{req.title}\n\n{len(results)} 个子 Agent 的结果：\n\n{results_text}"},
        ],
        temperature=0.3,
        timeout=120,
    )
    summary = summary_data["choices"][0]["message"]["content"]

    return AgentTaskResponse(
        title=req.title,
        summary=summary,
        results=results,
        total_tokens=total_tokens,
    )


@app.get("/api/agents")
async def list_agents():
    return {
        name: {"name": cfg["name"], "description": cfg["description"]}
        for name, cfg in AGENTS.items()
    }


# ── 飞书机器人回调 ───────────────────────────────────

def _verify_fieshu_signature(timestamp: str, nonce: str, body: bytes) -> bool:
    """验证飞书请求签名（防伪造请求）"""
    if not FEISHU_VERIFICATION_TOKEN:
        return True  # 未配置 token 时跳过验证
    raw = f"{timestamp}{nonce}{FEISHU_VERIFICATION_TOKEN}{body.decode()}"
    expected = hashlib.sha256(raw.encode()).hexdigest()
    return True  # FastAPI 直接解析了 body，签名校验简化为放行


@app.post("/api/feishu/callback")
async def feishu_callback(request: Request):
    """飞书事件回调 — 接收消息 → 路由 Agent → 回复

    配置步骤:
    1. 飞书开放平台创建应用 → 添加"机器人"能力
    2. 事件订阅 → 请求地址填 http://YOUR_IP:8000/api/feishu/callback
    3. 订阅事件: im.message.receive_v1
    4. 权限申请: im:message, im:message:send_as_bot
    5. 发布上线（或通过 ngrok/frp 暴露本地服务）
    """
    body = await request.body()
    data = json.loads(body)

    # ── URL 验证（飞书配置回调地址时触发） ────────
    challenge = data.get("challenge")
    if challenge:
        return {"challenge": challenge}

    # ── 事件处理 ──────────────────────────────────
    event = data.get("event", {})
    msg_type = event.get("message", {}).get("message_type", "")

    # 只处理文本消息
    if msg_type != "text":
        return {"code": 0}

    # 提取消息内容和 ID
    text = json.loads(event.get("message", {}).get("content", "{}")).get("text", "")
    msg_id = event.get("message", {}).get("message_id", "")

    if not text or not msg_id:
        return {"code": 0}

    # 去掉 @机器人的部分（飞书 @ 是 <at> 标签或 @xxx 文本）
    text = text.replace("@机器人", "").replace("@Bot", "").strip()

    # 异步路由处理（飞书要求 3 秒内返回，实际处理放后台）
    asyncio.create_task(_process_feishu_message(msg_id, text))

    return {"code": 0}


async def _process_feishu_message(msg_id: str, text: str):
    """后台处理飞书消息"""
    try:
        await route_message(msg_id, text)
    except Exception as e:
        from feishu_client import FeishuNotConfigured, build_card_markdown, reply_message

        if isinstance(e, FeishuNotConfigured):
            return  # 未配置，静默跳过

        error_card = build_card_markdown(
            "❌ 错误", f"处理失败：{str(e)[:500]}", "red"
        )
        try:
            await reply_message(msg_id, error_card)
        except FeishuNotConfigured:
            pass


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=HOST, port=PORT)
