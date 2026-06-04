"""server —— FastAPI 后端(REST + WebSocket)。

把纯逻辑层(diff / agent / tools / structure)包装成 API 供 React 前端消费。
当初坚持「逻辑层不依赖 UI」的回报:这里能直接复用,UI 换壳不动核心。
"""
