面向 `kvclient` / `asu_store` / `Mooncake` 等多仓系统的 Agent Skills 仓库，兼容 Codex、Claude Code、Antigravity 等支持 `SKILL.md` 标准的客户端。

## 包含的 Skills

| Skill | 用途 | 适用场景 |
| --- | --- | --- |
| [kv-code-review](skills/kv-code-review/SKILL.md) | 架构级 PR 检视、反 AI 过度防御自检与知识库自演化 | 蓝区 GitHub PR 巡查、本地提 PR 前自检、Mooncake 上游合入预审、周期性反馈复盘 |

## 安装

在目标工作区运行：

```bash
npx skills add yumingyue624/kv-skills
```

或直接克隆本仓库，将 `skills/kv-code-review/` 复制到你的 Agent 技能目录（例如 `.agents/skills/kv-code-review/` 或 `.claude/skills/kv-code-review/`）。

## 给其他 Agent 的交接入口

如果你要把这个 Skill 交给另一个 Agent（Codex / Claude Code / Antigravity / 蓝区定时任务 Agent）接手运行，直接让对方先读 [HANDOFF.md](HANDOFF.md) 和 [skills/kv-code-review/SKILL.md](skills/kv-code-review/SKILL.md)。

## 运行单元测试

```bash
python -B -m unittest discover -s skills/kv-code-review/tests -v
```
