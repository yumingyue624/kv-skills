团队统一代码风格与反 AI 过度防御规范（供本地自检、编码期参考与上游预审使用，总行数控制在 120 行以内）。

## 反 AI 过度防御（附真实案例）

### 1. 边界严格校验，内部信任不变量
Public API、C ABI 和外部配置解析入口校验一次即可；**如果下层函数已明确定义空输入或前置条件语义，上层调用方直接调用，不再层层套娃判空。**
- **反例**（来源：Mooncake PR #5）：`BatchGetExternalAsync` 内部已处理 `keys.empty()` 并返回空 `ExternalStoreTaskGuard`，调用方仍在外层先写 `if (!keys.empty()) { ... }`。
- **正例**：直接调用 `BatchGetExternalAsync` 并初始化 guard，保持调用路径单一清晰。

### 2. 禁止“宽松兜底”掩盖真实错误
不要在内部路径随手写 `try { ... } catch (...) { return OK; }`、静默返回空默认值，或用次路径成功覆盖主路径错误。
- **反例**（来源：Mooncake PR #4）：先并发提交 native 与 external 写，external 成功后把参数校验错误或失败的本地写吞掉，导致后续发布不完整副本。
- **正例**：先完成确定性校验，再执行写入；按明确的失败矩阵合并结果，保留真实错误码。

### 3. YAGNI：不私自扩张公共 API、配置与抽象层
不为假想的未来需求新增配置项、开关或单实现的套壳接口。
- **反例**（来源：UCM PR #1980）：将内部对齐常量 `offsetAlignmentBytes` 暴露到公开结构体 `kv_types.h`。
- **正例**：直接使用内部常量 `kAlignmentBytes`，保持公开配置面最小。

### 4. 外科手术式改动（Surgical Changes）
PR diff 只包含本次任务必需的变更，不做顺手格式化无关文件、顺手重命名邻近符号或“顺便重构”。

### 5. 注释只写契约、所有权与“为什么”
禁止写“翻译代码字面意思”或“按上次 review 改为 X”的过程式注释。
- **标杆**：参考 `external_store_plugin.h` 顶部注释——简短交代生命周期、并发安全、所有权归属与错误后资源状态。

## 多仓风格隔离（防止串味）

| 维度 | UCM（`kv_semantics` / `ucm/store/asu`） | Mooncake 上游（`kvcache-ai/Mooncake`） |
| --- | --- | --- |
| 格式化 | `.clang-format` 100 列、函数左大括号换行 | `.clang-format` 80 列、Google 风格、`SortIncludes: false` |
| 命名与返回 | 驼峰成员 `fooBar_`、`Status` + 输出参数 | `snake_case`、`tl::expected<T, ErrorCode>` |
| 版权头 | 保留仓库标准 MIT/Huawei 头部 | 遵循 Mooncake 文件既有头与 `CONTRIBUTING.md` |
| 耦合红线 | 可依赖内部 `kv::` 类型与配置 | 仅依赖 C99 `external_store_plugin.h`，零 `asu`/`kvclient` 耦合 |
