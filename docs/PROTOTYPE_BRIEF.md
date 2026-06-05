# gaze 体验原型 —— 工作提示词 (self-brief)

> ⚠️ **已过时（历史存档）**：这是最早的原型纲领（当时 NiceGUI + 五功能 explain/probe/predict/negative-space）。
> 当前真实形态（React 全栈 + 领读三档：全局机理/专注逐行/弊端审视）请看 [../README.md](../README.md) 与 [../CLAUDE.md](../CLAUDE.md)。
>
> 这是「跳过方法论、直接出成品」这一轮的执行纲领。正式版 gaze 仍按 CLAUDE.md 走。

## 目标
交付一个能跑、功能完整的 gaze 原型，让用户先**上手体验**，再决定：调整方向 / 基于此改进 / 重新设计。

## 必做功能（全部要有）
1. **diff 输入**：选 git 仓库 + ref（未提交改动 / 两个 ref 之间），或直接粘贴 unified diff
2. **Triage**：agent 自动给所有 hunk 按风险排序 + 打标签（高/中/低 + 类别 + 一句话原因），mechanical change 标出
3. **Explain**：选中 hunk，agent 解释「做什么 / 为什么」，**可下钻**到 hunk 里调用的函数（agent 去仓库找定义再解释）
4. **Probe**：agent 针对 hunk 生成对抗 / 边界输入，在**沙箱**里实际跑，展示真实行为
5. **Predict**：用户**先输入猜测**（这段干嘛 / 这个输入会怎样），提交后 agent 才揭晓对错（强制先猜）
6. **Negative-space**：agent 找「应该有但没有」的东西（错误处理 / 边界 / 并发 / 回滚）

## 灵魂（不可违背）
- **人在回路**：agent 的中间过程（在 read 什么 / grep 什么 / 跑什么）必须**流式可见**，不是只给结论
- 关键节点人驱动：人选 hunk、人先 predict、人决定深挖哪
- 不做成「一键全自动报告机」

## 技术
- LLM：复用 `llm_tools.py` 的 `ToolLLM`（原生 tool-use，已验证可连）
- Agent：自建 `while tool_use` loop + 工具 dispatch（参考 learn-claude-code s01/s02）
- Agent 工具：read_file / grep / list_dir / run_bash（受限）/ run_python（沙箱）
- 5 个功能 = 5 种「给 agent 的任务模式」，复用同一套 loop + 工具，区别在 system/任务 prompt
- Prompt 独立成文件存 `prompts/`
- 沙箱：subprocess + timeout（参考 s02 run_bash）
- UI：NiceGUI（纯 Python，内置 CodeMirror，流式更新）
- 环境：conda env `gaze`（py3.11），装 anthropic / python-dotenv / nicegui

## 结构（原型用扁平包，求快；正式版迁 src/gaze）
```
gaze/                 项目根
  gaze/               python 包
    diff/             diff 解析 + 数据模型
    sandbox/          代码执行沙箱
    llm/              ToolLLM 封装
    agent/            loop + events + agent 工具
    tools/            5 个 review 模式
    ui/               NiceGUI 界面
  prompts/            5 个模式的 prompt
  run.py              入口
  llm_tools.py        (现有) LLM 客户端
  .env                (现有) NASCD_LLM_* 凭证
```

## 验证
- 自己 smoke test：能 import、能解析样例 diff、能起 UI、能真实调一次 LLM
- 开**干净子 agent**（无本对话上下文）做端到端测试 —— 不知作者意图，能更客观暴露问题

## 原型阶段明确不追求
完美错误处理 / 性能 / 多语言深度 / 打包发布 / 鉴权 / 严格方法论文档
