# Epic 4 Context: 建立试验、状态快照与评价闭环

<!-- Compiled from planning artifacts. Edit freely. Regenerate with compile-epic-context if planning docs change. -->

## Goal

Epic 4 的目标是把试验从零散试错升级为可定义、可记录、可比较、可结论化的经营闭环。系统需要先稳定建立 Experiment 状态机和结果事实层，再把窗口事实固化为 State Snapshot，最后在此基础上生成可追溯的 Critic 评价与后续回放依据，避免继续依赖单一流量或临时汇总做经营决策。

## Stories

- Story 4.1: 实现 Experiment 定义与执行状态机
- Story 4.2: 实现 Experiment 结果归档的 MVP 路径
- Story 4.3: 实现 State Snapshot 生成与存储
- Story 4.4: 实现 Critic 五维评分服务
- Story 4.5: 实现 Critic 权重治理与回滚
- Story 4.6: 实现回放中心

## Requirements & Constraints

- Experiment 必须是独立领域对象，具备明确状态机、可查询迁移历史、终态原因，以及高风险动作的治理边界。
- Experiment 结果必须以 LedgerEntry 为事实源，通过显式结果关联与共享归因规则进入结果摘要；不允许直接绕过账本写“结论”。
- State Snapshot 必须作为独立实体存储，支持按对象和时间窗口查询历史，不能依赖实时重算，也不能让不完整快照伪装成正式判断依据。
- Critic 必须输出五维拆分、总分、建议状态和评分依据摘要，并且任何建议都要能追溯到时间窗口、输入来源和权重版本。
- 不允许只依据单一流量指标输出放量建议；当关键维度证据不足时，系统必须返回数据不足或证据不足结论，而不是勉强生成可执行建议。
- Critic 权重必须版本化并受治理约束，但 4.5 才负责变更、审计和回滚能力；在此之前，4.4 只能消费稳定的当前权重版本。
- Epic 4 的所有能力都需要为后续 Evolve、Stage Gate、Replay 提供稳定输入契约，而不是只服务当前 story 的临时计算。

## Technical Decisions

- 采用 Python 标准库、dataclass、sqlite3、SQL migration、unittest，不引入 ORM 或额外框架。
- Experiment、State Snapshot、Critic 应保持独立模块边界，通过 service/repository 注入连接，而不是把评分逻辑回塞到 experiment 或 control 内部。
- LedgerEntry 是统一事实源，source_type 至少支持 manual 和 adapter；所有上游输入都必须先落账本。
- State Snapshot 已在 4.3 先落地 experiment scope，formal-use completeness 目前锁定为 execution、operating、risk 三类覆盖必需；market 只作为可选观察输入。
- 当前最稳定的数据流是：Experiment 结果事实 + 时间窗口 + State Snapshot + Critic 当前权重版本 -> CriticEvaluation -> 建议状态。
- CriticEvaluation 是独立实体，且与 CriticWeightVersion 建立引用关系；编号规则应与现有对象保持一致，可读且稳定。
- 关键动作需要保留审计轨迹，领域事件或等价历史记录应能串联 ExperimentStarted、CriticEvaluated、RiskTriggered 等关键节点。

## Cross-Story Dependencies

- 4.4 直接依赖 4.1 的 Experiment 状态机与历史、4.2 的结果事实层、4.3 的 State Snapshot 与 formal-use gating。
- 4.5 依赖 4.4 已经稳定落地 CriticEvaluation 与当前权重版本消费接口，之后才扩展权重治理、审计和回滚。
- 4.6 依赖 4.3 的 Snapshot 和 4.4 的 CriticEvaluation 作为回放事实层；4.4 不能把评分依据压缩到无法解释的黑盒结果。