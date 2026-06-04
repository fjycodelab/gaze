# gaze — AI 代码 review 辅助 agent

> 名字由来：reviewer 的本质是"把注意力指向哪里"。gaze 即凝视、定睛 —— 慢下来，看进去。
> 目标：让人跟上 AI 生 code 的速度，建立到位的 mental model 再放行。

## ⭐ 产品灵魂（违背即跑偏）
gaze 是**人在回路的交互式 agent**，不是自动 review 报告机。
- agent 能自主探索（read / grep / 跑代码去搞懂 diff），但**输出是喂给人建模的**。
- 关键节点人驱动：人选 hunk、人先 predict、人决定深挖哪里。
- **禁止做成"一键跑完丢一份报告"** —— 那是 CodeRabbit，是我们明确要避开的形态。

## 这是什么
帮人 review AI 生成的 git diff。一个带 review 专用工具的 agent，结果在本地网页可视化。
MVP 5 功能：triage（按风险排序）、explain（现场解释）、probe（沙箱跑反例）、predict（人先猜再验证）、negative-space（找应有未有）。

## 技术栈
- 语言：Python 3.11+
- Agent：自建 loop（参考 learn-claude-code s01/s02 的 `while tool_use` + dispatch），Anthropic SDK
- LLM：统一抽象层，默认 Anthropic，可换（必须经 abstraction）
- UI：NiceGUI（纯 Python，底层 FastAPI，内置 CodeMirror 代码组件 + 原生流式更新），agent 流式推送天然适配
- 沙箱：subprocess + timeout + 资源限制
- 测试：pytest

## 目录约定（核心逻辑不依赖 UI，便于将来换壳）
- `src/gaze/agent/`   —— agent loop + 工具注册/dispatch
- `src/gaze/llm/`     —— LLM 抽象层 + provider 实现
- `src/gaze/tools/`   —— review 工具集（triage/explain/probe/negative_space）
- `src/gaze/sandbox/` —— 代码执行沙箱（probe 用）
- `src/gaze/diff/`    —— git diff 解析 → hunk 模型
- `src/gaze/ui/`      —— NiceGUI 界面（薄层，只调用上面的逻辑，不写业务）
- `prompts/`          —— LLM prompt 模板，**版本控制（prompt 即代码）**
- `tests/`            —— 镜像 src/ 结构
- `docs/`             —— specs / plans / lessons / decisions / progress

## 强制规则
- 提交前必须 `pytest` 全绿
- 禁止 `try: ... except: pass`，异常必须 log 或重新抛出
- 修改既有函数前先 grep 引用并报告影响
- 新增依赖必须先问我（保持轻量是核心约束）
- 禁止 hardcode 密钥 / API key，用环境变量
- **LLM 调用必须经统一 abstraction，禁止散落直接调 provider SDK**
- **执行外部 / 用户 / diff 里的代码必须用 sandbox 模块，禁止裸 subprocess**
- **所有 prompt 独立成文件存 `prompts/`，禁止内嵌长字符串**
- **agent 工具必须注册到统一 dispatch（s02 模式），禁止旁路硬编码**
- **agent 中间过程（在 read 什么 / 跑什么）必须能流式暴露给 UI，不只给结论**
- **`agent`/`llm`/`tools`/`sandbox`/`diff` 为纯逻辑，禁止 import `ui`（保证能换壳）**
- **predict 必须先收人的猜测再给答案，禁止跳过人的猜测直接出结果**
- 测试失败时改代码不改测试（除非确认测试本身错）
- 优先组合，不用继承（LLM provider 这类真 is-a 场景可用基类）
- 函数超 50 行警觉，超 100 行必拆

## 修改既有代码前必须回答（防屎山）
1 为什么是这样写的（读 lessons/ADR/注释） 2 改的根本原因 3 改完变清晰还是变复杂 4 变复杂能否先重构再改

## 露营规则
每次改一段后做 1-2 个 5 分钟内的微小改善：改名、加"为什么"注释、删死代码、修 typo。**不顺手做大重构。**

## 当前阶段
MVP — 优先验证形态有用，再追求 polish。
跳过：subagent/teams/上下文压缩等高级 agent 能力、性能优化、多 provider 完整支持、CI、打包、桌面端、深度多语言。
**最高优先级**：尽快让 gaze 能 review 自己的 diff（dogfooding 越早越好）。

## 工作流程
1 新功能先 `docs/specs/00X.md` 我 review → 2 写 `docs/plans/00X-plan.md` 我 review → 3 每个 task 跑测试+commit（引用 spec 号）→ 4 踩坑写 `docs/lessons/`，决策写 `docs/decisions/` → 5 新对话开头读 progress + 相关 spec/plan/lessons/decisions

## 任务完成时强制输出
1 改了什么文件/核心改动 2 为什么这样改 3 影响范围（grep 结果） 4 风险点（3个最可能挂的） 5 测试覆盖（测了什么/没测什么） 6 未完成（TODO/临时方案）
