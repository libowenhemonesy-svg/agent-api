"""LLM 调用客户端 — 所有 Agent 共用"""

import httpx
from fastapi import HTTPException

from config import DEEPSEEK_API_KEY, DEEPSEEK_BASE_URL, DEEPSEEK_MODEL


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
