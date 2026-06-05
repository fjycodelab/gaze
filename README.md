# gaze — AI 代码领读 agent

> 让人跟上 AI 生 code 的速度：不只 review diff，还能**带读文件、理解整个项目**。
> 核心是「**人在回路的代码领读**」——像导游一步步带你读懂，每次只讲一步，由你来推进，而不是甩给你一份自动报告。

## 能做什么

- **输入源**：git diff（工作区 / `a..b` 范围 / 单个提交）、提交历史树（点节点看其 diff）、粘贴 diff、**浏览项目文件**（整文件带读）
- **Triage 分诊**：所有改动块按风险排序、打标签
- **领读三档**（对话式、一步一停，可「继续 / 没懂 / 跑个例子 / 追问」）：
  - 🌍 **全局机理**：把项目文件树当地图，从全貌不断缩小到目标文件的位置
  - 🔬 **专注逐行**：逐段逐行带读选中的代码
  - 🎯 **弊端审视**：逐个指出风险，能在沙箱跑极端输入实证
- **辅助**：结构关系图（局部 call graph）、函数名点击跳定义（同文件）、Shiki 语法高亮、可拖拽分栏

## 启动

```bash
# 后端（用 gaze conda 环境的 python）
python run.py          # → 浏览器自动打开 http://localhost:8080

# 改了前端代码后需重新打包（产物入 gaze/server/static，不入库）
cd web && npm run build
```

Windows 下可直接双击 `start.bat`。只改后端时重启 `run.py` 即可，无需重新 build。

## 技术栈

- **后端** Python：FastAPI（REST + WebSocket 流式）+ 自建 agent loop（`while tool_use`）+ ast 结构分析 + subprocess 沙箱
- **前端** React + TypeScript + Vite + Mantine + Shiki（高亮）+ mermaid（关系图）
- **LLM**：`llm_tools.ToolLLM`（Anthropic 原生 tool-use；凭证在 `.env` 的 `NASCD_LLM_*`）

> 架构细节与开发约定见 [`CLAUDE.md`](CLAUDE.md)。
