团队核心契约与跨仓不变量清单（每条附来源，保持精简，总行数控制在 120 行以内）。

## KVClient（`kv_semantics`）

- **逻辑大小与物理对齐分离**（来源：UCM PR #1980）
  `exists_async` / Query 命中时返回的 `actual_size` / `valueSizes` 必须是各 Slice 有效逻辑字节数之和，**不得包含 ASU 存储布局内部的 512B 对齐空隙**；物理对象固定长度与对齐布局仅用于底层传输与寻址。消费侧（如 Mooncake 整对象读取）会用查询返回长度校验读出字节数。
- **Task 消费与超时语义**（来源：`kv_client.h` / `external_store_plugin.h`）
  `Wait` / `wait` 在任何结果下（包括超时与错误）都必须在所有底层内存访问结束后消费该任务；提交失败的异步调用不得残留句柄、描述符或未释放任务。
- **内存注册生命周期**（来源：`kv_client.h` / `external_store_plugin.h`）
  `UnregisterRegions` 不等待在途任务，调用方必须保证被排队或在途任务引用的缓冲区与注册句柄在 `Wait` 返回前保持有效；新增视图节点时需完成已有内存绑定后再切换路由快照。
- **FAKE 后端需对齐真实存储一致性语义**（来源：UCM PR #1991、#2026）
  修改 `fake_trans_provider` 时，需核查异常截断文件重新补写、分片并发写入以及部分分片命中判定，不能把残缺/半写入块误判为完整命中；若存在刻意简化限制，必须在文档与 `known-limitations.md` 明示。

## Mooncake ExternalStore 集成（`nrj868/Mooncake` <-> `kv_semantics`）

- **C99 插件 ABI 边界**（来源：Mooncake PR #16 `external_store_plugin.h`）
  Mooncake 侧只能通过固定布局的 C99 函数表 `mc_store_plugin` 交互，所有回调必须拦截 C++ 异常不得跨 ABI 传播；不得在 Mooncake 公共接口或默认构建中引入 `kvclient` / `asu` 强依赖。
- **组合读写失败语义不可掩盖错误**（来源：Mooncake PR #4）
  Native 存储与 External 存储双写/回退路径中，必须**先做统一参数校验再执行任一路径**；External 写入成功绝不能掩盖参数非法错误，也不得掩盖导致 Session 发布残缺 MEMORY 副本的本地写入失败。每个组合 API 必须明确文档化 Native/External 的成功/失败合并矩阵。
- **查询与读取回退条件**（来源：Mooncake `client_external_store.cpp`）
  仅在明确缺失或副本未就绪（`OBJECT_NOT_FOUND` / `REPLICA_IS_NOT_READY`）时才转向 External 存储查询与读取，其他错误码应直接向上传播。

## 公共 API 与配置面边界

- **禁止暴露内部实现常量到公共配置**（来源：UCM PR #1980）
  内部对齐字节数（如 `kAlignmentBytes`）等实现细节不暴露为公开配置字段（如 `offsetAlignmentBytes`），除非存在明确的外部部署差异需求。
- **通用连接器接口禁止带后端厂商前缀**（来源：UCM PR #1991）
  vLLM / SGLang 等通用运行时参数（如 `tp_size`、`tp_rank`）保持框架通用命名，不加 `asu_` 等特定存储后端前缀。
