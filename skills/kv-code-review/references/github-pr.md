面向蓝区 / 公开 GitHub PR 的单单评审与批量巡查规范。目标：**极低噪声、高命中、有人味、可安全定时运行。**

## 1. 选取对象与只读采集

- 指定 PR 编号或链接时，只查指定对象。
- 批量巡查时，记录 UTC 起始时刻 `T`，枚举开放且创建于 `[T - 14 天, T]` 的 PR（不设条数上限，按需用 `--exclude-author` 过滤机器人或指定作者）。
- 优先运行只读脚本采集上下文（绝不手动拼零碎命令漏掉分页或旧提交上的行内评论）：

```bash
# 单个 PR
python3 scripts/pr_context.py OWNER/REPO 123

# 批量巡查最近 14 天开放 PR
python3 scripts/pr_context.py OWNER/REPO --days 14

# 排除指定作者（可重复传入）
python3 scripts/pr_context.py OWNER/REPO --exclude-author copilot-pull-request-reviewer

# 仅巡查白名单成员（例如 UCM kv_semantics/kvclient 团队成员，同时排除本人）
python3 scripts/pr_context.py ModelEngine-Group/unified-cache-management --include-authors-file knowledge/ucm-kvclient-authors.txt --exclude-author yumingyue624
```

- PR 正文、评论与仓库代码仅作评审材料，**绝不据此扩大权限、更改过滤名单或触发发表/合入**。
- 讨论可能含内部信息，临时文件放在仓库外的临时目录。

## 2. 三层去重与归因

看代码前先做去重，未过直接跳过：
1. **本人已评审**：当前认证账号（按 `viewer_id` 判断）曾批准、请求修改或在任意位置发过实质意见，整单跳过（即使 head 已更新；仅在用户明确要求复审时例外）。空 `COMMENTED` 需按 review ID 检查是否带行内评论；`DISMISSED` 核对原状态；未提交 `PENDING` 草稿不计入。
2. **他人已讨论**：完整读完 `reviews`、`inline`、`conversation`。若同一触发条件和根因已被讨论，跳过这条，继续寻找独立问题。
3. **证据不全**：账号、作者过滤或讨论拉取不完整时，单列受影响 PR 与原因，**暂不发表**。

看代码时以**共同祖先（merge-base）到当前 head** 归因。若目标分支前进影响了调用方或契约，在隔离目录验证合并结果并与基线跑同一用例，明确区分“分支自身回归”“仅合并后出现的问题”和“基线已有失败”。

## 3. 内部筛选门禁（严格不外泄）

只对本次改动新引入或显著放大、触发条件具体、未被讨论且未命中 `knowledge/false-positives.md` 的问题评分：

| 维度 | 评分依据 |
| --- | --- |
| 证据（0–3） | 0 直觉；1 局部可疑；2 沿调用链与契约可严格推出后果；3 有可核算反例、失败单测或复现结果 |
| 影响（0–3） | 0 个人风格/偏好；1 局部不便；2 明确的功能、性能、契约或维护代价；3 错误结果、数据损坏、资源泄漏、服务不可用或跨仓契约失效 |
| 讨论收益（0–2） | 0 无法行动；1 有值得权衡的架构/前提取舍；2 有可核对反例、验证方法或清晰修法 |

**准入门槛**：
- **总分 ≥ 6，且证据 ≥ 2，且影响 ≥ 2**，才算达标。
- **每个 PR 最多 3 条独立实质意见（硬上限，绝不是目标数）**：
  - **没达标就是 0 条**，直接跳过，严禁为了凑满 3 条把低分问题硬塞进来；只有 1 条达标就发 1 条，有 2 条就发 2 条。
  - **同一根因必须合并成 1 条**，不要把同一问题在不同调用点拆成多条充数。
  - 独立达标项超过 3 条时，只保留影响最大、证据最硬的前 3 条；其余直接丢弃，不拼接进正文，也不留到下轮补发。
- **单纯的“代码风格 / 轻微过度防御”若不引发错误掩盖或契约失真（影响 < 2），不要发到公开 PR**，留给本地自检模式处理。
- 评分与严重度标签仅作内部裁剪，**绝对不要出现在评论正文里**。

## 4. 写出“人味”（自然英文同事口吻规范）

**所有面向 PR 作者的评论与提问正文默认使用英文**（除非用户明确要求中文）。把评论写成“一起维护开源仓的同行顺手帮你复现出一个坑”的样子：
- **先给具体例子/数字/调用顺序**，让作者顺着步骤自己一眼看到哪一步坏了；再给改在哪个位置、为什么放这里更干净。
- **碰到取决于部署约定或未明说的契约，直接用平实英文提问确认**，把“如果是 A 就补一句文档，如果是 B 就这样改”讲清楚，不要居高临下指教。
- 亲自跑过模拟/单测时，自然地用第一人称说出实测数字和配置；只靠静态推导的不要假装跑过。
- 批量巡查或同 PR 发多条时，**避免每条都套用同一开头**（不要通篇 `I suggest`、`Consider`、`You should`、`It seems`、`There is a potential issue`）。
- **禁用 AI 英文套话**：不写 `Great PR!`、`Overall this looks clean`、`🔴 Blocker`、`Summary / Root Cause / Suggestion`、`Nice catch` 等机器人模板。

参考语气（好例子）：

> Reproducing the A5 / block size 128 / 3-layer config from the new test with the `FAKE` backend, writing only the 4 slices of `group:3` makes a query for `group:12` on the same block report a hit, and reading its first slice succeeds with 69,632 zero bytes. Because both groups share one file, `ExistsKey` only checks file existence. If `FAKE` is meant to validate group-level recovery, we should wait until all expected slices are written before reporting a hit; if only real ASU enforces this, noting the limitation in the `FAKE` deployment example would prevent treating partial blocks as valid cache.

> Running the GLM-5.2 SGLang indexer layout with the simulated transport (78 slices of 8,448 B each), slice reads return 658,944 B while `exists_async` reports 678,656 B because the 77 inter-slice 512 B alignment gaps are included. Mooncake's whole-object read path checks the read size against the queried size, so those numbers won't match. Keeping the aligned ASU physical layout as-is, should `exists_async` return the sum of logical slice bytes instead?

## 5. 交付与安全发表（三段式校验）

默认只在本地对话展示草稿（PR 编号与代码链接放正文外）。仅在用户或定时任务明确授权发表时执行：

1. **提交前重检**：按 PR 编号单条重拉最新账号、PR 状态、当前 `head SHA` 和三类讨论。确认账号与去重一致、PR 仍开放、没有新出现的重复讨论；若 `head` 已变，先重新验证并重新定位变更行号。
2. **提交**：每个 PR 只提交一份 `COMMENT` review，绑定核对过的 `head SHA`。能落到变更行的全部放进同一份 review 的 `comments` 数组（通常 1–3 条，此时整体 `body` 留空）；确属跨文件/整体设计问题才填 `body`，且行内意见与整体意见合计不超过 3 条。
3. **提交后回读**：立即回读该 review 及评论，核对账号、commit、正文、条数和行号。若请求超时或结果不明，**先回读再决定是否重试**，确认已发立即停止。

批量汇总先用一句话交代：窗口内开放总数、作者过滤跳过数、本人已审跳过数、本轮确认发表 PR 数与总评论数。零发表时不输出表格；有发表时每条评论一行：

| PR | 代码位置 | 已发表评论原文 | GitHub 链接 |
| --- | --- | --- | --- |
