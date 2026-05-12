# Agent Chat API

> AI Agent 聊天服务 — FastAPI + DeepSeek + SQLite，支持**多 Agent 并行协作**与**会话上下文记忆**

[![Python](https://img.shields.io/badge/Python-3.11+-blue)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.136-green)](https://fastapi.tiangolo.com/)
[![License](https://img.shields.io/badge/License-MIT-yellow)](LICENSE)

---

## 功能

| 功能 | 说明 |
|------|------|
| 聊天 API | `/api/chat` — 单轮/多轮对话，自动持久化 |
| 上下文记忆 | 传 `session_id` 自动注入历史消息，客户端无需回传 |
| 会话管理 | 查看/删除会话，浏览历史消息 |
| **多 Agent 协作** | 5 个专业角色，`asyncio.gather` 并行执行，主 Agent 汇总 |
| SQLite 持久化 | WAL 模式，会话 & 消息持久存储 |
| OpenAPI 文档 | `/docs` 自动生成交互式 API 文档 |

### 5 子 Agent

```
主 Agent（协调汇总）
├── 调研员 researcher  — 收集信息、分析背景
├── 规划师 planner      — 拆解任务、评估风险
├── 程序员 coder        — 编写代码、技术方案
├── 审查员 reviewer     — 找 Bug、安全审查
└── 汇总员 summarizer   — 提炼要点、结构化输出
```

## 快速开始

```bash
# 1. 克隆
git clone https://github.com/libowenhemonesy-svg/agent-api.git
cd agent-api

# 2. 创建虚拟环境
python -m venv venv
venv\Scripts\activate  # Windows
# source venv/bin/activate  # macOS/Linux

# 3. 安装依赖
pip install -r requirements.txt

# 4. 配置 API Key
cp .env.example .env
# 编辑 .env，填入 DeepSeek API Key（https://platform.deepseek.com/）

# 5. 启动
python main.py
# 访问 http://127.0.0.1:8000/docs 查看 API 文档
```

## API 端点

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET` | `/health` | 健康检查 |
| `GET` | `/api/agents` | 列出可用 Agent |
| `POST` | `/api/chat` | 发送消息（不传 session_id 则自动创建会话） |
| `POST` | `/api/agent/execute` | **多 Agent 并行协作** |
| `GET` | `/api/sessions` | 会话列表 |
| `GET` | `/api/sessions/{id}/messages` | 会话消息历史 |
| `DELETE` | `/api/sessions/{id}` | 删除会话 |

### 单轮聊天

```bash
curl -X POST http://127.0.0.1:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"解释 MCP 协议"}]}'
```

### 多轮对话（自动记忆）

```bash
# 第 1 轮
curl -X POST http://127.0.0.1:8000/api/chat \
  -d '{"messages":[{"role":"user","content":"我叫小明"}]}'

# 第 2 轮 — 只传新消息，服务端自动注入历史
curl -X POST http://127.0.0.1:8000/api/chat \
  -d '{"session_id":1,"messages":[{"role":"user","content":"我叫什么？"}]}'
```

### 多 Agent 协作

```bash
curl -X POST http://127.0.0.1:8000/api/agent/execute \
  -H "Content-Type: application/json" \
  -d '{
    "title": "为 AI Agent 爱好者推荐学习路线",
    "subtasks": [
      {"agent": "researcher", "prompt": "2026年AI Agent最关键的5项技术栈"},
      {"agent": "planner", "prompt": "制定4周学习计划"},
      {"agent": "coder", "prompt": "写一个FastAPI Agent示例代码"},
      {"agent": "reviewer", "prompt": "审查这段代码的安全问题"},
      {"agent": "summarizer", "prompt": "总结AI Agent工程师的核心优势"}
    ]
  }'
```

## 项目结构

```
agent-api/
├── main.py          # FastAPI 应用（7 个端点）
├── agents.py        # 5 子 Agent 角色定义
├── models.py        # Pydantic 数据模型
├── config.py        # 配置管理
├── database.py      # SQLite 持久化
├── test_chat.py     # 端到端测试
├── requirements.txt
├── .env.example
└── .gitignore
```

## 技术栈

- **FastAPI** — 异步 Web 框架
- **DeepSeek API** — LLM 服务（兼容 OpenAI 格式）
- **SQLite** — 嵌入式数据库（WAL 模式）
- **httpx** — 异步 HTTP 客户端
- **Pydantic** — 数据校验
- **asyncio** — 异步并行

## License

MIT
