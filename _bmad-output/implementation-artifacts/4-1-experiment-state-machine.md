# Story 4.1: 实现 Experiment 定义与执行状态机

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a 系统实现者,
I want 建立 Experiment 的数据结构和状态机,
so that 每个试验都能按统一方式进入执行、完成或停止。

## Acceptance Criteria

1. 某个新建 Experiment 在成功标准或失败标准缺失时，系统必须阻止其进入 Running，并返回结构化缺失字段提示。
2. 某个中高风险 Experiment 在审批未完成时，系统必须阻止其从 Draft 直接进入 Running，并要求先进入 PendingApproval；只有低风险且无需审批的预定义路径才可从 Draft 进入 Approved。
3. 某个 Experiment 在状态流转时，系统必须支持 Draft、PendingApproval、Approved、Running、Completed、Stopped、RolledBack 全量状态，并提供可查询的状态流转历史或等价审计轨迹；对 Completed、Stopped、RolledBack 这三个终态，必须记录触发原因、发生时间和操作者。
4. Experiment 状态机至少满足以下合法迁移：Draft -> PendingApproval；低风险免审批路径 Draft -> Approved；PendingApproval -> Approved / Stopped / Draft；Approved -> Running / Stopped；Running -> Completed / Stopped / RolledBack；Completed、Stopped、RolledBack 为终态，不得直接回到 Running。
5. 所有非法状态迁移必须被阻断并保留可审计阻断原因；高风险试验上线动作必须继续尊重既有 ApprovalService 与 ProtectedActionService 边界，不允许旁路直接改写为 Running。
6. 某个 Experiment 进入 Completed 或 Stopped 时，系统必须记录 execution_result 与 critic_conclusion，或者显式标记为 data-insufficient；在三者都缺失时不得进入该终态。

## Tasks / Subtasks

- [x] 定义 Experiment 领域模型与稳定状态枚举（AC: 1, 2, 3, 4, 6）
  - [x] 在 Experiment 模块新增 ExperimentDraft、ExperimentRecord、ExperimentStatus 或等价模型，至少覆盖 experiment_no、hypothesis、ceu_ref、strategy_card_ref、window_start、window_end、budget_limit、success_criteria、failure_criteria、risk_level、approval_required、status。
  - [x] 为 Completed、Stopped、RolledBack 终态显式建模终态原因、终态时间和终态操作者，避免只靠自由文本或日志推断结束语义。
  - [x] 将审批要求、执行结果、critic_conclusion 与 data_insufficient 标记预留为稳定字段或兼容的空值字段，避免后续 4.2/4.4 再次重命名主记录结构。
  - [x] 新增 ExperimentTransitionRecord、ExperimentTransitionEntry 或等价历史模型，保证“查看状态流转”不是只看当前 status 的覆盖写结果。

- [x] 实现 Experiment 状态机服务与迁移规则表（AC: 1, 2, 3, 4, 5, 6）
  - [x] 新增 ExperimentService 或等价统一服务，集中校验创建、更新和状态迁移，不允许调用方直接写状态值。
  - [x] 将合法迁移矩阵固化为可测试规则，而不是分散的 if 判断，至少覆盖 Draft、PendingApproval、Approved、Running、Completed、Stopped、RolledBack。
  - [x] 对缺少 success_criteria / failure_criteria 的 Experiment，阻断进入 Running，并返回结构化缺失字段列表。
  - [x] 明确低风险免审批例外：只有风险等级满足低风险且 approval_required=False 的路径，才允许 Draft 直接进入 Approved；其余风险级别必须经过 PendingApproval。
  - [x] 终态 Completed、Stopped、RolledBack 一旦写入后必须保持终态，不得再直接回到 Running 或其他执行态。
  - [x] 对进入 Completed / Stopped 的请求，强制校验 execution_result、critic_conclusion 或 data_insufficient 三者至少其一成立，避免 Experiment 在“无结论终止”状态下被误标完成。

- [x] 接入既有治理与审批边界（AC: 2, 5）
  - [x] 对中高风险 Experiment 的上线或进入 Running 动作，通过既有 ApprovalService / ProtectedActionService 统一边界执行，而不是在 ExperimentService 内部自行发明审批字段流。
  - [x] 明确 experiment start / stop / rollback 中哪些动作属于受保护动作，并复用现有治理能力与审计语义，特别是“绕过审批上线高风险试验”必须被统一规则阻断。
  - [x] 保持审批前置检查与状态机迁移解耦：Experiment 模型只消费审批结果，不直接持有 ApprovalRequest 的临时状态机逻辑。

- [x] 实现 Experiment 持久化与查询接口（AC: 3, 4, 5, 6）
  - [x] 在持久化层新增 ExperimentRepository 或等价仓储，负责主表、编号序列和状态更新。
  - [x] 创建与更新接口必须走服务层校验后再落库，避免 repository 被直接用于绕过状态机。
  - [x] 明细查询必须保持只读，能返回当前状态、审批要求、终态信息和完整状态流转历史或等价审计轨迹，但不在读取时顺手修复状态。
  - [x] 状态迁移写入必须与主记录更新保持同一事务语义，防止出现当前状态已变化但历史轨迹缺失或乱序。

- [x] 补充测试（AC: 1, 2, 3, 4, 5, 6）
  - [x] 编写 Experiment 状态机单元测试，覆盖全部合法迁移和非法迁移阻断。
  - [x] 编写缺少 success_criteria / failure_criteria 时不能进入 Running 的负向测试。
  - [x] 编写中高风险 Experiment 审批前不可运行的集成测试，验证必须先进入 PendingApproval 或被治理边界阻断。
  - [x] 编写 Completed、Stopped、RolledBack 三种终态测试，验证终态原因与时间被记录且不能重新进入 Running。
  - [x] 编写低风险免审批例外测试，验证仅限预定义低风险路径可 Draft -> Approved。
  - [x] 编写状态流转历史测试，验证每次合法迁移和被阻断迁移都能留下可查询轨迹或审计记录。
  - [x] 编写 Completed / Stopped 终态缺少 execution_result、critic_conclusion 且未标记 data_insufficient 时的阻断测试。

### Review Findings

- [x] [Review][Patch] PendingApproval 可在没有任何审批完成证据的情况下直接推进到 Approved [src/domain/experiment/service.py:73]
- [x] [Review][Patch] 高风险 Experiment 的 Stopped / RolledBack 迁移没有复用既有 ProtectedAction 治理与审计边界 [src/domain/experiment/service.py:241]
- [x] [Review][Patch] 被阻断的审批迁移会丢失调用方提供的 approval_ref，导致 blocked history 无法完整审计尝试过的审批引用 [src/domain/experiment/service.py:240]

## Dev Notes

- Epic 4 的目标不是“多一个试验表”，而是把试验从随意试错升级为可定义、可执行、可终结、可追溯的正式系统对象；因此 4.1 的重点是稳定状态机与进入执行前的护栏，而不是结果归档或 critic 评分本身。
- 架构已将 Experiment 定义为独立模块，职责是管理试验定义、执行窗口与结果归档；本 Story 只需要先落地定义与执行状态机，结果归档将在 4.2 继续扩展。
- PRD 明确要求 Experiment 至少具备目标假设、关联 CEU、关联 Strategy Card、时间窗口、投入上限、成功标准、失败标准、风险等级、审批要求、执行结果和 critic 结论等字段；4.1 可以不实现完整评价计算，但必须把这些字段和 data-insufficient 出口纳入稳定数据契约。
- 之前 adversarial review 已指出 4.1 容易出现两类实现偏差：一是状态全集不完整，只实现 Draft / PendingApproval / Running 三段；二是迁移矩阵与中高风险审批约束互相冲突。此次 story 必须把这两个问题一次性固化为开发护栏。
- 另一个容易被忽略的偏差是只维护 Experiment 当前状态、不保留状态流转历史；这会让“查看状态流转”在实现上退化成读单行记录。4.1 必须把历史轨迹或等价审计能力作为显式交付物。
- PRD 还要求 Experiment 结束后必须形成明确结论或标记数据不足，因此 Completed / Stopped 终态不能只是“结束了”，还要能回答“结果是什么，或者为什么暂时无结论”。
- 当前仓库还没有 Experiment 模块实现，因此 4.1 应新增最小可审计后端能力，不要在这一条故事里提前扩张到账本结果关联、State Snapshot、Critic 打分或 Replay UI。
- Story 3.3 至 3.5 已建立统一治理边界、审批流和 breaker / rollback 语义；4.1 的高风险状态变更必须复用这些能力，而不是在 Experiment 自己塞一套审批字段和旁路逻辑。

### Technical Requirements

- 必须引入稳定的 ExperimentStatus 枚举，至少包含 Draft、PendingApproval、Approved、Running、Completed、Stopped、RolledBack。
- 合法迁移矩阵必须显式集中定义并可单元测试，不允许靠散落在多个方法里的条件分支拼出状态机。
- 必须提供可查询的状态流转历史或等价审计轨迹；仅覆盖写当前 status 不能满足“查看状态流转”的故事目标。
- success_criteria 与 failure_criteria 缺失时，Experiment 不得进入 Running；错误结果应是结构化阻断原因，而不是仅抛自由文本异常。
- 中高风险 Experiment 未完成审批前不得进入 Running；低风险免审批例外必须写成显式、可测试的规则，而不是隐式“默认批准”。
- Completed、Stopped、RolledBack 必须是终态；终态需要记录 reason、occurred_at、actor 或等价字段，防止后续回放和审计无法解释为何结束。
- Completed / Stopped 终态必须额外要求 execution_result、critic_conclusion 或 data_insufficient 标记至少其一存在，避免系统产生“已结束但无任何结论”的不诚实记录。
- 高风险试验上线动作必须继续走 Control 模块的 ProtectedActionService / ApprovalService 治理边界；禁止把“审批通过”塞成 Experiment 表上的一个布尔字段后直接改状态。
- 读取 Experiment 详情和状态历史的接口必须保持只读，不得在查询时自动补齐审批状态或暗中推进状态。

### Architecture Compliance

- 对齐模块职责：Experiment 模块负责试验定义、执行窗口与结果归档，因此 4.1 应新建独立 Experiment 领域服务，而不是把试验状态塞回 Strategy 或 Control 模块。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L180]
- 对齐架构状态机：Experiment 已声明建议状态为 Draft、PendingApproval、Approved、Running、Completed、Stopped、RolledBack，中高风险 Experiment 不可从 Draft 直接跳到 Running。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L470]
- 对齐审批架构：审批应继续采用独立 ApprovalRequest，而不是在业务主表直接塞审批字段历史。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L482]
- 对齐禁止自动化保护架构：绕过审批上线高风险试验属于默认受保护动作，必须通过 Control 模块统一维护的 ProtectedActionRule 检查。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L490]
- 对齐 PRD 数据契约：Experiment 至少需要编号、目标假设、关联 CEU、关联 Strategy Card、时间窗口、投入上限、成功标准、失败标准、风险等级、审批要求、执行结果和 critic 结论。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L225]
- 对齐 PRD 验收：未填写成功/失败标准的 Experiment 不允许进入执行；中高风险 Experiment 未审批不得进入执行；结束后必须能形成明确结论或标记数据不足。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L428]
- 对齐架构事件审计方向：关键动作应通过领域事件或等价审计轨迹串联，避免模块间状态变化无可回放证据。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L88]
- 对齐 adversarial review：Story 4.1 必须完整吸收 Completed、Stopped、RolledBack 终态，并把合法迁移表写清楚，避免“有状态无迁移约束”或“审批约束与迁移表冲突”。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md#L21]

### Library / Framework Requirements

- 继续沿用当前仓库既有的 Python 标准库、dataclass、sqlite3、unittest 与 migration 机制，不引入工作流框架、ORM 或 Web 框架。
- 领域逻辑优先放在 src/domain/experiment/，并遵循现有 src/domain/strategy/、src/domain/control/ 的 service + models 拆分模式。
- 持久化实现优先放在 src/infrastructure/persistence/experiment/，schema 初始化继续复用现有 repository initialize_schema 链路风格。
- 时间字段继续使用 datetime 与 UTC，与 Approval、Strategy、Control 已有实现保持一致。

### File Structure Requirements

- 建议新增 src/domain/experiment/models.py、src/domain/experiment/service.py、src/domain/experiment/__init__.py，保持与 Strategy、Control 模块一致的边界组织。
- 建议新增 src/infrastructure/persistence/experiment/repository.py 与对应 __init__.py，处理 Experiment 编号序列、主记录和状态更新。
- 若需要与审批或治理服务联动，应通过 Protocol 或显式依赖注入接入现有 ApprovalService / ProtectedActionService，而不是在 experiment repository 内直接调用其他模块实现。
- 单元测试优先放在 tests/unit/experiment/；集成测试优先放在 tests/integration/experiment/，并在需要时增加 experiment + approval / control 联合测试。
- 当前仓库尚无任何 experiment 相关实现文件，4.1 应建立最小后端骨架，但不要把 4.2 的结果归档、4.3 的 snapshot、4.4 的 critic 评分抢进这一 story。

### Testing Requirements

- 必须覆盖全量状态枚举及其合法迁移矩阵。
- 必须验证 success_criteria / failure_criteria 缺失时不能进入 Running。
- 必须验证中高风险 Experiment 在审批完成前不能从 Draft / Approved 非法进入 Running。
- 必须验证低风险免审批例外仅发生在预定义允许路径。
- 必须验证 Completed、Stopped、RolledBack 终态记录 reason 和 occurred_at，且终态后不能直接回到 Running。
- 必须验证状态流转历史或等价审计轨迹按顺序可查询，不会因主记录覆盖写而丢失之前的迁移证据。
- 必须验证 Completed / Stopped 在没有 execution_result、critic_conclusion 且未声明 data_insufficient 时被阻断。
- 必须验证 Experiment 明细查询保持只读，不会在读取时推进状态或补写字段。
- 必须验证高风险上线动作经过既有 ProtectedActionService / ApprovalService 边界，而不是直接改 Experiment.status。

### Previous Story Intelligence

- Story 3.5 刚把 rollback / recovery 的高风险动作彻底收口到统一治理边界，说明本仓库已经明确反对“领域模块自己偷偷旁路治理”；4.1 的高风险试验上线必须遵守同样原则。
- Story 3.5 继续沿用了 dataclass 模型、显式状态枚举、结构化阻断原因、repository + service 分层和 unittest 全回归模式；4.1 应复用这套实现风格。
- Story 3.5 的收尾 CR 还暴露出“绕开统一审计边界会丢失 blocked audit”的问题，因此 4.1 在处理高风险上线 / 停止 / rollback 相关治理动作时，应优先保证审计语义不丢失。
- Strategy 模块已经建立了集中状态迁移服务与 transition history 的模式；Experiment 状态机可以复用这种“集中 blocking_reason + append-only history / 审计”的设计思路，但不要强行耦合到 StrategyCard 现有表。

### Project Structure Notes

- 当前仓库已有 src/domain/strategy/、src/domain/control/、src/infrastructure/persistence/strategy/、src/infrastructure/persistence/control/ 等成熟模式，但没有任何 src/domain/experiment/ 或 experiment persistence 目录。
- 当前 git 主分支最近提交聚焦 Epic 2 / Epic 3 workflow artifacts，说明 4.1 是 Epic 4 的第一条真正实现上下文故事，需要在 story 中把文件落点和范围边界讲清楚，降低 dev agent 自行发明结构的风险。
- 新测试目录若新增 tests/unit/experiment/ 或 tests/integration/experiment/，记得放置 __init__.py，否则 unittest discover 可能跳过该目录。

### References

- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L596)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L180)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L470)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L225)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L428)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md#L21)
- [/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/3-5-four-level-rollback-and-recovery.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/3-5-four-level-rollback-and-recovery.md)
- [/workspace/Glimpse-2.0/src/domain/strategy/service.py](/workspace/Glimpse-2.0/src/domain/strategy/service.py)
- [/workspace/Glimpse-2.0/src/infrastructure/persistence/strategy/repository.py](/workspace/Glimpse-2.0/src/infrastructure/persistence/strategy/repository.py)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Completion Notes List

- 已根据 sprint-status 自动定位下一条 backlog story 为 4-1-experiment-state-machine，并将 Epic 4 从 backlog 推进为 in-progress。
- 已为 Story 4.1 补齐完整状态集合、合法迁移矩阵、终态约束和高风险审批前置规则，避免开发阶段再次出现“有状态无规则”或“审批约束冲突”的老问题。
- VS remediation: 已补充状态流转历史/审计轨迹要求，以及 Completed / Stopped 必须具备 execution_result、critic_conclusion 或 data_insufficient 出口的实现与测试护栏。
- 已结合 PRD、架构和 adversarial review，把 Experiment 最小数据契约、治理边界要求和终态审计要求写成开发护栏。
- 已显式约束 4.1 的实现范围为 Experiment 模块最小后端骨架，不提前扩张到账本结果关联、State Snapshot、Critic 打分或 Replay UI。
- 已把 3.5 的最新治理经验纳入 Previous Story Intelligence，提醒后续实现不要在 Experiment 模块自行旁路 ApprovalService / ProtectedActionService。
- 已新增 Experiment 领域模型、状态机服务、SQLite 仓储、迁移脚本与 experiment 单元/集成测试，形成最小可审计后端骨架。
- 已将高风险上线动作接入新的 protected action rule start-high-risk-experiment，并保持阻断迁移与允许迁移都写入可查询 history。
- 已完成 DS 期间暴露的两处实现级修复：修正 experiment migration 对 protected_action_rules 的 seed 列名，修正 experiment 单测时间基准错误。
- 已同步更新 protected action seed 稳定性集成测试，使其覆盖新增 experiment 治理规则，并通过 134 项全量 unittest 回归。
- 已完成新一轮 4.1 CR fix：PendingApproval -> Approved 成功迁移会保留 approval_ref 到 queryable history；未知 approval_ref 会返回结构化阻断原因 experiment-approval-not-found，而不是抛异常中断状态机。
- 已完成 4.1 第三轮 CR fix：被阻断的 PendingApproval -> Approved 迁移现在也会保留调用方提供的 approval_ref 到 blocked history，确保非法审批引用尝试仍可完整审计；修复后复审 clean。

### Debug Log References

- create-story: `/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/sprint-status.yaml`
- create-story: `/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md`
- create-story: `/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md`
- create-story: `/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md`
- create-story: `/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md`
- create-story: `git log --oneline -5`
- dev-story: `python -m unittest tests.unit.experiment.test_service tests.integration.experiment.test_repository_and_service`
- dev-story: `python -m unittest discover -s tests -t . -p 'test_*.py'`
- cr-fix: `python -m unittest tests.unit.experiment.test_service tests.integration.experiment.test_repository_and_service`
- cr-fix: `python -m unittest discover -s tests -t . -p 'test_*.py'`
- cr-fix-2: `python -m unittest tests.unit.experiment.test_service tests.integration.experiment.test_repository_and_service`
- cr-fix-2: `python -m unittest discover -s tests -t . -p 'test_*.py'`
- cr-fix-3: `python -m unittest tests.unit.experiment.test_service tests.integration.experiment.test_repository_and_service`
- cr-fix-3: `python -m unittest discover -s tests -t . -p 'test_*.py'`

### File List

- _bmad-output/implementation-artifacts/4-1-experiment-state-machine.md
- _bmad-output/implementation-artifacts/sprint-status.yaml
- src/domain/experiment/__init__.py
- src/domain/experiment/models.py
- src/domain/experiment/service.py
- src/infrastructure/persistence/control/__init__.py
- src/infrastructure/persistence/experiment/__init__.py
- src/infrastructure/persistence/experiment/repository.py
- src/infrastructure/persistence/migrations/0010_create_experiments.sql
- tests/integration/control/test_repository_and_service.py
- tests/integration/experiment/__init__.py
- tests/integration/experiment/test_repository_and_service.py
- tests/unit/experiment/__init__.py
- tests/unit/experiment/test_service.py

## Change Log

- 2026-04-17: 创建 Story 4.1 implementation artifact，整合 Epic 4.1、架构、PRD、adversarial review、Story 3.5 的最新治理经验与当前仓库结构约束，并将 sprint-status 中 epic-4 更新为 in-progress、4-1 更新为 ready-for-dev。
- 2026-04-17: Validate Story 4.1 后补齐两项关键护栏：状态流转必须保留可查询历史/审计轨迹；Completed / Stopped 必须形成 execution_result、critic_conclusion 或 data_insufficient 三选一的明确结论出口。
- 2026-04-17: 完成 Story 4.1 DS，新增 Experiment 领域模型、状态机服务、SQLite 仓储、0010 migration 与 experiment 单元/集成测试；修复 migration seed 列名与测试时间基准问题，并通过 experiment 定向 8 项与全量 unittest 134 项回归验证。
- 2026-04-17: 完成 Story 4.1 CR fix，补齐 PendingApproval -> Approved 的真实 approval_ref 校验，并将高风险 stop / rollback 接入 ProtectedAction 治理边界；回归通过 experiment 定向 12 项与全量 unittest 134 项验证。
- 2026-04-17: 完成 Story 4.1 第二轮 CR fix，保留 PendingApproval -> Approved 成功迁移的 approval_ref 审计链路，并将未知 approval_ref 收口为 experiment-approval-not-found 结构化阻断；回归通过 experiment 定向 14 项与全量 unittest 134 项验证。
- 2026-04-17: 完成 Story 4.1 第三轮 CR fix，补齐 blocked approval 路径的 approval_ref 审计链路；复测通过 experiment 定向 14 项与全量 unittest 134 项，并在最终复审中达到 clean review。