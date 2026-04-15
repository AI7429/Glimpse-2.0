# Story 1.3: 实现净利润统一核算服务

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a 运营者,
I want 系统按统一公式计算净利润,
so that 不同策略、试验和时间窗口的经营结果可以被真实比较。

## Acceptance Criteria

1. 经营账本具备真实收入、现金成本、人工成本和试验损耗时，系统执行净利润计算必须使用统一公式得出净利润，且不将预估机会值计入真实收入。
2. 任一净利润值被展示时，系统必须能显示参与计算的账本字段来源，并保留对应时间窗口和对象关联。
3. 某个计算窗口内存在成本字段缺失、延迟到达或仍未确认的账本记录时，系统必须将该窗口标记为数据不完整，且不允许把该结果作为正式比较依据直接用于放量或淘汰判断。

## Tasks / Subtasks

- [x] 定义净利润统一核算契约与结果模型（AC: 1, 2, 3）
  - [x] 在 Ledger 领域下新增净利润计算服务输入模型，至少覆盖对象范围、时间窗口、账本过滤口径与完整性判定结果。
  - [x] 定义净利润结果模型，至少覆盖 gross_revenue、cash_cost、labor_cost、experiment_loss、net_profit、is_complete、missing_fields、window_start、window_end、object_ref、evidence。
  - [x] 明确“真实收入”“现金成本”“人工成本”“试验损耗”“预估机会值”的字段归属与排除规则，避免后续实现把预测值或机会值混入正式核算。
- [x] 实现 Operating Ledger 的统一公式聚合服务（AC: 1, 2）
  - [x] 基于当前 LedgerRepository 的聚合边界扩展时间窗口与对象过滤查询，默认继续排除 Story 1.2 中的 duplicate-retained 与 manual-note 样本。
  - [x] 实现统一净利润公式：net_profit = real_revenue - cash_cost - labor_cost - experiment_loss。
  - [x] 保证 Operating Ledger 中的机会值、预测收益、待确认收益等字段不会进入 real_revenue。
- [x] 实现数据完整性判定与正式比较阻断标记（AC: 3）
  - [x] 为窗口内必需成本字段建立缺失、延迟到达、未确认三类不完整原因判定规则。
  - [x] 让净利润查询结果显式返回 is_complete 与 missing_fields，并保留不能用于正式比较的原因说明。
  - [x] 为后续 Stage Gate、Critic、Experiment 结果比较提供可复用的“正式比较可用/不可用”判定口径，而不是只在调用方中临时判断。
- [x] 提供可追溯的结果查询接口或服务方法（AC: 2, 3）
  - [x] 提供按对象与时间窗口查询净利润结果的服务入口。
  - [x] 返回参与计算的账本 entry_no、核心字段映射和来源摘要，满足“可解释计算依据”要求。
  - [x] 在当前仓库无 Web/API scaffold 的前提下，最少通过领域服务或仓储查询方法暴露可测试结果，不强行引入前端或框架层。
- [x] 补充测试（AC: 1, 2, 3）
  - [x] 编写计算公式单元测试，覆盖收入、现金成本、人工成本、试验损耗的正常汇总与机会值排除。
  - [x] 编写跨窗口一致性集成测试，覆盖同一口径下 7 天、30 天或自定义窗口的结果可重复计算。
  - [x] 编写缺失成本字段阻断测试，验证 is_complete 为 false 且结果不可用于正式比较。
  - [x] 编写计算依据回溯测试，验证结果中能定位到账本记录编号、字段来源与对象关联。

### Review Findings

- [x] [Review][High] experiment_loss 被硬编码为每个窗口的必需成本字段，零试验损耗窗口会被误判为不完整，无法进入正式比较。
- [x] [Review][Medium] 延迟到达判定没有利用账本已有的 created_at / recorded_at 信息，晚到记录若未额外打自定义标记会被当作完整窗口。
- [x] [Review][Medium] 净利润 evidence 结果缺少原始来源摘要，当前实现无法满足“显示来源摘要”的 Story 要求。

## Dev Notes

- 本 Story 是 Epic 1 的第三步，建立在 Story 1.1 的统一账本模型与 Story 1.2 的双路径输入、重复排除与详情查询之上；目标是形成第一个“可用于经营比较”的统一结果服务，而不是只做一次性汇总脚本。
- 当前仓库还没有 CEU、Experiment、Snapshot 等独立模块实现，因此 Story 1.3 的对象关联应先以账本现有的 source_id、payload 中的 ceu_id / strategy_card_id / platform 等字段为主，不应提前发散出新的跨模块依赖。
- Story 1.2 已经提供 list_for_aggregation() 这一默认排除重复保留样本的聚合边界；Story 1.3 应在此基础上补足窗口过滤、对象过滤与 operating 账本字段归集，而不是重新发明第二套聚合入口。
- 当前阶段“结果查询接口”可以是领域服务或仓储方法；不要求实现完整工作台页面，但必须让后续 Critic、State Snapshot、Stage Gate 能复用统一口径。
- 本 Story 不负责设计最终 Stage Gate、Critic 打分或审批逻辑，但必须把“窗口数据不完整不能作为正式比较依据”沉淀成明确字段与返回值，供后续故事复用。

### Technical Requirements

- 必须坚持统一核算公式：net_profit = real_revenue - cash_cost - labor_cost - experiment_loss。
- 必须显式排除预估机会值、潜在收益、预测收益或任何未实际入账的机会字段，不能把它们计入 real_revenue。
- 必须把 Operating Ledger 作为净利润核算的主事实来源，并复用统一账本的时间窗口与对象关联能力；不得旁路新建平行利润表或独立事实表。
- 必须对窗口内的必需字段建立完整性判断，至少覆盖：成本字段缺失、相关记录延迟到达、记录仍未确认三类情况。
- 必须把“不完整”作为结果的一等属性返回，而不是仅通过异常或日志表达；建议至少包含 is_complete、incomplete_reasons 或 missing_fields 等结构化字段。
- 必须保留计算证据链，至少能够从净利润结果反查到账本 entry_no、关键 payload 字段名与对象/窗口范围。
- 必须继续沿用 Story 1.2 的默认聚合排除规则：duplicate-retained 与 manual-note 样本默认不进入正式净利润核算。
- 在当前仓库中，Operating Ledger payload 至少已知字段口径包括：platform、ceu_id、exposure、views 或 plays、engagement、traffic、leads、revenue、cost、labor_hours、net_profit；Story 1.3 应明确哪些字段直接参与净利润计算，哪些仅作展示或后续分析用途。
- 如果同一窗口内存在多条 operating 记录，必须定义稳定、可测试的汇总规则；如果后续需要按对象范围聚合，至少支持 source_id 或 payload 内 ceu_id / strategy_card_id 的一致过滤策略。

### Architecture Compliance

- 对齐 Ledger 模块职责：统一存储、校验、查询、时间窗口查询、对象反查与审计挂接；净利润核算应作为 Ledger/Operating 事实上的领域服务扩展，而不是新建独立报表子系统。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L143]
- 对齐 LedgerEntry 抽象：继续使用统一基表加类型扩展的方式，从 ledger_entries.payload 中提取 operating 事实字段，不新建平行账本模型。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L323]
- 对齐统一查询窗口要求：时间窗口是后续 State Snapshot、Critic 和回放能力的共同基础，因此 Story 1.3 的窗口过滤与结果结构必须可复用。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L395]
- 保持模块化单体、Python + SQLite 的最小实现方案，不引入 ORM、分析引擎、流处理框架或额外服务拆分。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L108]

### Library / Framework Requirements

- 优先沿用当前仓库既有的 Python 标准库、SQLite、unittest 与现有 LedgerRepository 模式，不额外引入 Pandas、SQLAlchemy、FastAPI 或消息队列客户端。
- 净利润配置项应优先使用当前代码库可直接承载的轻量形式，例如领域常量、配置 dataclass 或仓储内明确定义的字段映射，不要为了这一 Story 引入复杂配置系统。

### File Structure Requirements

- 净利润计算服务优先落在 src/domain/ledger/ 下，例如新建与 operating / profit 语义相关的服务文件，而不是提前创建独立 reporting 模块。
- 如需扩展仓储查询，继续在 src/infrastructure/persistence/ledger/repository.py 中增量增加窗口过滤、对象过滤和结果证据查询方法。
- 如果需要新增迁移，只允许为 Story 1.3 的最小结果支撑增加必要字段或索引；若仅通过现有 payload 即可完成核算，应优先避免额外 schema 扩张。
- 单元测试继续放在 tests/unit/ledger/；跨窗口与仓储行为测试放在 tests/integration/ledger/。

### Testing Requirements

- 必须覆盖统一公式计算，明确验证 real_revenue、cash_cost、labor_cost、experiment_loss 的符号与汇总结果。
- 必须覆盖机会值排除，证明“预估机会值”不会被误算进真实净利润。
- 必须覆盖窗口完整性判断，证明在成本字段缺失、记录延迟或未确认时结果会被标记为不完整。
- 必须覆盖结果回溯，证明能定位到参与计算的 ledger entry_no 与字段来源。
- 必须覆盖 Story 1.2 的重复样本排除边界，证明 duplicate-retained / manual-note 默认不会污染净利润结果。

### Previous Story Intelligence

- Story 1.2 已确认当前最稳定的复用边界是 LedgerRepository.list_for_aggregation()，它默认排除重复保留样本；1.3 应优先在这个边界上扩展窗口与对象过滤，而不是绕开它直接对全表做新聚合。
- Story 1.2 已落地 LedgerEntryDetail、来源追踪和 adapter/manual 入口，因此 1.3 无需再处理输入路径问题，重点应集中在 operating 事实解释、核算口径和完整性判定。
- Story 1.2 code review 暴露过一个关键工程教训：迁移必须可重复执行、测试必须覆盖 acceptance criteria 的直接证据；Story 1.3 若新增迁移或新查询，也要优先写能直接对应 AC 的测试。
- 当前仓库的 integration 测试已经使用临时 SQLite 数据库与 LedgerRepository.initialize_schema() 作为主测试骨架；1.3 应继续沿用这一模式，避免新开第二套测试基建。

### Project Structure Notes

- 当前 implementation_artifacts 仅用于 BMAD 跟踪，真实实现仍应写入 src/ 与 tests/。
- Epic 1 目前状态仍为 in-progress；Story 1.3 完成后，Epic 1 才具备进入 retrospective 或继续推进到下一个 Epic 的基础。
- 当前代码库还没有专门的查询服务层，因此 Story 1.3 可以接受“领域服务 + 仓储查询”的最小实现，不需要为了接口形式过度设计。

### References

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L188)
- [_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L287)
- [_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L449)
- [_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L603)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L143)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L323)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L395)
- [_bmad-output/implementation-artifacts/1-2-manual-and-adapter-input-paths.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/1-2-manual-and-adapter-input-paths.md)
- [src/domain/ledger/models.py](/workspace/Glimpse-2.0/src/domain/ledger/models.py)
- [src/infrastructure/persistence/ledger/repository.py](/workspace/Glimpse-2.0/src/infrastructure/persistence/ledger/repository.py)
- [tests/integration/ledger/test_intake_service.py](/workspace/Glimpse-2.0/tests/integration/ledger/test_intake_service.py)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Debug Log References

- python -m unittest tests.unit.ledger.test_profit_service tests.integration.ledger.test_profit_service
- python -m unittest discover -s tests -t . -p 'test_*.py'
- python -m unittest tests.unit.ledger.test_profit_service tests.integration.ledger.test_profit_service
- python -m unittest discover -s tests -t . -p 'test_*.py'

### Completion Notes List

- 已根据 Epics/Stories、PRD、Architecture 和 Story 1.2 的落地结果生成 Story 1.3 的 ready-for-dev 级上下文。
- 已把统一公式、机会值排除、窗口完整性判定、结果证据链和默认重复样本排除转译为实现约束，供后续 VS / DS 使用。
- 已明确当前最小落地边界：继续在 Ledger 模块内扩展净利润核算服务与仓储查询，而不是引入新模块或新技术栈。
- 已新增 NetProfitCalculationInput、NetProfitEvidence、NetProfitCalculationResult 与 NetProfitCalculationService，形成可复用的净利润统一核算入口。
- 已在 LedgerRepository 中新增 operating 账本窗口查询边界，默认沿用 include_in_aggregation 过滤，避免重复保留样本污染正式核算。
- 已实现真实收入、现金成本、人工成本与试验损耗的统一公式计算，并显式排除预估机会值、预测收益等未实际入账字段。
- 已实现窗口不完整原因识别，覆盖成本字段缺失、延迟到达与未确认三类情况，并通过 comparison_ready/is_complete 对正式比较进行阻断标记。
- 已新增单元测试与集成测试，覆盖统一公式、对象与窗口过滤、重复样本排除、延迟/未确认阻断、证据链和跨窗口一致性；全量 unittest 回归 23 项通过。
- 已根据 code review 修正 experiment_loss 必填口径，允许零试验损耗窗口在现金成本和人工成本齐备时仍被视为完整结果。
- 已将 created_at / recorded_at 纳入晚到判定，并新增基于 recorded_at 晚于窗口结束时间的集成测试覆盖。
- 已为 NetProfitEvidence 补充原始来源摘要字段，并补充单元/集成测试验证 evidence 可以返回来源摘要。
- 已复跑 Story 1.3 定向测试和全量 unittest 回归，当前全量 28 项测试通过。

### File List

- _bmad-output/implementation-artifacts/1-3-net-profit-calculation-service.md
- _bmad-output/implementation-artifacts/sprint-status.yaml
- src/domain/ledger/profit_service.py
- src/infrastructure/persistence/ledger/repository.py
- tests/unit/ledger/test_profit_service.py
- tests/integration/ledger/test_profit_service.py

## Change Log

- 2026-04-15: 创建 Story 1.3 implementation artifact，补齐净利润统一核算、完整性判定、结果追溯与测试护栏。
- 2026-04-15: 完成 Story 1.3 开发，实现净利润统一核算服务、operating 窗口查询、完整性阻断与证据链查询，并通过 Story 定向测试及全量 unittest 回归。
- 2026-04-15: 执行 code review，发现 experiment_loss 必填口径、延迟到达判定与来源摘要证据链 3 个缺口，状态回退为 in-progress。
- 2026-04-15: 修复 code review 的 3 个 findings，补齐零试验损耗窗口、recorded_at 晚到判定与 evidence 来源摘要后，复测通过并恢复为 done。