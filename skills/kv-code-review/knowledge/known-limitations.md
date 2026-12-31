已确认的已知限制与文档同步追踪表。用于两件事：
1. 检视新 PR 时不再对已登记且明确延后处理的已知限制重复发评；
2. 当后续修复 PR 合入或文档补齐时，在定期演进中主动剪枝移除过期条目。

## 活跃条目

（当前暂无未解决的活跃条目；新发现的已确认限制在此登记，修复合入后及时剪枝。）

## 最近已剪枝（待下次演进确认后移除）

- **FAKE 后端多 group 合并文件下的部分分片命中**（来源：`ModelEngine-Group/unified-cache-management#2026`）
  - **剪枝依据**：2026-12-30 `develop` 已合入 `[Feat] Report KVClient FAKE keys as present only after all fragments are written`，FAKE 后端已补齐分片完整写入校验。
