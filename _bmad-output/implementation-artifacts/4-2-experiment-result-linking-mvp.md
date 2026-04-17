# Story 4.2: 实现 Experiment 结果归档的 MVP 路径

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a 运营者,
I want 先以可追溯的手工或半自动方式把 Experiment 结果关联到账本,
so that 第一阶段先得到可靠闭环，再逐步升级为自动关联。

## Acceptance Criteria

1. 某个处于 Running 的 Experiment 在出现执行动作、经营结果或风险事件时，系统必须支持把相关 LedgerEntry 显式关联到该 Experiment，并把关联来源稳定标记为 manual 或 adapter。
2. 某条 LedgerEntry 已经关联到一个 Experiment 时，系统必须默认阻断其再次关联到另一个 Experiment；只有在显式共享归因模式下才允许继续。
3. 某条 LedgerEntry 进入显式共享归因模式时，系统在结果摘要、事件回放或汇总计算中必须显示共享归因标记、分摊规则和参与对象；若未定义分摊口径，则该记录不得进入正式汇总。
4. 共享归因提交多段分摊比例时，系统必须校验所有分摊比例总和等于 100%；不满足时不得保存，也不得进入正式汇总。
5. 某个对象尝试开启显式共享归因模式时，系统只允许具备治理发起或治理审批权限的角色提出或批准该模式，并必须校验当前对象类型与账本类型是否位于允许共享的白名单内。
6. Experiment 执行结束后，系统在详情页或等价明细查询中必须能够显示完整结果摘要，并明确标记当前结果关联是手工、半自动还是自动完成。

## Tasks / Subtasks

- [x] 扩展 Experiment 结果关联领域模型（AC: 1, 2, 3, 4, 6）
  - [x] 在 Experiment 模块新增 ExperimentResultLink、SharedAttributionAllocation、ExperimentResultSummary 或等价稳定模型，明确 LedgerEntry 与 Experiment 的关联关系、关联来源、共享标记、参与对象与聚合资格。
  - [x] 保持 4.1 已建立的 ExperimentRecord 主结构稳定，不重命名 execution_result、critic_conclusion、data_insufficient 等字段；4.2 新增能力应通过关联模型扩展，而不是回写破坏主记录契约。
  - [x] 显式建模“共享归因未完成定义”的状态，例如 allocation_defined/include_in_formal_aggregation 或等价字段，避免调用方仅靠空列表猜测是否可汇总。
  - [x] 为结果摘要建立稳定的查询输出结构，至少覆盖 ledger entry 列表、来源构成、共享归因标记、分摊口径、参与对象与汇总资格。

- [x] 实现 Experiment 结果关联服务与阻断规则（AC: 1, 2, 3, 4, 5, 6）
  - [x] 在 ExperimentService 内新增 link_result_entry、configure_shared_attribution、get_result_summary 或等价统一服务入口，不允许调用方直接绕过服务层写关联表。
  - [x] 关联服务必须先校验目标 Experiment 处于允许归档结果的状态；至少 Running 可以关联，终态查询可读，是否允许终态补录必须以显式规则实现而不是默认放开。
  - [x] 对同一 LedgerEntry 的二次归因，默认返回结构化阻断原因；仅当调用方显式进入共享归因模式且通过白名单与权限检查后才允许保存。
  - [x] 共享归因分摊规则必须集中校验，总和必须精确等于 100%；任何未满足的方案都不得落库，也不得被结果摘要视为正式汇总输入。
  - [x] 结果摘要必须把 manual、adapter、auto 三种来源语义稳定输出；4.2 允许前两者落地，但需要为后续自动关联保留兼容值，不得未来再改枚举语义。

- [x] 接入既有治理边界与白名单规则（AC: 2, 3, 5)
  - [x] 显式共享归因模式不得成为裸开关；当对象类型或 ledger_type 触发更高治理要求时，必须复用既有治理能力，并要求治理发起或治理审批权限。
  - [x] 为 MVP 显式锁定白名单边界：当前仅允许 subject_type=experiment 的共享归因请求，且仅 execution、operating、risk 三类 ledger_type 可以进入共享归因；market ledger 在后续 story 明确语义前不得加入共享模式。
  - [x] 共享归因白名单必须是稳定、可测试、可查询的规则源，至少覆盖对象类型 × ledger_type 的允许矩阵；不得把白名单散落为多个 if 常量。
  - [x] 如共享归因需要审批或受保护动作审计，必须复用现有 ApprovalService / ProtectedActionService 语义，不在 Experiment 模块内部再发明一套审批状态机。
  - [x] 明确区分“有权限提出共享归因请求”和“有权限批准共享归因方案”的角色语义：提出动作至少需要 governance_initiate，最终批准至少需要 governance_approve；若进入受保护动作审计路径，不得由同一语义步骤把提出与批准折叠成一次无痕放行。

- [x] 实现 Experiment 结果关联持久化与查询（AC: 1, 2, 3, 4, 6）
  - [x] 在 ExperimentRepository 或等价持久化层新增 Experiment-Ledger 关联表、共享归因分摊表，以及必要的白名单/规则持久化或稳定配置装配点。
  - [x] 关联写入与共享归因分摊写入必须保持事务一致性，避免出现 link 已保存但 allocation 未保存，或摘要已可见但规则未完成的半状态。
  - [x] 对默认非共享路径，必须通过唯一约束或等价规则确保单条 LedgerEntry 不能被多个 Experiment 静默重复关联。
  - [x] 明细查询必须保持只读，能够返回 Experiment 当前结果关联、共享归因细节和结果摘要，但不得在读取时补写聚合状态或修复历史数据。

- [x] 补充测试与回放验证（AC: 1, 2, 3, 4, 5, 6）
  - [x] 编写关联关系集成测试，验证 Running 中的 Experiment 可显式关联执行、经营与风险类账本记录，并保留 manual / adapter 来源语义。
  - [x] 编写重复归因阻断测试，验证未开启共享归因时同一 LedgerEntry 不能关联到第二个 Experiment。
  - [x] 编写共享归因分摊规则测试，验证分摊总和必须等于 100%，且未定义分摊口径时不得进入正式汇总。
  - [x] 编写共享归因权限与白名单测试，验证仅 governance_initiate / governance_approve 允许的角色可提出或批准共享模式，且 experiment 之外的 subject_type 或 market ledger_type 必须被白名单阻断。
  - [x] 编写不同来源路径回放测试，验证结果摘要与等价回放输出会透传 manual / adapter / auto 语义以及共享归因标记。
  - [x] 编写结果完成方式映射测试，验证“手工”只对应全 manual 关联，“半自动”对应存在 adapter 且无 auto 的关联集合，“自动”值在 4.2 中仅作为保留语义，不得被无证据地产生。
  - [x] 编写只读查询测试，验证读取 Experiment 结果摘要不会隐式创建关联、补齐分摊或改变 include_in_formal_aggregation 状态。

### Review Findings

- [x] [Review][Patch] 空结果摘要会被默认标记为 manual，导致未关联任何 LedgerEntry 的 Experiment 也看起来像“已手工完成” [src/domain/experiment/service.py](src/domain/experiment/service.py#L771)
- [x] [Review][Patch] 4.2 把 auto 明确限定为保留语义，但 result linking API 仍允许调用方直接写入 AUTO 来源并产出 automatic summary，提前污染后续事实层口径 [src/domain/experiment/service.py](src/domain/experiment/service.py#L267)

## Dev Notes

- Epic 4 的目标不是简单“把账本挂到 Experiment 上”，而是形成一条可追溯、可解释、可汇总且不会重复归因的结果闭环。因此 4.2 的首要任务是把结果关联和共享归因做成诚实系统，而不是追求自动化。
- Story 原文已经明确 4.2 只做 MVP 路径：手工或半自动关联即可，自动关联只是结果来源枚举中需要预留的兼容值，不应在本 story 提前实现规则引擎或推荐逻辑。
- 4.1 已经为 Experiment 主记录稳定下 execution_result、critic_conclusion、data_insufficient 等字段，也落地了 queryable transition history。4.2 应围绕“结果关联”扩展，而不是回头改写 4.1 的状态机主契约。
- 架构已经声明 Experiment 1 --- n LedgerEntry，因此本 story 不是临时拼接字段，而是要把关联模型作为独立、可持续扩展的领域关系建起来。
- Adversarial review 对 4.2 的核心提醒有两点：一是共享归因权限边界不能空着，二是共享归因若没有分摊与可见性规则，系统会在汇总和回放时变得不诚实。这两点都必须在 story 级别被写成开发护栏。
- 当前仓库已有统一的 Approval / ProtectedAction 治理边界；如果共享归因需要更高控制，必须复用这些边界，不允许在 Experiment 模块里发明一套旁路审批开关。
- 4.2 是 4.3 State Snapshot、4.4 Critic 评分和 4.6 Replay Center 的前置事实层，所以结果摘要输出结构必须稳定、可读、可回放，而不能只提供一个“关联成功”的布尔结果。
- 结果关联默认应以 LedgerEntry 为事实源。任何外部输入都应先是合法账本记录，再被 Experiment 引用；不要反过来让 Experiment 模块直接生成账本事实。

### Technical Requirements

- 必须显式建模 Experiment 与 LedgerEntry 的关联关系，并把关联来源限制在 manual、adapter、auto 的稳定语义集合中；4.2 至少实现 manual 与 adapter，auto 作为前向兼容保留值。
- 必须实现默认单归因阻断：同一 LedgerEntry 在非共享模式下只能归属于一个 Experiment，且阻断结果需为结构化原因而不是自由文本异常。
- 共享归因模式必须显式建模 shared 标记、参与对象、分摊规则、是否允许正式汇总等关键语义，不能只靠 metadata 拼接。
- 分摊比例校验必须集中实现并可测试；总和不等于 100% 的方案不得保存，也不得被结果摘要纳入正式汇总。
- 共享归因白名单必须明确对象类型与 ledger_type 的允许矩阵，并作为稳定规则源存在；不得依赖散落的硬编码判断。
- MVP 白名单必须先锁定为：subject_type=experiment，ledger_type ∈ {execution, operating, risk}；market ledger 不得在 4.2 被纳入共享归因，以避免把观察事实和执行结果混入同一归因口径。
- 若共享归因需要治理保护，权限判断必须至少对齐 governance_initiate 与 governance_approve 能力，并在必要时复用既有 ApprovalService / ProtectedActionService 审计语义。
- 结果摘要查询必须输出：关联账本记录、来源标记、共享归因标记、分摊规则、参与对象、正式汇总资格，以及当前整体关联完成方式（手工/半自动/自动）。
- 结果摘要中的“手工/半自动/自动”必须有稳定映射：全 manual 关联为手工；存在 adapter 且无 auto 关联为半自动；auto 为保留兼容值，只有未来真实自动关联链路落地后才允许输出。
- 读接口必须保持只读；查询结果摘要时不得顺手修复共享配置、自动补齐分摊比例或悄悄更改汇总资格。
- 需要为后续 4.3 / 4.4 / 4.6 保留稳定输入语义：同一关联记录应能被状态快照、critic 评分和回放中心复用，而不是为每个下游重新拼装字段。

### Architecture Compliance

- 对齐 Epic 4 目标：Experiment 结果归档不是附属功能，而是试验闭环的事实层，必须支撑后续快照、评分与回放。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L596]
- 对齐 Story 4.2 AC：必须同时实现显式关联、重复归因阻断、共享归因展示、分摊校验、治理权限与结果摘要六类能力。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L646]
- 对齐架构关系模型：Experiment 1 --- n LedgerEntry，说明关联应作为稳定关系建模，而不是只在 Experiment 表上塞一个聚合字段。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L293]
- 对齐 Ledger 架构：任何导入路径都必须先落账本校验，再进入领域服务，因此 Experiment 只能引用既有 LedgerEntry，不能旁路账本直接写结果事实。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L307]
- 对齐 Experiment 数据流：Experiment 在执行中会持续产生 Execution / Operating / Risk Ledger 事实，4.2 的职责是把这些事实与 Experiment 稳定链接起来。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L419]
- 对齐 Experiment 数据流边界：架构只明确了 Execution / Operating / Risk Ledger 进入 Experiment 结果流，因此 4.2 的 MVP 白名单应先围绕这三类事实层锁定，避免 market 观察记录被提前混入结果归因。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L419]
- 对齐 PRD 数据契约：Experiment 本身已包含 execution_result 与 critic_conclusion，因此 4.2 的结果摘要应补齐“这些结论基于哪些事实”的可追溯链路。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L219]
- 对齐 adversarial review：共享归因如果没有权限边界、分摊规则与展示语义，会导致重复计算和解释冲突；这些护栏必须在 4.2 内收口。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-2.md#L20]
- 对齐 adversarial review：开启共享归因模式的权限语义不能含糊，至少要锁定治理发起/治理审批能力与对象类型 × ledger_type 白名单。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md#L20]

### Library / Framework Requirements

- 继续沿用当前仓库既有的 Python 标准库、dataclass、sqlite3、unittest 与 SQL migration 机制，不引入 ORM、消息总线或 Web 框架。
- 领域逻辑优先放在 src/domain/experiment/，并遵循现有 Strategy / Control / Experiment 的 service + models + repository 分层模式。
- Ledger 读取能力继续复用现有 src/domain/ledger/ 与 src/infrastructure/persistence/ledger/，不要在 Experiment 模块内复制 LedgerEntry 模型。
- 治理相关能力继续复用现有 ApprovalService、ProtectedActionService 与 ProtectedActionRule 语义；若需要新的 action_type，应通过既有 control 模块扩展。
- 时间字段继续使用 datetime 与 UTC，JSON 载荷与配置延续仓库当前 sqlite + json.dumps 的持久化风格。

### File Structure Requirements

- 优先扩展 src/domain/experiment/models.py 与 src/domain/experiment/service.py，保持 4.1 已建立的 Experiment 模块边界稳定。
- 优先扩展 src/infrastructure/persistence/experiment/repository.py，并新增对应 migration，为 Experiment-Ledger 关联与共享归因分摊提供独立表结构。
- 如需要对白名单或共享归因动作施加治理保护，优先扩展 src/domain/control/ 与 src/infrastructure/persistence/control/ 的既有规则体系，而不是在 Experiment 层新开一套治理配置。
- 单元测试优先放在 tests/unit/experiment/；集成测试优先放在 tests/integration/experiment/，并在需要时联合 ledger / control / approval 模块。
- 若新增测试子目录或文件分组，继续确保 unittest discover 可见性；保留 __init__.py 习惯，避免被测试发现机制跳过。

### Testing Requirements

- 必须验证 Running Experiment 可关联 LedgerEntry，且 manual / adapter 来源会被稳定保存并在摘要中可读。
- 必须验证同一 LedgerEntry 在默认模式下不能归因到第二个 Experiment。
- 必须验证显式共享归因模式下，参与对象、共享标记和分摊规则会在结果摘要或等价回放输出中被透传。
- 必须验证所有分摊比例总和严格等于 100%，且不满足时既不能保存也不能参与正式汇总。
- 必须验证对象类型 × ledger_type 不在白名单时，共享归因请求被阻断并保留可审计原因。
- 必须验证只有具备治理发起或治理审批能力的角色可以提出或批准共享归因模式。
- 必须验证结果摘要查询保持只读，不会隐式改变关联状态、分摊状态或聚合资格。
- 必须验证不同来源路径的回放输出能区分 manual / adapter / auto 以及共享归因语义。

### Previous Story Intelligence

- Story 4.1 已经建立 Experiment 主记录、状态机服务、SQLite 仓储与 queryable history，说明 4.2 不应重新发明 Experiment 主实体，而应在既有模块上扩展结果关联能力。
- Story 4.1 最后两轮 CR 强化了一个重要经验：无论允许还是阻断路径，关键审计语义都不能丢，尤其是 approval_ref、blocked history 这类事实。4.2 的重复归因阻断与共享归因阻断也应沿用同样标准。
- Story 4.1 已把 execution_result、critic_conclusion、data_insufficient 稳定为 Experiment 主记录字段，因此 4.2 的结果摘要更适合作为事实依据层，而不是替代这些字段本身。
- Story 3.5 与 4.1 共同收口了统一治理边界的设计方向：需要高控制的动作应走 ProtectedActionService / ApprovalService，而不是由领域模块自己偷偷放行。
- 当前全量回归基线是 2026-04-17 的 134 项 unittest 通过，4.2 开发阶段应继续以此作为最低回归门槛。

### Project Structure Notes

- 当前仓库已经有 src/domain/experiment/、src/infrastructure/persistence/experiment/ 与对应 tests 目录，因此 4.2 应在现有骨架上增量扩展，而不是重建新的模块入口。
- LedgerEntry 已经稳定提供 entry_no、ledger_type、source_type、source_id、payload、source_metadata 等字段，这些字段足以支撑 4.2 的关联来源、对象展示和适配器追溯需求。
- 当前仓库的持久化模式偏向“主表 + 历史表 + 事务内更新”，4.2 的关联与共享归因也应遵循这一风格，避免只有当前汇总结果没有明细关系。
- 最近 git 提交仍集中在 Epic 1-3 workflow artifact 汇总，说明 4.2 的 story 文档需要把文件落点、范围边界和治理约束写得更具体，降低 dev 阶段自行脑补的空间。

### References

- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L596)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L646)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L293)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L307)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L419)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L219)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L374)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-2.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-2.md#L20)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md#L20)
- [/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-1-experiment-state-machine.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-1-experiment-state-machine.md)
- [/workspace/Glimpse-2.0/src/domain/experiment/models.py](/workspace/Glimpse-2.0/src/domain/experiment/models.py)
- [/workspace/Glimpse-2.0/src/infrastructure/persistence/experiment/repository.py](/workspace/Glimpse-2.0/src/infrastructure/persistence/experiment/repository.py)
- [/workspace/Glimpse-2.0/src/domain/ledger/models.py](/workspace/Glimpse-2.0/src/domain/ledger/models.py)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Completion Notes List

- 已根据 sprint-status 自动定位下一条 backlog story 为 4-2-experiment-result-linking-mvp。
- 已整合 Epic 4.2 原始 AC、架构关系模型、PRD 数据契约、4.1 已落地实现、4.2 相关 adversarial review 与 repo memory 研究结论，生成可直接进入 DS 的 story artifact。
- 已把共享归因的三类高风险遗漏前置写入护栏：权限边界、对象类型 × ledger_type 白名单、分摊与可见性规则。
- VS remediation: 已将共享归因 MVP 白名单进一步锁定为 experiment × {execution, operating, risk}，并明确 market ledger 暂不进入共享模式。
- VS remediation: 已把结果摘要中的“手工 / 半自动 / 自动”与 manual / adapter / auto 的稳定映射写成显式规则，避免后续 DS 阶段自行发明解释口径。
- 已明确 4.2 的边界是“手工/半自动结果关联 MVP”，不提前实现自动关联、独立审批状态机或 UI 扩张。
- 已将 4.2 与后续 4.3 / 4.4 / 4.6 的依赖关系写入 story，保证结果摘要输出可作为后续事实层复用。
- 已将 4.2 在 sprint-status 中推进为 ready-for-dev。
- 已完成 Story 4.2 DS：在 Experiment 模块内新增结果关联模型、共享归因分摊模型与结果摘要结构，并保持 4.1 主记录契约不变。
- 已在 ExperimentService 中落地显式 result linking、默认重复归因阻断、共享归因治理能力校验、100% 分摊校验以及 manual/adapter/auto 到 summary completion mode 的稳定映射。
- 已在 SQLite 持久化层新增 experiment_result_links 与 shared_attribution_allocations 表，并保持共享归因配置与分摊写入的事务一致性。
- 已补充 4.2 的 experiment 单元/集成测试，并通过定向 experiment 回归 23 项与全量 unittest 134 项验证。
- 已完成 4.2 CR fix：空结果摘要不再冒充 manual；Story 4.2 明确保留的 auto 语义现已在 linking API 上被阻断，并补充单元/集成回归锁定这两条口径。
- 已完成 4.2 复审闭环：CR findings 已修复，定向 experiment 回归提升到 26 项且全量 unittest 134 项继续通过，当前 story 达到 clean review 并可推进 done。

### Debug Log References

- create-story: /workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/sprint-status.yaml
- create-story: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md
- create-story: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md
- create-story: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md
- create-story: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-2.md
- create-story: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md
- create-story: /workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-1-experiment-state-machine.md
- create-story: git --no-pager log --oneline -5
- dev-story: python -m unittest tests.unit.experiment.test_service tests.integration.experiment.test_repository_and_service
- dev-story: python -m unittest discover -s tests -t . -p 'test_*.py'
- cr-fix: python -m unittest tests.unit.experiment.test_service tests.integration.experiment.test_repository_and_service
- cr-fix: python -m unittest discover -s tests -t . -p 'test_*.py'

### File List

- _bmad-output/implementation-artifacts/4-2-experiment-result-linking-mvp.md
- _bmad-output/implementation-artifacts/sprint-status.yaml
- src/domain/experiment/__init__.py
- src/domain/experiment/models.py
- src/domain/experiment/service.py
- src/infrastructure/persistence/experiment/repository.py
- src/infrastructure/persistence/migrations/0011_create_experiment_result_links.sql
- tests/integration/experiment/test_repository_and_service.py
- tests/unit/experiment/test_service.py

## Change Log

- 2026-04-17: 创建 Story 4.2 implementation artifact，整合 Epic 4.2、架构、PRD、4.1 已落地 Experiment 骨架、adversarial review 和 repo memory 研究结论，并将 sprint-status 中 4-2 更新为 ready-for-dev。
- 2026-04-17: 完成 Story 4.2 VS remediation，补齐共享归因的 MVP 白名单边界、提出/批准权限语义，以及结果摘要“手工 / 半自动 / 自动”与 manual / adapter / auto 的稳定映射。
- 2026-04-17: 完成 Story 4.2 DS，新增 Experiment 结果关联模型、共享归因分摊、SQLite 结果关联表与摘要查询；实现默认重复归因阻断、显式共享归因治理校验与 completion mode 映射，并通过 experiment 定向 23 项与全量 unittest 134 项回归。
- 2026-04-17: 完成 4.2 CR fix，阻断 Story 4.2 中的 AUTO 来源写入，避免在未实现自动关联链路前生成 automatic summary；同时将空结果摘要的 completion_mode 从误导性的 manual 改为 none，并通过 experiment 定向与全量回归复测。
- 2026-04-17: 完成 4.2 clean review 收尾；CR findings 全部关闭，定向 experiment 回归为 26 项通过，全量 unittest 134 项继续通过，story 状态推进为 done。