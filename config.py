"""应用配置 — 所有可调参数集中管理"""

import os

# DeepSeek API 配置（兼容 OpenAI 格式）
# 参考: https://api-docs.deepseek.com/
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = os.getenv(
    "DEEPSEEK_BASE_URL",
    "https://api.deepseek.com/v1",
)
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

# 服务配置
HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))

# 数据库
DATABASE_PATH = os.getenv("DATABASE_PATH", "agent.db")
