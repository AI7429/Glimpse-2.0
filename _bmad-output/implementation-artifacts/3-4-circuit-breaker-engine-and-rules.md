# Story 3.4: 实现熔断引擎与触发规则

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a 运营者,
I want 在重大风险或持续恶化时触发熔断,
so that 系统能够先保护经营面，再讨论继续执行。

## Acceptance Criteria

1. 某个 CEU、Strategy、Experiment 或系统范围对象出现连续重大风控事件、同类实验连续失败、单位净利润持续恶化或人工耗时超预算时，系统必须命中熔断规则、生成熔断记录，并记录 blocked_scope、severity 与 rollback_level。
2. 某个时间窗口内多个熔断规则同时命中时，系统必须按最高严重级别与预定义优先级生成唯一熔断决策，并保留全部命中规则、最终选定原因和决策依据。
3. 某个对象或范围已经处于熔断状态时，相关高风险动作继续尝试执行必须被统一阻断，并按稳定的范围匹配规则生效；至少需要明确 system 范围熔断会阻断其下游对象动作、对象级熔断不会意外升级阻断无关对象，且返回必须先满足恢复前提的结构化原因，而不是依赖调用方自行判断。
4. 熔断记录必须保存 trigger_source、trigger_reason、severity、blocked_scope、rollback_level、recovery_requirements 与触发时间，且 recovery_requirements 需要是后续 Story 3.5 的回退协调器与 Story 5.1 的审批/熔断中心可直接消费的稳定结构，而不是一次性自由文本。
5. 熔断判定必须对数据缺失或证据不足保持保守：若账本覆盖、风险事件或人工耗时数据不足以支持继续执行判断，系统应允许规则命中“数据可信度不足”类熔断，而不是默默放行。

## Tasks / Subtasks

- [x] 定义 Circuit Breaker 领域模型与统一判定输入（AC: 1, 2, 4, 5）
  - [x] 在 Control 模块内新增 CircuitBreakerRule、CircuitBreakerTrigger、CircuitBreakerRecord 或等价模型，至少覆盖 trigger_source、trigger_reason、severity、blocked_scope、rollback_level、recovery_requirements、triggered_at、resolved_at、resolution_status。
  - [x] 为熔断输入定义最小可测试快照，至少能表达风险事件计数、同类实验失败计数、净利润趋势、人工耗时偏差和数据覆盖状态。
  - [x] 明确 blocked_scope 的最小集合，至少覆盖 skill、strategy、resource、system 或与后续 3.5 回退层级一一对应的稳定值。
  - [x] 将 recovery_requirements 定义为稳定、机器可消费的结构或代码集合，避免 3.5 和 5.1 只能依赖自由文本猜测恢复前提。
- [x] 实现熔断规则服务与优先级决策（AC: 1, 2, 5）
  - [x] 将 PRD 中已明确的熔断触发条件转译为确定性规则，而不是散落在调用方的临时 if 判断中。
  - [x] 为多规则同时命中场景实现统一优先级决策表，至少支持 severity 优先、同级再按预定义规则次序决策。
  - [x] 当多个规则同时命中时，保留全部命中规则与最终选定原因，避免只写最终 severity 丢失上下文。
  - [x] 为“数据可信度不足”建立显式熔断路径，避免账本覆盖缺失时误把未知当安全。
- [x] 实现熔断记录持久化与状态查询（AC: 1, 2, 4）
  - [x] 在现有 schema_migrations 链路下新增熔断记录表与必要索引，不破坏已有 ledger、CEU、Strategy、Approval、Control 迁移顺序。
  - [x] 提供创建熔断记录、按 blocked_scope / subject 查询活动熔断、按状态列出活动熔断和读取最近熔断明细的仓储能力。
  - [x] 确保同一对象在同一时间只存在一个活动熔断决策，避免并发命中时产生多个冲突的 active breaker record。
- [x] 将熔断状态接入统一执行阻断（AC: 3, 4)
  - [x] 在 Control 模块新增 circuit breaker gate 或等价统一入口，先检查是否存在活动熔断，再决定是否阻断动作执行。
  - [x] 明确并实现 blocked_scope 与动作目标之间的匹配语义，至少覆盖 system 范围向下阻断、同对象精确阻断，以及无关对象不被误伤的边界。
  - [x] 对命中活动熔断的高风险动作返回结构化阻断结果，至少包含 blocked_scope、severity、rollback_level、recovery_requirements 和 breaker_ref。
  - [x] 保持执行阻断在统一服务边界完成，不能依赖调用方先查熔断状态再决定是否执行。
- [x] 补充测试（AC: 1, 2, 3, 4, 5）
  - [x] 编写规则命中单元测试，覆盖连续重大风控事件、连续失败、净利润恶化、人工耗时超预算和数据可信度不足五类触发。
  - [x] 编写多规则同时命中决策测试，验证系统只生成单一最终决策但保留全部命中规则与最终选定原因。
  - [x] 编写熔断后执行阻断集成测试，验证活动熔断存在时相关高风险动作无法继续进入执行路径。
  - [x] 编写活动熔断唯一性或并发等价回归测试，验证同一对象不会写出多个冲突 active 熔断记录。

### Review Findings

- [x] [Review][Patch] 熔断门禁未接入现有统一控制边界 [src/domain/control/service.py:40]
- [x] [Review][Patch] 熔断执行判定当前会无差别阻断命中范围内的所有动作，未限制为相关高风险动作 [src/domain/control/circuit_breaker.py:168]
- [x] [Review][Patch] 同对象已有 active 熔断时，后续更高严重级别命中会被静默降级为返回旧记录，无法升级最终决策 [src/infrastructure/persistence/control/repository.py:167]

## Dev Notes

- 本 Story 承接 3.3 的 Control 模块基础能力，目标是把熔断从“口头流程”变成统一控制层能力。实现重点不是 UI，也不是回退执行，而是先把“何时必须停下”做成可持久化、可解释、可阻断的系统规则。
- 3.3 已经把禁止自动化、治理审批和双重确认落在 Control 模块；3.4 应继续沿用同一模块边界，实现活动熔断状态与执行门禁的统一协调，而不是把熔断散落到 Approval、Ledger、CEU 或未来 Experiment 服务内部。
- 3.4 与 3.5 的分界要保持清晰：本 Story 负责触发规则、单一决策、活动状态和执行阻断；真正的四层回退编排、部分失败处理和恢复流程留给 3.5。
- architecture 已明确熔断记录至少应包含 trigger_source、trigger_reason、severity、blocked_scope、rollback_level、recovery_requirements，这些字段本 Story 就要落为稳定模型，否则 3.5 和 5.1 没法复用。
- edge-case review 已明确指出“多条熔断规则同时命中且回退层级冲突”会导致范围和动作不一致，因此决策优先级和唯一 active 记录是本 Story 的关键护栏，而不是可选优化。

### Technical Requirements

- 必须在 Control 模块或等价统一控制层实现熔断规则服务，不允许把熔断触发条件散落在 Approval、CEU、Strategy、Ledger 或未来 Experiment 各自的调用路径中。
- 熔断模型不能退化成单个布尔字段；至少必须显式保存 trigger_source、trigger_reason、severity、blocked_scope、rollback_level、recovery_requirements。
- blocked_scope 与 rollback_level 的取值需要稳定、可测试，并与 3.5 的四层回退语义兼容；不要先写自由文本再指望后续故事解析。
- recovery_requirements 需要是稳定、机器可消费的结构化字段或代码集合，便于 3.5 恢复编排与 5.1 中心查询直接复用；不要只落自由文本说明。
- 多规则同时命中时必须只有一个最终 active 决策，但要保留全部命中规则和最终选定原因；不能只留最终 severity 而丢掉冲突上下文。
- 熔断后的执行阻断必须下沉到统一 gate/service 边界，不能依赖调用方自行记住“先查 breaker 状态”。
- blocked_scope 必须定义清晰的匹配/传播语义，避免 system 级熔断无法阻断下游动作，或对象级熔断误伤无关对象。
- 数据不足必须支持保守熔断或至少输出显式“evidence insufficient”类原因；不能把缺失数据默认视为安全通过。
- 活动熔断记录必须具备确定性的唯一性语义，避免同一对象同一窗口内并发写出多个互相冲突的 active breaker record。
- 读取熔断状态与详情的路径必须保持只读，不得在查询时顺手修复状态或隐式落库。
- 由于 Experiment 模块尚未落地，本 Story 应继续支持通用 subject_type、subject_id 或等价范围抽象，不要为了等待 4.x 才实现熔断主线。

### Architecture Compliance

- 对齐架构模块职责：Control 模块负责阶段门槛检查、熔断、回退和恢复，因此 3.4 的熔断规则与状态管理必须落在 Control 侧。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L228]
- 对齐架构设计：审批、熔断、回退不是外围流程，而是系统主干能力；若高风险动作不能被系统统一阻断，说明架构没有成立。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L82]
- 对齐熔断架构：熔断记录至少应显式包含 trigger_source、trigger_reason、severity、blocked_scope、rollback_level、recovery_requirements，而不是单一熔断标志。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L504]
- 对齐 ADR-05：熔断与回退是控制层核心能力，因此本 Story 需要为后续回退协调器提供稳定的被阻断范围和回退层级输入。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L716]
- 对齐产品约束：熔断触发后系统必须记录回退层级与恢复前提，并阻止相关动作继续执行。[Source: _bmad-output/planning-artifacts/glimpse-8.1-prd.md#L490]
- 对齐 PRD 触发条件：连续重大风控事件、同类实验连续失败、单位净利润连续恶化、人工耗时显著超预算和数据可信度不足都应进入可测试规则集。[Source: _bmad-output/planning-artifacts/glimpse-8.1-prd.md#L554]

### Library / Framework Requirements

- 继续沿用当前仓库既有的 Python 标准库、dataclass、sqlite3、unittest 与 migration 机制，不引入规则引擎框架、任务队列或 Web 框架。
- 熔断领域逻辑优先放在 src/domain/control/，与 3.3 新建的 ProtectedActionService 并列或在同模块下扩展，不要回塞到 approval 模块。
- 持久化实现应放在 src/infrastructure/persistence/control/，并继续复用现有 schema_migrations 链路。
- 时间字段继续使用 datetime 与 UTC，保持与 Approval、Strategy、CEU、Control 现有实现一致。

### File Structure Requirements

- 优先在 src/domain/control/ 下扩展 models.py、service.py，必要时新增 circuit_breaker.py、rules.py、gates.py 或等价文件，但保持 Control 模块边界清晰。
- SQLite 仓储实现应放在 src/infrastructure/persistence/control/，新增迁移继续放在 src/infrastructure/persistence/migrations/。
- 与既有 Approval/ProtectedAction 交互时应通过控制层对外边界或共享模型完成，不要跨模块直接写表。
- 单元测试优先放在 tests/unit/control/；集成测试优先放在 tests/integration/control/，涉及执行阻断时可与 approval/control 联合测试，但不要把主测试放回 approval 目录。

### Testing Requirements

- 必须验证五类触发条件至少各有一个可测试命中路径：重大风控事件、连续失败、净利润恶化、人工耗时超预算、数据可信度不足。
- 必须验证多规则同时命中时只产出一个最终决策，并保留全部命中规则与最终选定原因。
- 必须验证活动熔断存在时，高风险动作无法继续进入执行路径。
- 必须验证相同对象不会出现多个冲突 active 熔断记录，至少通过仓储级唯一性或等价并发保护实现。
- 必须验证熔断状态查询为只读路径，不产生隐式写副作用。
- 必须验证 blocked_scope 的匹配边界：system 级熔断能够阻断下游对象动作，而无关对象不会被误阻断。
- 必须验证 recovery_requirements 在阻断结果与持久化记录中保持稳定结构，而不是自由文本漂移。

### Previous Story Intelligence

- Story 3.1 已建立统一 ApprovalService 与风险门禁，3.4 不应重新发明另一套执行前阻断入口；熔断阻断应与现有治理门禁并列收口在 Control 模块统一边界。
- Story 3.2 已建立追加式审批历史、失效/裁定和只读详情查询；3.4 的熔断记录同样应保持可追溯、可解释，并避免读路径副作用。
- Story 3.3 已首次建立 Control 模块、ProtectedActionRule、治理能力语义和统一硬保护审计，这为 3.4 提供了直接可复用的目录、命名和统一 gate 模式。
- Story 3.3 连续多轮 CR 反复证明：权限与阻断不能只在返回结果里声明，必须在真正修改/执行前的后端入口强制执行；3.4 的熔断阻断必须遵守同样原则。
- Story 3.3 最近一轮 CR follow-up 还收紧了 initiator 绑定和 governance resubmit/adjudication capability，这意味着 3.4 不应通过“新建一条旁路执行路径”绕开现有 Control/Approval 护栏。

### Project Structure Notes

- 当前仓库已有 src/domain/control/、src/infrastructure/persistence/control/ 和对应 tests 目录，3.4 应在这套新鲜建立的骨架上增量扩展，而不是重新发明模块结构。
- implementation_artifacts 目录仅用于 BMAD 跟踪；真实实现仍应进入 src/ 与 tests/。
- 3.5 将紧接着消费 3.4 产出的 rollback_level 与 recovery_requirements，因此这些字段和取值现在就要稳定，不要留成模糊占位。
- 统一执行阻断是否正确，取决于 blocked_scope 的匹配规则是否稳定；system、对象级和无关对象三类边界需要在本 Story 中写清楚，避免 DS 阶段自行猜测。

### References

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L510)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L228)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L504)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L716)
- [_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L490)
- [_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L554)
- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-edge-case-hunter-review-2026-04-15.json](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-edge-case-hunter-review-2026-04-15.json)
- [_bmad-output/implementation-artifacts/3-3-protected-actions-hard-guard.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/3-3-protected-actions-hard-guard.md)
- [src/domain/control/service.py](/workspace/Glimpse-2.0/src/domain/control/service.py)
- [src/infrastructure/persistence/control/repository.py](/workspace/Glimpse-2.0/src/infrastructure/persistence/control/repository.py)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Completion Notes List

- 已基于 sprint-status 自动选择 Epic 3 的下一个 backlog 故事 3.4，并将其推进为 ready-for-dev。
- 已将 3.4 明确定位为 Control 模块中的熔断底线能力：先实现触发规则、单一决策、活动状态和执行阻断，再由 3.5 承接四层回退执行。
- 已把 architecture 中的熔断字段约束固化为开发护栏：trigger_source、trigger_reason、severity、blocked_scope、rollback_level、recovery_requirements 不得退化成单个布尔标志。
- 已将 PRD 中的五类触发条件转译为可实现的规则范围，包括重大风控事件、连续失败、净利润恶化、人工耗时超预算和数据可信度不足。
- 已将 edge-case review 中“多条熔断规则同时命中且回退层级冲突”的风险前置写入任务与测试要求，避免 DS 阶段产生多个冲突 active breaker record。
- 已将 Story 3.3 的已验证护栏纳入 3.4 上下文，包括沿用 Control 模块统一 gate、保持读路径只读、避免旁路执行路径，以及不要把阻断规则只留在返回结果里声明。
- VS remediation: 已补充 blocked_scope 的匹配/传播语义，要求 system 级熔断向下阻断、对象级熔断精确命中且不误伤无关对象。
- VS remediation: 已补充 recovery_requirements 必须是稳定、机器可消费的结构化字段，避免 3.5/5.1 在后续故事中被迫解析自由文本。
- DS: 已在 Control 领域模型中新增 circuit breaker 评估快照、触发结果、持久化记录、执行 gate 请求/返回等稳定结构，并用枚举固定 blocked_scope、severity、rollback_level、resolution_status。
- DS: 已实现 CircuitBreakerService，将五类熔断条件转译为确定性规则，支持 severity 优先加预定义优先级的单一决策，并保留全部命中规则和 selected_rule_code 作为 decision_basis。
- DS: 已新增 SQLite circuit_breaker_records 迁移、序列表和活动唯一索引，仓储现支持创建记录、按状态/范围/对象查询活动熔断，以及读取最近熔断明细。
- DS: 已实现统一执行 gate，system 级活动熔断会向下阻断后续动作，同对象熔断会精确阻断本对象动作，并返回 breaker_ref、blocked_scope、severity、rollback_level、recovery_requirements。
- DS: 已新增 circuit breaker 单元/集成测试，并验证 8 个定向 circuit breaker 测试、13 个 Control 单元测试、15 个 Control 集成测试和 112 个全量回归测试全部通过。
- Ultimate context engine analysis completed - comprehensive developer guide created.

### Debug Log References

- create-story: Story 3.4 context generated from sprint-status, epics, architecture, PRD, edge-case review and Story 3.3 implementation artifact.
- dev-story: Implemented circuit breaker rules, persistence, structured recovery requirements, active uniqueness, and unified execution gate; validated with targeted and full unittest regression.

### File List

- _bmad-output/implementation-artifacts/3-4-circuit-breaker-engine-and-rules.md
- _bmad-output/implementation-artifacts/sprint-status.yaml
- src/domain/control/models.py
- src/domain/control/circuit_breaker.py
- src/domain/control/__init__.py
- src/infrastructure/persistence/control/repository.py
- src/infrastructure/persistence/migrations/0009_create_circuit_breaker_records.sql
- tests/unit/control/test_circuit_breaker.py
- tests/integration/control/test_circuit_breaker_repository_and_service.py

## Change Log

- 2026-04-16: 创建 Story 3.4 implementation artifact，整合 Epic、Architecture、PRD、edge-case review 与 Story 3.3 的实现经验，并将 sprint-status 中 3-4 更新为 ready-for-dev。
- 2026-04-16: Validate Story remediation，补充 blocked_scope 匹配语义与 recovery_requirements 结构化约束，降低 DS 阶段对阻断边界和恢复前提的猜测空间。
- 2026-04-16: 完成 Story 3.4 DS，实现 circuit breaker 规则评估、单一决策、SQLite 持久化、统一执行 gate 与对应单元/集成测试，并将 story 推进到 review。