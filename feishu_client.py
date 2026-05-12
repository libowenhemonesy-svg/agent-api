"""飞书 API 客户端 — 获取 token、发送消息、处理事件

飞书开放平台文档: https://open.feishu.cn/document
"""

import time
import httpx
from fastapi import HTTPException

from config import FEISHU_APP_ID, FEISHU_APP_SECRET

# 缓存 token（简单内存缓存，生产环境用 Redis）
_token_cache: dict = {"token": "", "expires_at": 0}


class FeishuNotConfigured(Exception):
    """飞书未配置异常"""
    pass


async def get_tenant_token() -> str:
    """获取 tenant_access_token，自动缓存和刷新"""
    if not FEISHU_APP_ID or not FEISHU_APP_SECRET:
        raise FeishuNotConfigured(
            "飞书未配置！请在 .env 中设置 FEISHU_APP_ID 和 FEISHU_APP_SECRET"
        )

    now = time.time()
    if _token_cache["token"] and _token_cache["expires_at"] > now + 60:
        return _token_cache["token"]

    url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
    payload = {
        "app_id": FEISHU_APP_ID,
        "app_secret": FEISHU_APP_SECRET,
    }

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(url, json=payload)
        if resp.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail=f"飞书 token 获取失败: {resp.text[:300]}",
            )
        data = resp.json()

    code = data.get("code", -1)
    if code != 0:
        raise HTTPException(
            status_code=502,
            detail=f"飞书返回错误 (code={code}): {data.get('msg', 'unknown')}",
        )

    _token_cache["token"] = data["tenant_access_token"]
    _token_cache["expires_at"] = now + data.get("expire", 7200)
    return _token_cache["token"]


async def reply_message(msg_id: str, content: str):
    """回复飞书用户消息（被动回复，免申请 send_message 权限）"""
    token = await get_tenant_token()
    url = (
        "https://open.feishu.cn/open-apis/im/v1/messages/"
        f"{msg_id}/reply"
    )
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    body = {
        "content": content,  # 直接传 JSON 字符串
        "msg_type": "interactive",  # 卡片消息，支持 Markdown 渲染
    }

    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(url, json=body, headers=headers)
        if resp.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail=f"飞书回复失败: {resp.text[:300]}",
            )
        return resp.json()


def build_card_markdown(title: str, content: str, color: str = "blue") -> str:
    """构建飞书卡片消息（Markdown 格式）

    color: blue | green | red | yellow | purple
    """
    card = {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": title},
            "template": color,
        },
        "elements": [
            {
                "tag": "markdown",
                "content": content[:30000],  # 飞书限制约 30KB
            }
        ],
    }
    import json
    return json.dumps(card, ensure_ascii=False)
