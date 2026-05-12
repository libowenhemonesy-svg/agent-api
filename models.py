"""请求/响应数据模型 — Pydantic 自动校验"""

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    """单条消息"""
    role: str = Field(..., pattern="^(user|assistant|system)$")
    content: str = Field(..., min_length=1, max_length=32000)


class ChatRequest(BaseModel):
    """聊天请求 — 不传 session_id 则自动创建新会话"""
    messages: list[ChatMessage] = Field(..., min_length=1)
    temperature: float = Field(default=0.7, ge=0, le=2.0)
    session_id: int | None = None


class ChatResponse(BaseModel):
    """聊天响应"""
    reply: str
    model: str
    usage: dict  # {"prompt_tokens": N, "completion_tokens": N}
    session_id: int


# ── 子 Agent 协作 ───────────────────────────────────

class SubTask(BaseModel):
    """单个子任务"""
    agent: str = Field(..., description="Agent 名称: researcher/coder/reviewer/summarizer/planner")
    prompt: str = Field(..., min_length=1, description="给子 Agent 的指令")


class AgentTaskRequest(BaseModel):
    """多 Agent 协作请求"""
    title: str = Field(..., min_length=1, description="任务标题")
    subtasks: list[SubTask] = Field(..., min_length=1, max_length=10)
    temperature: float = Field(default=0.7, ge=0, le=2.0)


class SubTaskResult(BaseModel):
    """单个子任务的执行结果"""
    agent: str
    agent_name: str
    prompt: str
    result: str
    usage: dict


class AgentTaskResponse(BaseModel):
    """多 Agent 协作响应"""
    title: str
    summary: str       # 主 Agent 汇总
    results: list[SubTaskResult]
    total_tokens: int
