# gaze — AI 代码领读 agent

> 名字由来：reviewer 的本质是"把注意力指向哪里"。gaze 即凝视、定睛 —— 慢下来，看进去。
> 目标：让人跟上 AI 生 code 的速度，真正读懂再放行 —— 不只 review diff，也能带读文件、理解整个项目。

## ⭐ 产品灵魂（违背即跑偏）
gaze 是**人在回路的「代码领读」agent**，不是自动 review 报告机。
- 像导游 / 领读搭子带你一步步读懂，**每次只讲一步就停**，等你回应再继续。
- 关键节点人驱动：人选目标（hunk / 文件 / 提交）、人推进每一步（懂了 / 没懂 / 追问）、人决定深挖哪。
- agent 能自主探索（read / grep / 跑代码 / 看项目树），但**输出是喂给人建模的**。
- **禁止做成「一键跑完丢一份报告」**（那是 CodeRabbit，明确要避开的形态）。

## 这是什么（当前形态）
本地 web 应用：左侧选输入，右侧上半看代码（可拖拽调高）、下半与「领读员」对话。
- **输入源**：git diff（工作区 / `a..b` 范围 / 单个提交）、提交历史树（点节点看其 diff）、粘贴 diff、**浏览项目文件**（整文件带读）。
- **Triage 分诊**：给所有 hunk 按风险排序打标签。
- **领读三档**（对话式、一步一停、可继续 / 没懂 / 跑例子 / 追问）：
  - 🌍 全局机理：项目树当地图，从全貌不断缩小到目标文件的位置
  - 🔬 专注逐行：逐段逐行带读选中代码
  - 🎯 弊端审视：逐个指出风险，能跑极端输入实证
- **辅助**：结构关系图（局部 call graph，mermaid）、函数名点击跳定义（同文件）、Shiki 语法高亮。

## 技术栈
- **后端** Python 3.11+：FastAPI（REST + WebSocket 流式）+ 自建 agent loop（`while tool_use`，参考 learn-claude-code）+ LLM 抽象（`llm_tools.ToolLLM`，Anthropic 原生 tool-use）+ subprocess 沙箱 + ast 结构分析。
- **前端** React + TypeScript + Vite + Mantine（组件）+ Shiki（高亮）+ mermaid（关系图）+ react-markdown + 自写 VSplit（可拖拽分栏）。
- **流式**：agent 同步阻塞跑线程池，事件经 asyncio.Queue 推 WebSocket。
- LLM 凭证：`.env` 的 `NASCD_LLM_*`（勿用 `ANTHROPIC_*`，会撞 Claude Code CLI）。

## 目录约定
- `gaze/agent/`     —— agent loop + 流式事件 + agent 工具(read/grep/run_python…) + GuidedSession(多轮领读)
- `gaze/tools/`     —— modes：triage + 领读三档工厂(start_read/global/critique_session)
- `gaze/llm/`       —— ToolLLM 封装（唯一 import `llm_tools` 处）
- `gaze/diff/`      —— git diff / commit / 文件 → hunk 模型（file_as_diffset、commit 树、quotepath 修复）
- `gaze/structure/` —— ast：局部 call graph(mermaid)、项目树地图、文件符号表(跳转用)
- `gaze/sandbox/`   —— subprocess + timeout 沙箱
- `gaze/server/`    —— FastAPI app + 序列化（包装上面纯逻辑给前端）
- `gaze/render/`    —— Pygments 高亮抽象（后端遗留；前端实际用 Shiki）
- `web/`            —— React 前端（`src/components`、`src/api.ts`…）
- `prompts/`        —— LLM prompt（**版本控制，prompt 即代码**）
- `run.py` / `start.bat` —— 入口：uvicorn 起 FastAPI(8080) + 自动开浏览器
- `tests/`          —— smoke_*.py（部分直连 LLM）；`docs/`；`llm_tools.py`(用户提供)；`.env`

## 强制规则
- 禁止 `try: ... except: pass`，异常必须 log 或重新抛出
- 改既有函数前先 grep 引用并报告影响；提交前至少跑相关 `smoke_*.py` 或手动验证关键路径
- 新增依赖先问我（前后端都算；保持轻量）
- 禁止 hardcode 密钥 / key，用 `.env`
- **LLM 调用必须经 `gaze.llm` 抽象，禁止散落直接调 SDK**
- **执行外部 / 用户代码必须用 `gaze.sandbox`，禁止裸 subprocess**
- **prompt 独立成文件存 `prompts/`，禁止内嵌长字符串**
- **agent 工具走统一 dispatch（`AgentTools`），禁止旁路硬编码**
- **agent 中间过程必须经 `on_event` 流式暴露，不只给结论**
- **纯逻辑层（agent/llm/tools/diff/sandbox/structure）禁止 import `server`/前端；UI 只展示、业务留后端**
- **所有 git 命令加 `-c core.quotepath=false`（否则中文路径乱码）**
- **领读「一步一停」是灵魂：每档 prompt 必须只讲一步、把球抛回给人，禁止一次讲完**
- 测试失败时改代码不改测试（除非确认测试本身错）
- 优先组合，不用继承（LLM provider 这类真 is-a 可用基类）；函数超 50 行警觉，超 100 行必拆

## 启动 / 构建
- 跑：`D:\Anaconda\Anaconda\envs\gaze\python.exe run.py`（或双击 `start.bat`）→ http://localhost:8080
- 改了前端要重新打包：`cd web && npm run build`（产物入 `gaze/server/static`，**不入库**）；只改后端则重启 run.py 即可

## 修改既有代码前必须回答（防屎山）
1 为什么这样写 2 改的根本原因 3 改完变清晰还是变复杂 4 变复杂能否先重构再改

## 当前阶段：原型已成型 → 进入优化 / 清理
形态已跑通（React 全栈 + 领读三档 + diff/文件/项目理解）。下一步以优化、清理技术债为主。
**已知技术债**：
- `gaze/ui/`（NiceGUI 旧版）已弃用，可删
- 旧五功能（explain/demo/probe/negative_space）的 prompt 与 `tools/modes.py` 函数 UI 已不用（被领读三档取代）→ 删或重新接入
- 前端 chunk 过大（Shiki+mermaid 全量打包）→ 可懒加载 / 拆包
- 仅有 smoke_*.py，无正式 pytest 套件 / CI
- 跨文件 go-to-definition、超大项目分块、多 provider —— 暂不做

## 工作流程
新功能先 `docs/specs/` → `docs/plans/`（我 review）→ 每个 task commit（引用 spec）→ 踩坑写 `docs/lessons/`、决策写 `docs/decisions/`

## 任务完成时强制输出
1 改了什么 2 为什么 3 影响范围(grep) 4 风险点(3个) 5 测试覆盖 6 未完成(TODO)
