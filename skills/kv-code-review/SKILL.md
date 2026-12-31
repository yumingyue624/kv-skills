---
name: kv-code-review
license: MIT
description: 面向 kvclient / asu_store / Mooncake 等多仓系统的架构级代码检视与自演化技能。支持蓝区 GitHub PR 巡查、本地提 PR 前自检（含反 AI 过度防御）、外部开源仓上游预审，以及基于历史检视回复与后续提交的定期知识库学习与自我演进。对外 PR 检视评论默认使用自然地道、有人味的英文，内部汇总与演进报告跟随用户语言。
---

面向系统代码的证据驱动检视与自演化工作流。核心原则：**有实锤才开口，像同事一起看代码，每次检视都能反哺下一次。**

## 第一步：加载知识库与确定模式

执行任何评审前，先按改动涉及的仓库/模块，快速浏览本技能目录下的轻量知识库：
- [knowledge/contracts.md](knowledge/contracts.md)：跨仓与模块硬契约（ABI、长度语义、生命周期、错误传播）。
- [knowledge/false-positives.md](knowledge/false-positives.md)：历史误报防重犯清单（避免在同一类前提上再次翻车）。
- [knowledge/known-limitations.md](knowledge/known-limitations.md)：已确认的已知限制（不再重复报，顺手检查本次是否已顺带修复）。
- 仅在“本地自检 / 上游预审”模式加载 [knowledge/style-antipatterns.md](knowledge/style-antipatterns.md)。

按任务选择对应工作流（按需读取参考文档，不要把无关规则塞满上下文）：
- **蓝区 GitHub PR 评审 / 批量巡查**：先读 [references/github-pr.md](references/github-pr.md)。每个 PR 最多 3 条独立实质意见（硬上限非目标数，没达标就是 0 条），仅在明确授权范围内发表。
- **本地变更自检 / 上游社区（如 Mooncake）合入预审**：先读 [references/local-and-upstream.md](references/local-and-upstream.md)。不限条数，按影响排序合并同一根因，额外扫描 AI 过度防御与上游边界泄漏。
- **定期学习与自我演进（复盘过往检视 + 拉取用户/评审回复沉淀基础库）**：先读 [references/evolve-loop.md](references/evolve-loop.md)。只产出复盘简报与知识库/设计文档更新草稿，不无监督改写核心规则。

## 核心检视铁律（所有模式通用）

1. **干净上下文，独立取证**：不要沿用写代码时的假设。只信当前仓库源码、共同祖先到 head 的真实 diff 和实测结果。
2. **先反向证伪，再下结论**：发现可疑点后，必须追完完整调用链——先查上游校验、下游补偿、调用方约定和已有测试能否排除该情形；查跨仓消费侧（例如改 `kv_semantics` 查 `external_store_plugin.h` 与 Mooncake 调用点、`ucm/store/asu`）。
3. **抓四类真正值钱的问题**：
   - **契约与状态机破坏**：对齐与逻辑长度混淆、部分写入误判命中、并发竞态（说清哪个操作没完成时另一个操作已能做什么）、Task/MR 生命周期泄漏。
   - **静默吞错与错误掩盖**：次路径成功掩盖主路径参数校验/一致性失败、未文档化的宽松 fallback、吞异常返回成功。
   - **diff 之外的旁路影响**：改了共享类型/返回语义/配置，破坏了未出现在本次 diff 中的调用方或默认构建矩阵。
   - **真实维护代价**：同一规则多处重复维护、把内部实现细节暴露进公共配置/ABI。
4. **能实测就不只靠猜**：优先用同一最小用例对比基线与变更（如利用 `FAKE` 后端、单测或桩库复现）。严格区分「实测结果」「源码推导」和「待确认前提」。对不受信任的外部 PR，优先静态分析；确需执行代码时必须在无凭据、无敏感挂载的隔离环境中运行。
5. **语言与去 AI 味**：**向 PR 作者提出的检视意见/问题默认使用简洁自然的英文**（同行工程师口吻）；聊天里的巡查汇总、本地自检说明与周报跟随用户语言。不用 `🔴 Critical`、`🟡 Warning`、`Confidence: 85%`、`Summary` 等机器模板；不替 Linter 挑格式毛病；没有真问题就直接说明检查范围与验证限制，不为了交差硬凑意见。
