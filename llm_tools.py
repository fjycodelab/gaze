"""ToolLLM —— agent_search 专用的 LLM 工具调用客户端(Anthropic 原生 function calling)。

为什么独立于 agents/llm/client.py:Spec 009 的 agent 走原生 tool-use
(client.messages.create(tools=...) → 解析 tool_use blocks → 多轮 tool_result),与现有
client.py 的纯文本 chat() 是两套调用形态;新包自包含,不改原 client.py(Spec 009 约束)。

为什么用官方 anthropic SDK 而非手写 requests:SDK 原生处理 tool_use / tool_result content
blocks + usage 统计 + 重试,比手写解析稳(这也是用户选定的方案)。

★凭证隔离(ADR 004,关键):anthropic SDK 默认会读 ANTHROPIC_API_KEY / ANTHROPIC_BASE_URL
环境变量 —— 那正是 Claude Code CLI 用的,撞名会互相干扰。本类**显式传** api_key / base_url
(从 NASCD_LLM_* 读),构造 Anthropic 时不依赖其 env 自动读取;from_env 故意**不 fallback**
到 ANTHROPIC_*(缺 NASCD_LLM_API_KEY 直接 raise),有专门隔离测试锁死。
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from dotenv import load_dotenv

# 与 agents/llm/client.py 同值,但独立定义(agent_search 自包含,不 import client.py)。
# newcli 中转默认端点;用户 .env 的 NASCD_LLM_BASE_URL 覆盖。
_DEFAULT_BASE_URL = "https://code.newcli.com/claude/aws"
# 默认 model:ADR 004 实测唯一干净遵从指令的(4.6 带 Kiro 人格 / 4.7 不可用)。
_DEFAULT_MODEL = "claude-sonnet-4-5"


class ToolLLMConfigError(RuntimeError):
    """LLM 配置缺失(如缺 NASCD_LLM_API_KEY)—— 构造期显式报错,绝不静默用 None 去打 API。"""


@dataclass
class ToolResponse:
    """一次 tool-use 调用的结构化结果 —— 供 ReAct 循环消费。

    raw_content 原样回传给下一轮 messages 的 assistant 项:Anthropic 多轮协议要求
    assistant 的 tool_use 块与后续 user 的 tool_result 块按 id 配对,故必须保留原始 blocks
    (不能只存解析后的 dict)。
    """
    raw_content: Any                 # 原始 content blocks(append 进 messages 的 assistant)
    stop_reason: str                 # 'tool_use' / 'end_turn' / 'max_tokens' / ...
    tool_use_blocks: list            # [{id, name, input}],agent 本轮要执行的工具
    text: str                        # 拼接的所有 text block(agent 的 thought / 收尾话)
    input_tokens: int
    output_tokens: int


class ToolLLM:
    """Anthropic 原生 function calling 客户端(agent_search 专用)。

    组合优先(CLAUDE.md):持有 anthropic.Anthropic 实例(可注入假 client 供测试),不继承。
    """

    def __init__(
        self,
        *,
        api_key: "str | None",
        base_url: str = _DEFAULT_BASE_URL,
        model: str = _DEFAULT_MODEL,
        max_tokens: int = 4096,
        temperature: float = 0.7,
        max_retries: int = 3,
        client: "Any | None" = None,
    ) -> None:
        # 缺 key 立即 raise —— 安全默认(对齐 client.py:绝不静默用 None 去打 API,只会换来一堆 401)。
        # client 注入时(测试)允许 api_key=None:假 client 不真发请求。
        if client is None and not api_key:
            raise ToolLLMConfigError(
                "缺少 NASCD_LLM_API_KEY —— 请在 agent-nascd/.env 配置(勿用 ANTHROPIC_* 命名)。"
            )
        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature
        # 注入点:测试传假 client,无需联网(守 CLAUDE.md「测试不调 LLM」)。
        if client is not None:
            self._client = client
        else:
            # ★ 显式传 api_key / base_url:不让 SDK 读 ANTHROPIC_* env(ADR 004 隔离)。
            # 延迟 import:仅真实构造时才依赖 anthropic 包(测试注入假 client 不需要)。
            from anthropic import Anthropic
            self._client = Anthropic(
                api_key=api_key, base_url=base_url, max_retries=max_retries,
            )
        # 累计计数(成本对比 + 预算兜底的单一来源)。
        self.n_calls = 0
        self.tok_in = 0
        self.tok_out = 0
        self.cache_read = 0       # prompt caching 命中读取的 token(便宜)
        self.cache_creation = 0   # 写入缓存的 token(略贵,后续命中省回来)

    @classmethod
    def from_env(cls, **overrides: Any) -> "ToolLLM":
        """从 .env / 环境变量读 NASCD_LLM_* 构造。

        故意**不 fallback** 到 ANTHROPIC_*(缺 NASCD_LLM_API_KEY 直接 raise)—— 保证不蹭
        Claude Code CLI 的凭证(ADR 004,有专门隔离测试 test_core_from_env_does_not_fallback)。
        load_dotenv 默认 override=False:已存在的环境变量优先于 .env 文件,测试 monkeypatch
        设的值不会被项目 .env 覆盖。
        """
        load_dotenv()  # 读 agent-nascd/.env(不存在则静默);不覆盖已有环境变量
        api_key = os.getenv("NASCD_LLM_API_KEY")
        if not api_key:
            raise ToolLLMConfigError(
                "缺少 NASCD_LLM_API_KEY —— 在 .env 配置;不会回退到 ANTHROPIC_*(隔离 Claude Code)。"
            )
        # base_url / model:调用方 overrides 优先(用 setdefault 避免与显式 kwarg 重复传 →
        # 'got multiple values for model' TypeError);未传则从 env / 默认。
        # api_key 永远从 env(隔离不可 override)。
        overrides.setdefault("base_url", os.getenv("NASCD_LLM_BASE_URL", _DEFAULT_BASE_URL))
        overrides.setdefault("model", os.getenv("NASCD_LLM_MODEL", _DEFAULT_MODEL))
        return cls(api_key=api_key, **overrides)

    def call(self, *, system: str, messages: list, tools: list) -> ToolResponse:
        """发一次 tool-use 请求 → 解析 tool_use blocks + 累计 token。

        重试由 anthropic SDK 内部按 max_retries 处理(网络 / 429 / 5xx)。本方法只负责
        组装参数 + 解析响应 + 计数 —— API 错误(鉴权 / 协议)由 SDK 抛出,不在此吞(让探针 /
        调用方看见真实失败,CLAUDE.md 禁吞异常)。
        """
        self.n_calls += 1
        # prompt caching:缓存 system + tools(静态)+ 历史前缀(messages 末尾断点),多轮复用省 token/提速。
        # 不改原 messages(持久化存原始);拷贝末尾一条注入 cache_control。最多 4 断点,这里 3 个。
        sys_param: Any = (
            [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
            if system else system
        )
        tools_param = tools
        if tools:
            tools_param = [*tools[:-1], {**tools[-1], "cache_control": {"type": "ephemeral"}}]
        msgs_param = messages
        if messages:
            msgs_param = list(messages)
            last = dict(msgs_param[-1])
            content = last.get("content")
            if isinstance(content, str):
                last["content"] = [
                    {"type": "text", "text": content, "cache_control": {"type": "ephemeral"}}]
            elif isinstance(content, list) and content and isinstance(content[-1], dict):
                nc = list(content)
                nc[-1] = {**nc[-1], "cache_control": {"type": "ephemeral"}}
                last["content"] = nc
            msgs_param[-1] = last
        resp = self._client.messages.create(
            model=self.model,
            system=sys_param,
            messages=msgs_param,
            tools=tools_param,
            max_tokens=self.max_tokens,
            temperature=self.temperature,
        )
        # usage 计入累计(成本审计 + 预算)。SDK 的 usage 对象有 input/output_tokens。
        usage = getattr(resp, "usage", None)
        tok_in = getattr(usage, "input_tokens", 0) if usage is not None else 0
        tok_out = getattr(usage, "output_tokens", 0) if usage is not None else 0
        self.tok_in += tok_in
        self.tok_out += tok_out
        self.cache_read += (getattr(usage, "cache_read_input_tokens", 0) or 0) if usage else 0
        self.cache_creation += (getattr(usage, "cache_creation_input_tokens", 0) or 0) if usage else 0
        # 拆 content blocks:text(thought)+ tool_use(要执行的工具);其余类型忽略。
        tool_use_blocks = []
        texts = []
        for block in resp.content:
            btype = getattr(block, "type", None)
            if btype == "tool_use":
                # block.input 是 SDK 的 dict-like;dict() 拷成普通 dict 供 handler 解包。
                tool_use_blocks.append(
                    {"id": block.id, "name": block.name, "input": dict(block.input)}
                )
            elif btype == "text":
                texts.append(block.text)
        return ToolResponse(
            raw_content=resp.content,
            stop_reason=resp.stop_reason,
            tool_use_blocks=tool_use_blocks,
            text="".join(texts),
            input_tokens=tok_in,
            output_tokens=tok_out,
        )
