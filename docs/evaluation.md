# gaze 评估体系

> 怎么衡量「代码领读 agent」的好坏。本文调研了三个相关领域的评估方法并结合 gaze 定制。

## 0. 为什么难评 —— gaze 的三重身份

gaze 同时是三种东西，评估方法分别借三个领域：

| 身份 | 借鉴领域 | 核心关切 |
|---|---|---|
| **代码解释器** | 代码/文本摘要与解释评估 | 说得**对**、不**幻觉** |
| **自主 agent** | LLM agent 评估 | **任务完成**、工具用得对、稳定、省 |
| **导读老师** | 智能辅导系统(ITS)评估 | **教得好**、学生**真懂**、愿意读下去 |

单看一面都不够：解释很对但一次倒完 → 不是好领读；交互很顺但内容幻觉 → 害人。**必须三者合起来评。**

---

## 1. 五大评估维度

### A. 代码理解正确性（最致命，优先级最高）
agent 最危险的失败是**自信地胡说**。借代码/摘要评估的核心三指标：
- **Faithfulness 忠实性**：讲解是否忠于**真实代码**，不编造不存在的函数/行为/调用。（学界公认与人类判断最相关的是 LLM-as-judge，而非 BLEU/ROUGE。）
- **Correctness 正确性**：解释的逻辑、输入/输出、行为差异对不对。
- **Completeness 完整性**：关键点（核心逻辑、边界、副作用）有没有覆盖，还是漏了重点。
- **怎么测**：① LLM-as-judge（喂源码 + 领读输出，按 1–5 分打 faithfulness/correctness/completeness 并给理由）② **probe/弊端审视跑代码的真实输出是天然的忠实性锚**——声称的行为 vs 实跑结果对不对得上 ③ 高风险样本人工抽检。

### B. 导读教学质量（gaze 的灵魂）
借智能辅导系统(ITS)与 BEA 教学能力评估：
- **渐进性 / 一步一停合规率**：是否真的每步只讲一小步、以问题/确认结尾。**可自动测**（每步字数分布、是否疑问句结尾、是否一次讲完）。
- **教学性**（BEA 四维）：错误**定位**准不准（弊端审视）、是**引导**还是直接塞答案、反馈**可操作**(actionability)。
- **适应性**：用户说「没懂」后是否换了讲法/打比方，而非复读。
- **参与度 engagement**：ITS 研究强调 **pedagogy 与 engagement 的权衡**——只对不吸引人没用，只吸引人内容肤浅也没用，要兼顾。
- **learning gain（教学金标准）**：用户读完理解是否真提升。可做轻量 pre/post：让用户读前先猜（这函数干嘛/某输入输出），读后再答，对比正确率提升。
- **怎么测**：自动（渐进性）+ LLM-judge（教学四维）+ 用户主观（懂了吗/有用吗）+ 可选 pre/post 小测。

### C. Agent 行为质量
借 LLM agent 评估的**三层**（端到端 / 轨迹 / 组件）：
- **任务成功率 SR**：一次领读/triage/跳转是否顺利完成（不报错、出有效结果）。
- **工具使用质量**：调用对不对、有没有**浪费调用**（如反复读空 README——dogfood 已抓到过）；tool-call accuracy、参数对错。
- **轨迹效率 / progress rate**：达成理解用了几步、几次 LLM 调用、有无原地打转。
- **鲁棒性 / 可靠性**：边界输入（空 diff / 二进制 / 超大文件 / 中文路径 / 非 git 仓库）不崩；同一任务多跑几次稳定（看 pass^k 而非只 pass@1）。
- **幻觉率**：声称「读了/跑了」却没有，或编造工具结果。
- **成本**：token 数、LLM 调用数、时延。

### D. 定位与检索准确性（全局导读 / 跳转 / 结构图）
这几个有**客观 ground truth（ast）**，能自动算准确率：
- **函数跳转准确率**：点击跳转是否落到正确定义；同名歧义如何处理（precision）。← 对照 ast 符号表自动评。
- **结构图准确性**：call graph 的节点/边是否真实存在（precision/recall）。← 对照 ast 自动评。
- **项目地图准确性**：全局导读讲的目录分块/职责是否符合实际结构（部分可自动核对：提到的目录/文件是否真存在）。
- **「从哪读起」推荐质量**：推荐的入口/阅读路径是否合理（覆盖核心、顺序由浅入深）——LLM-judge + 人工。

### E. 系统与体验
借 ITS 可用性 + 工程指标：
- **延迟**：流式首 token、每步整体耗时。
- **稳定性**：HTTP/WS 错误率、断连率、**会话恢复成功率**（diffset 失效自动恢复）。
- **可用性**：SUS 量表、满意度、time-on-task、**完成率**（用户走完整段领读的比例，ITS 重要信号）。
- **流式体验**：agent 过程是否实时可见、不卡。

---

## 2. 评测方法（怎么落地）

**三种评测器**（互补）：
1. **自动**：有 ground truth 的——跳转/结构图 precision（对 ast）、一步一停合规（规则）、崩溃率（边界输入集）、token/时延。客观、可回归。
2. **LLM-as-judge**：没 ground truth 的——faithfulness/correctness/completeness/教学四维，5 分制 + 要理由（细粒度比二分类更准）。注意 judge 也会偏，需少量人工校准。
3. **人工**：高风险抽检 + 主观体验 + learning gain。最贵但不可替代（ROUGE 类与人类判断弱相关，人评是终审）。

**三层粒度**：
- **组件**：triage 评级准确率、跳转 precision、diff/文件解析正确率、结构图 precision。
- **轨迹**：每步领读质量、工具调用是否合理、有无浪费/幻觉。
- **端到端**：整次领读「让人真的懂了 + 没被误导」吗。

**黄金集（golden set）**：构造一组代表性任务并备好参考：
- 覆盖：多语言（先 Python）、不同规模（小函数/大文件/多文件项目）、**含已知 bug 的代码**（评弊端审视的发现率/误报率）、刁钻输入（空/二进制/中文/非 git）。
- 每项备：参考解释要点、已知 bug 清单、正确的符号/调用关系（ast 生成）。

**持续评估**：
- **dogfood**：gaze 领读自己（已有 `tests/dogfood.py`）——最快暴露真问题（已抓到「过时文档误导 agent」）。
- **回归**：每次改 prompt/逻辑，黄金集自动跑一遍，防退化。

---

## 3. 落地优先级（先盯这几个核心指标）

资源有限时，先建这 6 个（性价比最高）：

| # | 指标 | 为什么 | 怎么起步 |
|---|---|---|---|
| 1 | **Faithfulness 不幻觉率** | 最致命，骗人比没用更糟 | LLM-judge + probe 实证锚 |
| 2 | **一步一停合规率** | 领读灵魂，违背即跑偏 | 自动（步长/问句结尾），便宜 |
| 3 | **弊端发现率 / 误报率** | 弊端审视的硬价值 | 对「含已知 bug」黄金集算 recall/precision |
| 4 | **跳转 / 结构图准确率** | 有 ast ground truth，能自动 | 对 ast 算 precision，纯自动 |
| 5 | **崩溃率（鲁棒性）** | 别人仓库不规范，必须扛住 | 刁钻输入集，自动跑看报错 |
| 6 | **成本（token/步、时延）** | 体验 + 钱 | 已有 `llm_stats`，加时延埋点 |

**最小起步**：扩展 `tests/dogfood.py` → 一个 `eval/` 小框架：黄金集（几个 .py + diff + 已知 bug）+ 自动指标（4、5、6 纯自动）+ 一个 LLM-judge 脚本（1）。先跑通自动那几个，回归就有底了。

---

## 参考来源
- [Evaluating LLMs for Text Summarization (CMU SEI)](https://www.sei.cmu.edu/blog/evaluating-llms-for-text-summarization-introduction/)
- [G-Eval: LLM-as-a-Judge (Confident AI)](https://www.confident-ai.com/blog/g-eval-the-definitive-guide)
- [FineSurE: Fine-grained Summarization Evaluation](https://arxiv.org/pdf/2407.00908)
- [A review of faithfulness metrics for hallucination assessment](https://arxiv.org/pdf/2501.00269)
- [LLM Agent Evaluation Complete Guide (Confident AI)](https://www.confident-ai.com/blog/llm-agent-evaluation-complete-guide)
- [Evaluation and Benchmarking of LLM Agents: A Survey](https://arxiv.org/html/2507.21504v1)
- [TRAJECT-Bench: Trajectory-Aware Tool-Use Benchmark](https://arxiv.org/pdf/2510.04550)
- [A Comprehensive Review of AI-based Intelligent Tutoring Systems](https://arxiv.org/pdf/2507.18882)
- [Findings of the BEA 2025 Shared Task on Pedagogical Ability of AI Tutors](https://arxiv.org/pdf/2507.10579)
- [AI tutoring outperforms in-class active learning: an RCT (Nature Sci. Reports)](https://www.nature.com/articles/s41598-025-97652-6)
