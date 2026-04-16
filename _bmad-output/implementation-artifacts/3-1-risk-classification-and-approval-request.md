# Story 3.1: 实现风险分级与审批请求模型

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a 系统实现者,
I want 建立低中高风险动作的审批请求模型,
so that 系统可以在执行前阻断不合规动作。

## Acceptance Criteria

1. 某个动作被创建时，系统必须根据动作类型识别其风险级别，并自动生成对应审批要求；中高风险动作必须创建 ApprovalRequest，而不是仅返回一个临时判断结果。
2. 某个动作类型未命中任何风险分级规则时，系统必须默认按高风险处理，并强制进入人工审批路径，而不是直接放行。
3. 某个高风险动作未获批准时，系统尝试进入执行必须被阻断，并记录明确的阻断原因与关联审批信息。
4. 审批阻断能力必须下沉到领域拦截器、中间层或等价执行门禁，而不是依赖调用方记住先查风险再执行。
5. ApprovalRequest 必须具备稳定可读编号、风险等级、关联动作信息、审批要求、状态与审计时间字段，且后续 Story 3.2 能直接在该模型上扩展审批流与审批审计。

## Tasks / Subtasks

- [x] 定义 ApprovalRequest 领域模型与最小状态结构（AC: 1, 3, 5）
  - [x] 新增 ApprovalRequest 核心实体，至少覆盖 approval_no、request_type、risk_level、subject_type、subject_id、status、required_approvals、created_at。
  - [x] 为动作描述设计可序列化最小结构，至少能表达 action_type、action_payload、requested_by、requested_at。
  - [x] 明确第一阶段最小状态集合，至少覆盖 pending、approved、rejected、cancelled 中的待扩展子集，确保 Story 3.2 可无缝接入。
  - [x] 按架构统一编号规则为审批请求生成 APR-0001 这类稳定编号。
- [x] 实现风险分级规则服务与未知动作兜底（AC: 1, 2）
  - [x] 新增风险分级服务，根据动作类型输出 low、medium、high 三档风险等级。
  - [x] 将 PRD 中已明确的低、中、高风险动作类别转译为可测试规则，而不是散落在调用方 if 判断中。
  - [x] 对未命中规则的动作统一按 high 返回，并附带 fallback 原因，便于审批阻断层记录。
  - [x] 保持规则服务纯函数或等价确定性输入输出，避免把审批创建副作用混入分类逻辑。
- [x] 实现 ApprovalRequest 持久化与增量迁移（AC: 1, 3, 5）
  - [x] 在现有 SQLite schema_migrations 链路下新增 approval_requests 表及必要索引，不破坏现有 ledger、CEU、Strategy 迁移顺序。
  - [x] 提供创建审批请求、按 subject 查询审批请求、按状态查询待审批请求的仓储能力。
  - [x] 确保审批请求可以记录风险等级、审批要求、阻断原因摘要和最小动作载荷，避免后续 Story 3.2 再做一次数据迁移。
- [x] 实现审批阻断中间层或领域拦截器（AC: 1, 2, 3, 4）
  - [x] 提供执行前门禁入口，接受动作类型与主体信息，统一完成风险识别与审批判断。
  - [x] 对 low 风险动作允许通过，但必须返回已判定风险等级和可审计结果。
  - [x] 对 medium、high 风险动作在未满足审批条件时创建或复用 ApprovalRequest，并返回结构化阻断结果。
  - [x] 对 high 风险且未批准动作必须明确阻断执行，输出 blocking_reason，而不是抛出模糊字符串异常。
  - [x] 对未知动作命中 high 风险兜底时，阻断结果必须能说明是“未知动作默认高风险”导致的审批要求。
- [x] 补充测试（AC: 1, 2, 3, 4, 5）
  - [x] 编写风险分级单元测试，覆盖已知低、中、高风险动作分类。
  - [x] 编写未知动作高风险兜底测试，验证 fallback 到 high 且进入审批路径。
  - [x] 编写未审批阻断集成测试，验证 high 风险动作无法直接执行并会生成 ApprovalRequest。
  - [x] 编写 low 风险直通测试，验证低风险动作无需 ApprovalRequest 也不会被误拦截。
  - [x] 编写审批请求稳定编号与按主体查询测试，验证后续 Story 3.2 可直接复用。

### Review Findings

- [x] [Review][Patch] 并发下相同审批动作可能生成重复 ApprovalRequest，已通过仓储层 gate 唯一索引与重复创建回退修复 [src/infrastructure/persistence/approval/repository.py:24]

## Dev Notes

- 本 Story 是 Epic 3 的起点，目标不是一次做完完整审批流，而是先建立“风险识别 + 审批请求 + 执行阻断”这条最小治理链路，让后续审批审计、保护动作和熔断控制都能挂在统一模型上。
- 当前仓库已具备 Ledger、CEU、Strategy 三个基础领域模块与 SQLite 迁移骨架，但 Approval 模块尚未存在，因此 3.1 应首次建立独立 Approval 模块边界，而不是把审批字段塞回 Experiment、CEU 或 Strategy 表里。
- 3.1 的核心价值是把“执行前先做风险与审批门禁”变成系统能力，而不是调用约定。只做一个 risk_level 判断函数而没有阻断层，会直接偏离本 Story 目标。
- 架构已明确 Approval 模块负责风险分级、审批单、审批阻断和审批审计；3.1 应只落最小数据模型和门禁能力，不提前实现 3.2 的多轮审批历史与终态状态机。
- 由于 Experiment 模块尚未落地，本 Story 的 subject_type / subject_id 应允许先用通用动作主体抽象承载，避免为了等待 Experiment 先实现而阻塞审批模型。

### Technical Requirements

- 必须新增独立 ApprovalRequest 模型，不允许把审批字段直接塞在业务对象主表中；这是后续多轮审批、驳回重提和审批审计的前提。
- 风险分级至少覆盖 low、medium、high 三档，并且对未知动作必须默认 high；不能以“未配置即放行”的方式兜底。
- 审批请求必须使用稳定可读编号，格式采用 APR-0001 这类架构约定编号；状态变化不得重建编号。
- 审批阻断结果必须结构化，至少包含 allowed、risk_level、approval_required、approval_request、blocking_reason 或其等价字段。
- 执行前门禁必须下沉到统一服务或拦截器，不能依赖调用方自己先调 classify 再决定是否执行。
- 第一期先支持最小审批请求状态结构即可，但字段设计必须兼容 Story 3.2 的通过、驳回、补充说明与终态保护要求。
- 不要在 3.1 中提前实现完整审批状态机、审批审计明细表、审批过期规则或显著变化重审；这些属于 Story 3.2。
- 风险分级规则必须可测试且确定性，不应隐藏在日志、配置注释或手工约定中。
- 审批门禁必须能记录“未知动作默认高风险”的兜底语义，避免后续审计时只看到阻断却看不到原因。

### Architecture Compliance

- 对齐架构模块划分：Approval 模块负责风险分级、审批请求、审批阻断和审批审计，不能把这组职责再塞回 CEU、Strategy 或 Ledger 模块。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L217]
- 对齐核心数据模型：ApprovalRequest 已被列为第一阶段必须存在的领域实体之一，且与 Experiment 存在 0..1 对 n 的关系，因此本 Story 应建立稳定主模型与编号规则。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L276]
- 对齐统一标识规则：审批请求采用 APR-0001 这类稳定可读编号，不得因状态变化而重建。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L294]
- 对齐审批架构：审批应采用独立 ApprovalRequest 实体，而不是在业务表中直接塞审批字段，以便保留多轮审批历史并支撑完整审计。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L486]
- 对齐产品约束：低风险动作可自动执行但必须记录；中风险动作需人工确认；高风险动作必须显式审批，不得自动执行。[Source: _bmad-output/planning-artifacts/glimpse-8.1-prd.md#L523]

### Library / Framework Requirements

- 继续沿用当前仓库既有的 Python 标准库、dataclass、sqlite3、unittest 与 migration 机制，不引入 ORM、消息队列或 Web 框架。
- 风险分级与审批门禁优先落在 src/domain/approval/，持久化继续放在 src/infrastructure/persistence/approval/，保持与 CEU/Strategy 模块一致的分层风格。
- 时间字段继续使用 datetime 与 UTC，保持与 Ledger、CEU、Strategy 仓储实现的一致性。

### File Structure Requirements

- 新增审批领域代码优先放在 src/domain/approval/，至少可拆分为 models.py、service.py，以及必要时的 rules.py 或 contracts.py。
- SQLite 仓储实现应放在 src/infrastructure/persistence/approval/，新增迁移继续放在 src/infrastructure/persistence/migrations/。
- 单元测试放在 tests/unit/approval/；集成测试放在 tests/integration/approval/。不要把审批测试塞回 ledger、ceu 或 strategy 目录。
- 如果需要通用动作载荷 DTO，也应留在 approval 模块中，不要污染现有 CEU / Strategy 主模型。

### Testing Requirements

- 必须验证已知动作能被稳定分级为 low、medium、high。
- 必须验证未知动作默认 high，并明确进入人工审批路径。
- 必须验证 high 风险动作在未审批情况下被阻断，且阻断结果包含 ApprovalRequest 与 blocking_reason。
- 必须验证 low 风险动作不会误生成 ApprovalRequest，同时仍有可审计的风险判定结果。
- 必须验证 ApprovalRequest 编号稳定、可读，并且同一主体下可按 subject 查询到请求记录。
- 必须验证审批门禁能力属于统一服务边界，而不是测试里手动串联多个调用才能得到正确行为。

### Previous Story Intelligence

- Epic 2 已经建立了稳定的 Python 标准库 + sqlite3 + unittest + migration 工作流，新故事应继续沿用 src/domain/ 与 src/infrastructure/persistence/ 的分层骨架。
- CEU 与 Strategy 两个模块都已经证明“默认规则必须下沉到领域服务，而不是依赖调用方记忆”的模式有效；3.1 的审批阻断同样应做成默认门禁能力。
- CEU-Strategy 的最近 code review 进一步确认：派生摘要不能当作真相源，读路径不能带隐式写副作用。对应到 3.1，风险分级服务应保持纯判断，而 ApprovalRequest 创建与执行阻断副作用应明确收敛到审批门禁服务。

### Project Structure Notes

- 当前仓库尚无 approval 模块实现，3.1 将是第一次引入治理/审批领域代码。
- Experiment 模块尚未落地，因此审批请求需要先支持通用 subject_type / subject_id 形态，后续由 Story 4.x 或 3.2 再接具体 Experiment 对象。
- implementation_artifacts 仅用于 BMAD 跟踪；真实实现仍应落在 src/ 与 tests/。

### References

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L361)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L217)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L276)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L486)
- [_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L523)
- [_bmad-output/implementation-artifacts/2-1-ceu-lifecycle-management.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/2-1-ceu-lifecycle-management.md)
- [_bmad-output/implementation-artifacts/2-2-strategy-card-state-machine.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/2-2-strategy-card-state-machine.md)
- [_bmad-output/implementation-artifacts/2-3-ceu-strategy-card-relationship-view.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/2-3-ceu-strategy-card-relationship-view.md)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Debug Log References

- python -m unittest tests.unit.approval.test_service tests.integration.approval.test_repository_and_service
- python -m unittest discover -s tests -t . -p 'test_*.py'

### Completion Notes List

- 已根据 Epic 3 的 Story 3.1、Architecture、PRD 与现有 Epic 2 实现模式生成 ready-for-dev 级上下文。
- 已明确 3.1 的边界是“风险识别 + 审批请求 + 执行门禁”，不提前实现 3.2 的审批状态机、审批审计和审批过期规则。
- 已把未知动作默认高风险、独立 ApprovalRequest 实体、统一执行前门禁和结构化阻断结果写入技术约束，降低 DS 阶段只做分类函数而不做门禁收口的风险。
- 已新增 Approval 领域模型，包含 RiskLevel、ApprovalStatus、ApprovalAction、ApprovalRequestDraft、ApprovalRequest 与 ApprovalGateResult，建立后续审批流扩展的最小数据基线。
- 已实现 RiskClassificationService 与 ApprovalService，将低中高风险分类、未知动作默认高风险、审批请求复用和执行前统一门禁收敛到 Approval 模块内部。
- 已新增 SQLite ApprovalRequestRepository 与 0006_create_approval_requests.sql，复用现有 schema_migrations 链路并提供 APR-0001 稳定编号、按主体查询和按状态筛选能力。
- 已补充 Approval 单元与集成测试，覆盖已知风险分类、未知动作兜底、待审批阻断、已批准放行、请求复用以及低风险直通。
- Approval 定向测试 12 项通过，完整回归 53 项通过，当前 Story 可推进到 review。
- 已根据 code review 修复审批复用键过粗问题：相同主体与动作类型但不同 action_payload 的请求不再错误复用旧审批结果。
- 已为 low 风险直通动作补充可审计结果落库，当前通过统一 audit_ref 返回已记录的自动批准决策，同时保持 approval_required=false。
- 已修正 ApprovalRequestRepository.update_status 的 no-op 语义，避免数据库状态与仓储返回对象在 updated_at 上出现不一致。
- 已补充针对 payload 级复用隔离、low 风险审计记录和 no-op 状态更新的回归测试；Approval 定向测试现为 15 项通过，完整回归 56 项通过。
- 已为需要审批的 gate 请求增加活动唯一索引，并在重复创建时回退到既有请求，消除并发下相同审批动作重复生成 ApprovalRequest 的窗口。
- 已补充仓储级重复创建回归测试；Approval 定向测试现为 16 项通过，完整回归 57 项通过，当前 Story 3.1 可推进到 done。

### File List

- _bmad-output/implementation-artifacts/3-1-risk-classification-and-approval-request.md
- _bmad-output/implementation-artifacts/3-1-risk-classification-and-approval-request-validation-report.md
- _bmad-output/implementation-artifacts/sprint-status.yaml
- src/domain/approval/__init__.py
- src/domain/approval/models.py
- src/domain/approval/service.py
- src/infrastructure/persistence/approval/__init__.py
- src/infrastructure/persistence/approval/repository.py
- src/infrastructure/persistence/migrations/0006_create_approval_requests.sql
- tests/unit/approval/__init__.py
- tests/unit/approval/test_service.py
- tests/integration/approval/__init__.py
- tests/integration/approval/test_repository_and_service.py

## Change Log

- 2026-04-16: 创建 Story 3.1 implementation artifact，并准备将 sprint-status 中 epic-3 更新为 in-progress、3-1 更新为 ready-for-dev。
- 2026-04-16: 完成 Story 3.1 开发实现与回归验证，新增 Approval 领域模型、风险分级与统一执行门禁、SQLite 仓储与 0006 迁移，以及对应单元/集成测试，并将故事状态推进到 review。
- 2026-04-16: 完成 Story 3.1 code review 修复，收紧审批复用到 action_payload 级别、补齐 low 风险动作审计落库，并修正 no-op 状态更新返回语义；复测 15 项 Approval 定向测试与 56 项全量回归均通过。
- 2026-04-16: 完成 Story 3.1 最后一个 review patch，给审批 gate 增加活动唯一索引与重复创建回退，修复并发下重复 ApprovalRequest 问题；复测 16 项 Approval 定向测试与 57 项全量回归均通过，并将故事状态推进到 done。