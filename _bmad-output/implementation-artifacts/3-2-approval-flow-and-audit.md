# Story 3.2: 实现审批流与审批审计

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a 运营者,
I want 审批通过、驳回、补充说明与失效判定都被完整记录,
so that 后续回放、责任边界与重新审批决策都有可追溯依据。

## Acceptance Criteria

1. 某条 ApprovalRequest 已创建时，系统必须支持 approve、reject 与 resubmit 三类审批流动作，并记录审批人、时间、结果、说明与关联请求；审批历史必须可再次查询，而不是只保留当前状态。
2. 某条 ApprovalRequest 被驳回后，业务方重新提交时，系统必须保留旧请求与旧说明，并通过新请求或新轮次进入后续审批；不得覆盖历史审批记录。
3. 某条 ApprovalRequest 已进入 approved、rejected 或 cancelled 终态后，系统必须拒绝直接改写其终态结果；后续变更只能通过重提或新建请求完成。
4. 某个中高风险动作已经获得审批但尚未完全执行时，如果审批超过预定义有效期，或平台规则、风险等级、预算窗口、账户状态、资源版本或执行对象范围发生显著变化，系统必须将原审批标记为 expired 或 context-invalidated，并要求重新审批后才能继续执行。
5. 显著变化的失效判定必须基于明确事件源，包括 risk event、platform rule event、budget change event 与 resource version change event；若多个事件源给出冲突结论，系统必须记录冲突并要求 governance approver 裁定，且裁定说明可审计。
6. 某个高风险动作已经部分执行后，如果原审批在剩余范围执行前过期或上下文失效，系统只能保留已执行部分的审计记录，剩余范围必须重新审批，不得沿用旧批准继续执行。
7. 审批详情查询能力必须能返回请求主状态、审批历史、失效/过期原因与关联说明，供后续 Story 5.1 工作台或后台视图直接复用。

## Tasks / Subtasks

- [x] 扩展 Approval 领域模型与状态流转（AC: 1, 2, 3）
  - [x] 在现有 ApprovalRequest 基础上明确 approve、reject、cancel、resubmit、expire、context-invalidate 的领域流转语义，保持终态不可直接改写。
  - [x] 为审批动作补充最小审计载荷，至少覆盖 actor、decision、comment、occurred_at、reason_code、source_request_no。
  - [x] 明确 resubmit 不覆盖旧请求，而是引用前序请求生成新审批请求或新轮次记录。
- [x] 新增审批审计持久化结构与查询能力（AC: 1, 2, 7）
  - [x] 在现有 SQLite migration 链路下新增 approval_decisions 或等价事件表，用于保存审批动作历史、失效判定历史和治理裁定说明。
  - [x] 提供按 approval_no 查询审批明细、审批历史、最新有效状态与关联前序请求的仓储能力。
  - [x] 保证审批审计为追加式记录，不通过覆盖 approval_requests 主表来伪造历史。
- [x] 实现审批决策服务与终态保护（AC: 1, 2, 3）
  - [x] 提供统一审批服务入口，支持 approve、reject、cancel 与 resubmit，并在服务层阻止终态请求被重复提交新结果。
  - [x] 对重复 approve/reject 已终态请求返回结构化拒绝结果，而不是隐式覆盖或静默成功。
  - [x] 对驳回后重提建立新请求与历史链路，确保 Story 3.1 的 request 编号稳定规则继续成立。
- [x] 实现审批过期与上下文失效判定（AC: 4, 5, 6）
  - [x] 建立显著变化判定服务，至少覆盖风险等级升级、预算窗口突破、平台规则或账户状态变化、资源版本替换、执行对象集合实质变化。
  - [x] 建立时间型有效期规则，至少区分 medium 与 high 风险审批窗口，并提供确定性失效判定结果。
  - [x] 对事件源冲突场景输出需要 governance approver 裁定的结果，并记录裁定说明与最终判定来源。
  - [x] 对部分执行后的剩余范围继续执行做专门保护，要求旧审批只能覆盖已执行范围，剩余范围必须重审。
- [x] 提供审批详情读取面向后续工作台复用的查询面（AC: 7）
  - [x] 输出可被后台视图直接消费的详情结构，至少包含当前状态、历史决策列表、过期/失效原因、前序请求引用与剩余范围状态。
  - [x] 保持读取路径只读，不在查询时隐式修复或改写审批状态。
- [x] 补充测试（AC: 1, 2, 3, 4, 5, 6, 7）
  - [x] 编写审批流集成测试，覆盖 approve、reject、resubmit 与审批历史查询。
  - [x] 编写驳回后重提历史保留测试，验证旧审批记录和说明不被覆盖。
  - [x] 编写终态审批防重复提交测试，验证 approved/rejected/cancelled 请求不能被直接改写。
  - [x] 编写审批过期重审测试，验证时间型规则会阻断旧批准继续执行。
  - [x] 编写显著变化触发重审测试，验证风险/预算/平台/资源变化会使原审批失效。
  - [x] 编写事件源冲突裁定测试，验证治理审批者裁定会被记录且可查询。
  - [x] 编写部分执行后过期重审测试，验证仅已执行范围被保留，剩余范围必须新审批。

## Dev Notes

- 本 Story 是 Story 3.1 的直接续篇，目标不是重新设计风险门禁，而是在既有 ApprovalRequest 与 gate 能力之上补全“审批动作历史 + 终态保护 + 失效重审”这条治理闭环。
- 3.1 已经建立独立 Approval 模块、APR-* 稳定编号、低风险自动审计、高中风险门禁阻断以及同一 subject+action+payload 单活动请求约束；3.2 必须直接复用这些约束，不能重写 request 创建语义。
- 架构已明确 ApprovalRequest 应保持独立实体，以支持多轮审批历史、驳回重提、补充说明与完整审计；因此 3.2 的历史记录必须采用追加式模型，而不是覆盖主表字段模拟历史。
- adversarial review 已指出 3.2 如果只写“显著变化”示例会留下两类空洞：时间型审批过期规则缺失，以及失效裁定责任不清。此 Story 必须显式写入这两类规则，避免实现口径分裂。
- Experiment 模块尚未落地，因此审批失效与部分执行判定仍应基于通用 subject_type / subject_id 与动作范围抽象，不要为了等待 Experiment 实体而阻塞审批审计主线。

### Technical Requirements

- 必须在 Approval 模块内落地审批状态流转与审批审计，不要把审批历史塞回 Ledger、CEU、Strategy 或未来 Experiment 主表。
- 审批历史必须是追加式真相源；approval_requests 主表可以保留最新状态，但不能成为唯一历史来源。
- 终态保护必须在统一审批服务边界执行，禁止调用方直接 update_status 绕过不可改写约束。
- resubmit 必须保留旧请求、旧说明和前序链路；不得通过“把 rejected 改回 pending”伪造重提。
- 时间型审批有效期必须确定性、可测试，且 medium 与 high 风险至少允许配置不同窗口；不能依赖人工记忆或注释约定。
- 显著变化判定至少覆盖风险等级升级、预算越窗、平台/账户规则变化、资源版本替换和执行对象集合变化。
- 失效裁定冲突必须结构化输出，至少包含 conflict_sources、resolution_required 与 resolution_comment 或等价字段。
- 部分执行场景必须区分已执行范围与剩余范围，不能用单一布尔 approved 掩盖范围差异。
- 读取审批详情的路径必须保持只读，不得在查询时顺手把过期状态写回数据库；状态变更必须经显式服务调用完成。

### Architecture Compliance

- 对齐架构职责：Approval 模块负责风险分级、审批单、审批阻断和审批审计，3.2 必须把审计闭环继续留在 Approval 模块内部。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L217]
- 对齐核心数据模型：ApprovalRequest 是第一阶段核心实体之一，并与 Experiment 存在 0..1 对 n 关系，因此多轮审批历史必须围绕 ApprovalRequest 扩展，而不是旁路建模。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L276]
- 对齐统一标识规则：审批请求仍采用 APR-0001 这类稳定编号，状态流转、驳回重提与过期失效都不得重写既有编号含义。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L294]
- 对齐审批架构：审批应采用独立 ApprovalRequest 实体以保留多轮审批历史、支持驳回、重提、补充说明与完整审计；3.2 的设计不得回退为主表覆盖式实现。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L486]
- 对齐产品约束：低风险动作可自动执行但必须记录；中风险需人工确认；高风险必须显式审批，因此过期或上下文失效后的剩余执行不得沿用旧批准继续自动放行。[Source: _bmad-output/planning-artifacts/glimpse-8.1-prd.md#L523]

### Library / Framework Requirements

- 继续沿用当前仓库既有的 Python 标准库、dataclass、sqlite3、unittest 与 migration 机制，不引入 ORM、异步队列或 Web 框架。
- 审批状态流转、过期判定和冲突裁定优先落在 src/domain/approval/；SQLite 仓储继续放在 src/infrastructure/persistence/approval/。
- 时间字段继续使用 datetime 与 UTC；如需有效期常量或窗口配置，优先使用 approval 模块内确定性常量或轻量配置对象，不引入外部配置系统。

### File Structure Requirements

- 优先在 src/domain/approval/ 下扩展 models.py、service.py，并按需要新增 audit.py、expiry.py、policy.py 或等价模块，但保持 Approval 模块边界清晰。
- 审批审计持久化与查询实现应放在 src/infrastructure/persistence/approval/，迁移继续放在 src/infrastructure/persistence/migrations/。
- 单元测试放在 tests/unit/approval/；集成测试放在 tests/integration/approval/。不要把审批审计测试分散到 ledger、ceu、strategy 目录。
- 如果需要详情读取 DTO 或冲突裁定结果对象，也应优先定义在 approval 模块中，避免污染其他领域对象。

### Testing Requirements

- 必须验证 approve、reject、resubmit 会留下完整审批历史并可再次查询。
- 必须验证 rejected 后重提不会覆盖旧记录，且新请求与旧请求存在明确链路。
- 必须验证 approved、rejected、cancelled 终态不可被直接改写。
- 必须验证高风险和中风险审批存在时间型有效期，并在过期后要求重新审批。
- 必须验证显著变化会使原审批 context-invalidated，并输出明确原因。
- 必须验证事件源冲突时不会静默选边，而是要求 governance approver 裁定并保留说明。
- 必须验证部分执行后的剩余范围需要新审批，而已执行范围审计记录仍可保留。
- 必须验证读取详情为只读路径，不产生隐式写副作用。

### Previous Story Intelligence

- Story 3.1 已经建立 ApprovalRequest、ApprovalAction、ApprovalGateResult 与统一 ApprovalService；3.2 应在该边界内扩展审批决策与审计，不要额外创建平行审批入口。
- Story 3.1 code review 已确认：审批复用必须包含 action_payload 等价、低风险决策必须落可审计记录、仓储 no-op 更新不能返回伪更新时间、同一 gate 动作只允许一个活动请求。这些约束在 3.2 中都不能被破坏。
- 当前仓库在 CEU 与 Strategy 模块上已经证明：派生摘要不能充当真相源，读路径不能带隐式写副作用；3.2 的审批历史与详情查询必须延续这一约束。
- 现有 Approval 定向测试和全量回归均已稳定通过，因此 3.2 需要在保持现有 57 项回归绿灯的前提下增量扩展，而不是重构 3.1 已验证行为。

### Project Structure Notes

- 当前仓库已经存在 approval 领域模型、门禁服务、SQLite 仓储与 0006 approval_requests migration；3.2 预期是在现有实现之上增量扩展审批决策和审计能力。
- Experiment 模块尚未落地，因此审批过期、部分执行和上下文失效的“范围”需要先以通用动作范围或等价抽象表达，后续再由 Experiment 实体接入。
- implementation_artifacts 仅用于 BMAD 跟踪；真实实现仍应落在 src/ 与 tests/。

### References

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L401)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L217)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L276)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L486)
- [_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L523)
- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md#L13)
- [_bmad-output/implementation-artifacts/3-1-risk-classification-and-approval-request.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/3-1-risk-classification-and-approval-request.md)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Debug Log References

- create-story: Story 3.2 context generated from sprint-status, epics, architecture, PRD, adversarial review and Story 3.1 implementation artifact.
- python -m unittest tests.unit.approval.test_service tests.integration.approval.test_repository_and_service
- python -m unittest discover -s tests -t . -p 'test_*.py'

### Completion Notes List

- 已基于 sprint-status 自动选择 Epic 3 的下一个 backlog 故事 3.2，并将其推进为 ready-for-dev。
- 已把 Story 3.1 的实现现实纳入 3.2 上下文，包括独立 Approval 模块、APR-* 稳定编号、统一门禁、payload 级请求复用与活动请求唯一约束。
- 已把架构中“ApprovalRequest 独立实体 + 多轮历史 + 完整审计”的约束明确写入开发守则，避免用主表覆盖模拟审批历史。
- 已根据 adversarial review 补足时间型审批过期规则与失效裁定责任归属，降低实现阶段对“显著变化”各写各的风险。
- 已把部分执行后审批失效、事件源冲突裁定、只读详情查询等容易漏掉的边界条件写入任务和测试要求，供后续 dev-story 直接实现。
- 已扩展 Approval 领域模型，引入追加式 ApprovalDecision 审计记录、源请求链路、上下文事件与详情聚合结构，补齐审批流和审批审计基础数据面。
- 已新增 0007 approval migration，并在仓储层实现决策追加、审批详情查询、前序请求追踪与失效原因提取，保持历史记录为真相源。
- 已为 ApprovalService 增加 approve、reject、cancel、resubmit、失效裁定、治理 adjudication 与详情读取能力，并落地 medium/high 时间窗口、显著变化失效与部分执行剩余范围重审逻辑。
- 已补充 Approval 单元与集成测试，覆盖审批历史保留、终态保护、时间过期、上下文冲突裁定与部分执行重审；Approval 定向测试 26 项通过，完整回归 67 项通过，当前 Story 3.2 可推进到 done。
- 已完成 Story 3.2 code review follow-up：修复部分执行后剩余范围重审请求无法稳定复用的问题，将终态状态更新与审批审计写入收敛为同一事务，并让 governance adjudication 后的详情查询不再继续报告 resolution_required；Approval 定向测试更新为 29 项通过，完整回归更新为 70 项通过。

### File List

- _bmad-output/implementation-artifacts/3-2-approval-flow-and-audit.md
- _bmad-output/implementation-artifacts/sprint-status.yaml
- src/domain/approval/__init__.py
- src/domain/approval/models.py
- src/domain/approval/service.py
- src/infrastructure/persistence/approval/repository.py
- src/infrastructure/persistence/migrations/0007_add_approval_decisions.sql
- tests/unit/approval/test_service.py
- tests/integration/approval/test_repository_and_service.py

## Change Log

- 2026-04-16: 创建 Story 3.2 implementation artifact，整合 Epic、Architecture、PRD、adversarial review 与 Story 3.1 实现经验，并将 sprint-status 中 3-2 更新为 ready-for-dev。
- 2026-04-16: 完成 Story 3.2 开发实现与回归验证，新增 ApprovalDecision 审计模型与 0007 migration，补齐审批决策服务、终态保护、时间过期、上下文失效、治理裁定与审批详情查询；Approval 定向测试 26 项通过，完整回归 67 项通过，并将故事状态推进到 done。
- 2026-04-16: 完成 Story 3.2 CR follow-up 修复，补齐 remaining_scope 重审请求复用、状态与审计原子提交，以及 governance adjudication 后详情一致性；Approval 定向测试 29 项通过，完整回归 70 项通过。