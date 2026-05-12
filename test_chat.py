"""端到端测试 — 聊天 + 会话管理 + 上下文记忆

用法（先启动服务）:
    python main.py          # 终端 1
    python test_chat.py     # 终端 2
"""

import httpx


BASE = "http://127.0.0.1:8000"


async def main():
    async with httpx.AsyncClient(timeout=60) as c:

        # ── 场景 1：新会话 ────────────────────────
        print("─ 场景 1: 第一次对话（自动创建会话）")
        resp = await c.post(
            f"{BASE}/api/chat",
            json={"messages": [{"role": "user", "content": "用一句话介绍 FastAPI"}]},
        )
        data = resp.json()
        print(f"  回复: {data['reply']}")
        session_id = data["session_id"]
        print(f"  会话 ID: {session_id}")

        # ── 场景 2：继续对话（自动注入历史） ──────────
        print(f"\n─ 场景 2: 继续对话（客户端只发新问题）")
        resp = await c.post(
            f"{BASE}/api/chat",
            json={
                "session_id": session_id,
                "messages": [{"role": "user", "content": "它和 Flask 有什么不同？"}],
            },
        )
        reply = resp.json()['reply']
        print(f"  回复: {reply[:100]}...")

        # ── 场景 3：上下文记忆验证 ──────────────────
        print(f"\n─ 场景 3: 验证记忆（只问'它'，不重复 FastAPI）")
        resp = await c.post(
            f"{BASE}/api/chat",
            json={
                "session_id": session_id,
                "messages": [{"role": "user", "content": "我上次问的是什么？"}],
            },
        )
        print(f"  回复: {resp.json()['reply'][:150]}...")

        # ── 场景 4：查看消息历史 ─────────────────────
        print(f"\n─ 场景 4: 会话 {session_id} 的全部消息")
        resp = await c.get(f"{BASE}/api/sessions/{session_id}/messages")
        for msg in resp.json():
            role_tag = "你" if msg["role"] == "user" else "AI"
            print(f"  [{role_tag}] {msg['content'][:60]}...")

        # ── 场景 5：列出所有会话 ─────────────────────
        print("\n─ 场景 5: 所有会话")
        resp = await c.get(f"{BASE}/api/sessions")
        sessions = resp.json()
        for s in sessions:
            print(f"  #{s['id']} {s['title']} ({s['created_at'][:19]})")

        print(f"\n总共 {len(sessions)} 个会话。测试完成！")


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
