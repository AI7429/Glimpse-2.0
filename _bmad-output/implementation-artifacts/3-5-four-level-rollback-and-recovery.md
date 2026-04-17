# Story 3.5: 实现四层回退与恢复流程

Status: review

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a 运营者,
I want 系统支持 Skill、Strategy、Resource、System 四层回退,
so that 出现异常后可以回到上一个稳定状态而不是继续放大损失。

## Acceptance Criteria

1. 某个对象在熔断后需要回退时，系统必须根据明确的 rollback_level 执行 Skill、Strategy、Resource、System 之一的回退，并记录目标版本或目标状态、执行时间、执行人或执行器、回退原因与回退后验证结果。
2. 某次四层回退流程执行到中途任一步失败时，系统必须记录部分失败状态并进入冻结恢复状态，不允许把系统、对象或请求误标记为已恢复稳定。
3. 某个对象或系统已经处于冻结恢复状态时，治理者尝试解除冻结必须填写人工处置结论、责任归属和解锁依据；在这些前提缺失时系统必须拒绝解除冻结。
4. 某次冻结解除申请满足前置条件时，系统仍必须显式指定目标状态为人工接管、待恢复、待回退或其他预定义稳定状态之一；目标状态缺失或不在允许集合内时不得解除冻结。
5. 某次回退完成后申请恢复正常运行时，若 recovery_requirements 或验证前提未全部满足，系统必须阻止恢复并明确提示缺失条件。

## Tasks / Subtasks

- [x] 定义回退与冻结恢复领域模型（AC: 1, 2, 3, 4, 5）
  - [x] 在 Control 模块中新增 RollbackRecord、RecoveryFreezeRecord、RecoveryCheckResult 或等价稳定模型，至少覆盖 rollback_level、target_state_or_version、executed_at、executed_by、reason、validation_result、freeze_reason、unlock_evidence、responsibility_owner、unlock_target_state。
  - [x] 固化冻结解除目标状态的最小允许集合，至少覆盖 manual-control、pending-recovery、pending-rollback 或等价稳定枚举，避免解除冻结后落入未定义状态。
  - [x] 将部分失败与冻结恢复状态建模为明确的持久化状态，而不是自由文本或仅靠日志说明。

- [x] 实现四层回退协调器与目标解析（AC: 1, 2）
  - [x] 在 Control 模块新增 rollback coordinator 或等价统一服务，接收 3.4 已产出的 rollback_level 与 breaker 上下文，按 Skill、Strategy、Resource、System 四层执行回退。
  - [x] 为每一层回退实现稳定的目标解析与记录策略，至少能保存目标版本或目标状态，并确保执行与记录在同一事务语义下完成。
  - [x] 优先复用现有持久化历史作为回退目标来源：例如 Strategy 层应先消费既有 strategy_transition_history / 当前状态记录；对于当前仓库尚不存在历史版本来源的层级，必须把目标状态解析契约显式落入 RollbackRecord 或等价模型，而不是临时发明 archive 模块或依赖自由文本。
  - [x] 当回退中途失败时，必须立即记录 partial-failure 与 freeze 状态，禁止继续把当前对象标记为已恢复稳定。

- [x] 实现冻结解除与人工处置规则（AC: 2, 3, 4）
  - [x] 为冻结状态提供显式查询、解锁申请与解锁校验入口，禁止调用方直接改写冻结状态。
  - [x] 在解锁前强制校验人工处置结论、责任归属、解锁依据与 unlock_target_state，不满足时返回结构化拒绝原因。
  - [x] 对属于高风险的恢复、解除冻结或覆盖稳定状态动作，必须通过现有 ProtectedActionService / ApprovalService 治理边界执行，并保留受保护动作审计，不允许 rollback coordinator 直接旁路改写状态。
  - [x] 保持冻结解除与状态迁移的审计可追溯，至少保留操作者、时间、理由、目标状态与相关 rollback/breaker 引用。

- [x] 实现恢复前提校验与恢复阻断（AC: 5）
  - [x] 新增 recovery requirements checker 或等价服务，复用 3.4 的 recovery_requirements 结构化字段，而不是重新定义自由文本恢复条件。
  - [x] 在进入正常运行态前统一校验 breaker 后置条件、回退验证结果与冻结状态，缺失任一前提时阻断恢复。
  - [x] 保持恢复校验路径只读，不在查询时顺手修复状态或隐式落库。

- [x] 补充测试（AC: 1, 2, 3, 4, 5）
  - [x] 编写四层回退集成测试，覆盖 Skill、Strategy、Resource、System 四类回退路径至少各一条可执行样例。
  - [x] 编写回退中途失败冻结测试，验证部分失败被记录且对象不会被误标记为稳定。
  - [x] 编写冻结状态解锁校验测试，验证人工处置结论、责任归属、解锁依据缺失时拒绝解除冻结。
  - [x] 编写冻结解除目标状态校验测试，验证 unlock_target_state 缺失或非法时拒绝解除冻结。
  - [x] 编写恢复前提不满足阻断测试，验证 recovery_requirements 未满足时不能回到正常运行态。

## Dev Notes

- 本 Story 是 3.4 的直接后续，3.4 已经实现熔断决策、active breaker 持久化、统一执行 gate 与结构化 recovery_requirements；3.5 不能重新发明一套新的恢复条件表达，而应直接消费 3.4 已落地的 rollback_level 与 recovery_requirements。
- Control 模块在架构上负责阶段门槛、熔断、回退和恢复；3.5 应继续把回退协调、冻结恢复、恢复校验收口在 Control 模块，而不是散落到 Approval、Strategy、Ledger 或未来 Experiment 模块。
- 四层回退不是单纯写一条“状态改回去”的记录：必须有明确的目标版本或目标状态、执行结果和验证结果，否则后续 Workbench/回放中心无法解释系统是否真正回到稳定态。
- edge-case review 已经指出“回退执行到一半发生失败”会让系统停在混合不稳定状态，因此 DS 阶段必须优先实现 partial-failure + freeze，而不是先乐观假设回退总会成功。
- adversarial review 已明确补充：冻结解除后必须有明确目标状态，不能只从 frozen 直接回到模糊的“正常”。建议把 manual-control、pending-recovery、pending-rollback 作为首批稳定出口，并通过枚举或等价常量固定下来。
- 3.3 与 3.4 已经反复验证：治理边界不能靠返回值提醒调用方，而必须在真实修改前的统一服务边界强制执行。3.5 的冻结解除、恢复放行和高风险恢复动作也必须遵守同样原则。

### Technical Requirements

- 必须在 Control 模块或等价统一控制层实现 rollback coordinator、freeze/unlock 校验与 recovery checker，不允许将回退和恢复逻辑散落在各业务模块内部。
- 回退与冻结模型不能只保留一个布尔 frozen 标志；至少要显式记录 rollback_level、target_state_or_version、validation_result、freeze_reason、unlock_evidence、responsibility_owner、unlock_target_state。
- unlock_target_state 必须是稳定、可测试的预定义状态集合，不能让解除冻结后的状态由调用方自由填写任意字符串。
- 回退中途失败必须显式进入 partial-failure/frozen 语义，不能写成功主记录后再靠日志补一条失败说明。
- 恢复前提校验必须直接复用 3.4 已生成的 recovery_requirements 结构化字段，不要重新引入自由文本恢复条件。
- 读取冻结状态、回退详情与恢复校验结果的路径必须保持只读，不得在查询时顺手修复状态或隐式落库。
- 若某次回退或恢复涉及高风险动作，仍必须尊重现有 ApprovalService 与 ProtectedActionService 的治理护栏，不能通过新建旁路执行路径绕过审批、保护动作或熔断门禁。
- 回退目标来源必须明确且可复用：已有持久化历史的对象优先读取现存 history/current-state 记录，不得在 3.5 为了找目标状态而临时再引入一套平行 archive 模块；没有历史来源的层级必须把目标状态解析契约显式记录到 RollbackRecord 或等价结构。

### Architecture Compliance

- 对齐架构模块职责：Control 模块负责阶段门槛检查、熔断、回退和恢复，因此 3.5 的四层回退与恢复流程必须继续落在 Control 侧。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L228]
- 对齐架构模型：第一阶段核心实体已明确包含 RollbackRecord，因此本 Story 需要把回退记录落为稳定领域模型，而不是临时日志文本。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L283]
- 对齐架构设计：回退协调器负责按层级执行 Skill、Strategy、Resource、System 四层回退，并记录目标版本/状态、执行时间、执行人、回退原因和验证结果。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L512]
- 对齐 ADR-05：熔断与回退是控制层核心能力，3.5 不是外围补丁，而是 3.4 后的主干延续。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L716]
- 对齐 Epic 3.5：必须支持四层回退、部分失败冻结、冻结解锁前置校验、解锁目标状态约束与恢复前提阻断。[Source: _bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L536]
- 对齐边界审查：回退中途失败必须记录 partial failure 并冻结恢复，不能让系统停在混合不稳定状态。[Source: _bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-edge-case-hunter-review-2026-04-15.json]
- 对齐对抗审查补充：冻结解除后必须有明确目标状态，不能无出口地直接离开冻结状态。[Source: _bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md]

### Library / Framework Requirements

- 继续沿用当前仓库既有的 Python 标准库、dataclass、sqlite3、unittest 与 migration 机制，不引入工作流编排框架、任务队列或 Web 框架。
- 领域逻辑优先放在 src/domain/control/，在已有 circuit_breaker.py、service.py、models.py 基础上扩展 rollback/recovery 能力，保持 Control 模块边界清晰。
- 持久化实现应继续放在 src/infrastructure/persistence/control/，新增迁移继续通过现有 schema_migrations 链路接入。
- 时间字段继续使用 datetime 与 UTC，保持与 Approval、Control 现有实现一致。

### File Structure Requirements

- 优先在 src/domain/control/ 下扩展 models.py、service.py，并按需要新增 rollback.py、recovery.py、coordinator.py 或等价文件，但不要把回退逻辑回塞到 approval/strategy 模块。
- SQLite 仓储实现优先放在 src/infrastructure/persistence/control/；新增表和索引迁移继续放在 src/infrastructure/persistence/migrations/。
- 单元测试优先放在 tests/unit/control/；集成测试优先放在 tests/integration/control/，若涉及审批/保护动作边界，可做 control+approval 联合测试，但主测试归属仍应在 control 目录。
- 当前仓库尚无独立 archive 模块实现；若回退目标解析需要依赖历史状态，DS 阶段应以最小后端模型/查询契约满足回退需求，不要在 3.5 提前扩展到 5.3 的完整档案中心或 UI。
- 当前仓库 Strategy 层已经存在 strategy_transition_history 与当前状态记录，可作为 Strategy rollback 目标解析的首选来源；DS 不应忽略现有历史并重新发明并行版本存储。

### Testing Requirements

- 必须验证四层回退至少各有一条成功路径，并为每条路径记录目标状态/版本与验证结果。
- 必须验证回退中途失败时进入 partial-failure/frozen 状态，而不是仍显示 stable/recovered。
- 必须验证冻结解除在缺少人工处置结论、责任归属、解锁依据时被阻断。
- 必须验证 unlock_target_state 缺失或不在允许集合内时拒绝解除冻结。
- 必须验证 recovery_requirements 未满足时不能恢复到正常运行态。
- 必须验证回退、冻结与恢复详情查询是只读路径，不产生隐式写副作用。
- 必须验证高风险恢复/解锁动作通过现有 ProtectedActionService / ApprovalService 边界进入，而不是绕过既有治理护栏直接执行。

### Previous Story Intelligence

- Story 3.4 已将 rollback_level 与 recovery_requirements 固化为稳定字段，并实现统一 breaker gate；3.5 应直接消费这些结果，而不是重新推导回退层级或恢复前提。
- Story 3.4 CR 修复已明确：熔断只应阻断显式高风险执行请求，ProtectedActionService 是统一控制边界，active breaker 在更高优先级触发时需要原位升级。这意味着 3.5 新增的恢复/解锁动作若属于高风险，也必须通过同一控制边界进入。
- Story 3.3 已建立 ProtectedActionService、治理发起/审批/确认语义和统一硬保护审计；3.5 不应绕开这些护栏去执行高风险恢复、解锁冻结或覆盖稳定状态。
- Approval 模块最近修复了基于 context_events 的时间归一化逻辑，说明恢复/解锁相关动作若需要审批上下文，必须显式处理事件时间，不要默认依赖真实当前时钟。

### Project Structure Notes

- 当前仓库已有 src/domain/control/、src/infrastructure/persistence/control/ 与对应 tests/control 目录，3.5 应在这套骨架上增量扩展。
- 当前仓库没有 archive 模块实现，也没有 rollback/freeze 现有代码；DS 阶段需要自行建立最小后端模型和持久化结构，但不要超前建设 Story 5.3 的完整档案中心。
- implementation_artifacts 目录仅用于 BMAD 跟踪；真实实现仍应落在 src/ 与 tests/。
- 3.5 会直接影响 5.1 审批/熔断中心的查询语义，因此 rollback、freeze、unlock、recovery 字段命名现在就要稳定，避免后续中心层再解析自由文本。

### References

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L536)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L228)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L283)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L512)
- [_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L548)
- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-edge-case-hunter-review-2026-04-15.json](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-edge-case-hunter-review-2026-04-15.json)
- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md#L23)
- [_bmad-output/implementation-artifacts/3-4-circuit-breaker-engine-and-rules.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/3-4-circuit-breaker-engine-and-rules.md)
- [src/domain/control/service.py](/workspace/Glimpse-2.0/src/domain/control/service.py)
- [src/domain/control/circuit_breaker.py](/workspace/Glimpse-2.0/src/domain/control/circuit_breaker.py)
- [src/infrastructure/persistence/control/repository.py](/workspace/Glimpse-2.0/src/infrastructure/persistence/control/repository.py)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Completion Notes List

- 已基于 sprint-status 自动选择 Epic 3 的下一条 backlog 故事 3.5，并将其推进为 ready-for-dev。
- 已将 3.5 明确定位为 3.4 后续控制层能力：消费 rollback_level 与 recovery_requirements，落地四层回退、partial failure freeze、unlock 校验与恢复前提检查。
- 已把架构中的 RollbackRecord、Control 职责、回退协调器要求与审查中补充的 unlock target state 约束固化为开发护栏。
- 已识别当前仓库无 archive 模块和 rollback/freeze 现成实现，因此将 3.5 的 DS 范围限制为最小可审计后端能力，不提前扩展到 5.3 工作台或档案中心。
- 已将 Story 3.4 的实现经验纳入 3.5 上下文，包括统一控制边界、结构化 recovery_requirements、熔断 active 决策升级与只读查询要求。
- 已在 Control 域新增 rollback/recovery 模型、RollbackCoordinator 与 RecoveryService，并把 partial-failure freeze、unlock_target_state 约束和 recovery checker 固化为可测试后端能力。
- 已在 Strategy 回退路径优先复用既有 strategy_transition_history 解析目标状态，其余层级则通过 target_state_contract 显式记录回退目标解析契约。
- 已为高风险解锁与恢复检查接入现有 ProtectedActionService 边界，确保冻结解除前不会旁路治理审批与受保护动作审计。
- 已新增 rollback/recovery 单元与集成测试，并通过 control 单元 21 项、control 集成 22 项与全量 unittest 128 项回归验证。
- 已完成 3.5 follow-up CR fix：active breaker bypass 不再从 ProtectedActionRequest.action_payload 读取，改为仅由 RecoveryService 通过 ProtectedActionService 内部参数传递，并补充 payload-smuggling 负向测试防止任意调用方伪造 allow_active_breaker_refs 绕过 breaker gate。
- 已完成 3.5 第二轮 follow-up CR fix：breaker bypass 已从 ProtectedActionService 的公开 evaluate_action 签名中移除，下沉到仅供 RecoveryService 调用的私有 helper，并新增回归测试锁定公开入口不能直接接收 bypass 参数。
- 已完成 3.5 第三轮 follow-up CR fix：breaker bypass 已完全移出 ProtectedActionService，对高风险 recovery/unlock 改由 RecoveryService 内部先执行受控 breaker gate，再调用不挂 breaker 的治理 service，从而避免任何 protected-action service API 面遗留 bypass 入口。

### Debug Log References

- create-story: Story 3.5 context generated from sprint-status, epics, architecture, PRD, edge-case review, adversarial review and Story 3.4 implementation artifact.
- dev-story: `python -m unittest tests.unit.control.test_recovery tests.integration.control.test_rollback_recovery`
- dev-story: `python -m unittest discover -s tests/unit/control -t . -p 'test_*.py'`
- dev-story: `python -m unittest discover -s tests/integration/control -t . -p 'test_*.py'`
- dev-story: `python -m unittest discover -s tests -t . -p 'test_*.py'`
- cr-fix: `python -m unittest tests.unit.control.test_service tests.unit.control.test_recovery tests.integration.control.test_repository_and_service tests.integration.control.test_rollback_recovery`
- cr-fix: `python -m unittest discover -s tests -t . -p 'test_*.py'`
- cr-fix-2: `python -m unittest tests.unit.control.test_service tests.unit.control.test_recovery tests.integration.control.test_repository_and_service tests.integration.control.test_rollback_recovery`
- cr-fix-2: `python -m unittest discover -s tests -t . -p 'test_*.py'`
- cr-fix-3: `python -m unittest tests.unit.control.test_service tests.unit.control.test_recovery tests.integration.control.test_repository_and_service tests.integration.control.test_rollback_recovery`
- cr-fix-3: `python -m unittest discover -s tests -t . -p 'test_*.py'`

### File List

- _bmad-output/implementation-artifacts/3-5-four-level-rollback-and-recovery.md
- _bmad-output/implementation-artifacts/sprint-status.yaml
- src/domain/control/__init__.py
- src/domain/control/models.py
- src/domain/control/recovery.py
- src/domain/control/service.py
- src/infrastructure/persistence/control/repository.py
- tests/integration/control/test_repository_and_service.py
- tests/integration/control/test_rollback_recovery.py
- tests/unit/control/test_recovery.py
- tests/unit/control/test_service.py

## Change Log

- 2026-04-17: 创建 Story 3.5 implementation artifact，整合 Epic 3.5、架构、PRD、edge-case review、adversarial review 与 Story 3.4 的实现经验，并将 sprint-status 中 3-5 更新为 ready-for-dev。
- 2026-04-17: 完成 Story 3.5 DS，实现四层回退记录、partial-failure freeze、冻结解除校验、高风险治理边界接入与恢复前提只读检查，并通过 128 项全量回归。
- 2026-04-17: 完成 3.5 follow-up CR fix，将 breaker bypass 从通用 protected-action payload 通道收口为 RecoveryService 专用的内部参数，并通过 38 项定向 control 回归与 133 项全量回归验证 payload 伪造无法绕过 active breaker gate。
- 2026-04-17: 完成 3.5 第二轮 follow-up CR fix，将 breaker bypass 从 ProtectedActionService 公开 API 中彻底移除，改为 RecoveryService 使用私有 helper 调用，并通过 39 项定向 control 回归与 134 项全量回归验证公开入口无法直接传入 bypass 参数。
- 2026-04-17: 完成 3.5 第三轮 follow-up CR fix，将 breaker bypass 完全下沉到 RecoveryService 内部编排：RecoveryService 先执行受控 breaker gate，再调用不挂 breaker 的治理 service，从而移除 ProtectedActionService 全部 bypass 入口；验证通过 39 项定向 control 回归与 134 项全量回归。