# Story 1.2: 手工录入与适配器导入双路径

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a 运营者,
I want 区分手工录入和适配器导入两种输入路径,
so that 第一阶段可以先稳定收集事实，再逐步自动化导入。

## Acceptance Criteria

1. 我录入一条市场、执行、风险或经营记录时，若选择手工录入路径，系统必须记录其来源为 manual，并保留录入人和录入时间。
2. 手工录入的事实与已有记录在关键字段上高度重复时，系统必须提示可能重复，并要求确认是合并、覆盖说明还是保留为独立记录；不允许无提示地把重复事实再次计入统一账本。
3. 重复事实被明确保留为独立记录时，该记录默认不得进入正式聚合结果，且必须显式标记为重复保留样本或人工说明样本。
4. 某条记录由适配器导入时，系统必须记录其来源为 adapter，并保留适配器标识与导入时间。
5. 同一个适配器批次或同一个源事件被重复提交时，系统必须按源事件标识执行幂等校验或批次隔离，不允许把重复导入当作新的经营事实再次计入账本。
6. 查看任一账本记录详情时，必须能明确知道该事实来自手工还是自动导入，并能查看原始来源信息。

## Tasks / Subtasks

- [x] 扩展账本来源与重复处理元数据模型（AC: 1, 3, 4, 5, 6）
  - [x] 为手工录入与适配器导入补齐来源追踪字段，至少覆盖 source_type、source_id 之外的 adapter 标识、导入时间与原始来源摘要。
  - [x] 为重复保留样本补齐显式状态字段，至少能表达“正常事实 / 重复保留样本 / 人工说明样本”以及默认是否进入正式聚合。
  - [x] 为适配器幂等补齐源事件或批次标识字段，避免把重复导入重新计入统一账本。
- [x] 实现手工录入路径与重复检测规则（AC: 1, 2, 3）
  - [x] 提供手工录入入口契约，在当前仓库无 Web scaffold 的前提下，最少实现可测试的服务接口或应用层输入边界。
  - [x] 为 market、execution、risk、operating 四类账本分别定义确定性的关键字段重复判定规则。
  - [x] 对手工重复录入返回明确冲突结果，支持合并、覆盖说明或保留独立记录三种决策分支。
- [x] 实现适配器导入路径与幂等隔离（AC: 4, 5, 6）
  - [x] 定义适配器导入请求契约，要求调用方提供 adapter 标识、源事件标识或批次标识。
  - [x] 对重复源事件执行幂等保护，或对重复批次执行隔离，不允许默默形成新的正式账本事实。
  - [x] 为适配器来源事实保留原始来源信息查询能力，满足详情查看需求。
- [x] 建立默认聚合排除与详情查询骨架（AC: 3, 6）
  - [x] 为后续统一核算、默认聚合和阶段判断提供“默认排除重复保留样本”的查询口径。
  - [x] 提供单条账本记录详情查询骨架，能返回来源类型、来源标识、录入/导入时间与原始来源摘要。
- [x] 补充测试（AC: 1, 2, 3, 4, 5, 6）
  - [x] 编写手工录入集成测试，覆盖 manual 来源、录入人、录入时间落库。
  - [x] 编写手工重复录入冲突提示测试，覆盖合并、覆盖说明或保留独立记录至少一种冲突决策分支。
  - [x] 编写重复保留样本默认聚合排除测试。
  - [x] 编写适配器导入集成测试，覆盖 adapter 标识与导入时间落库。
  - [x] 编写重复导入幂等测试，覆盖同一源事件或同一批次再次提交时不被重复计入。

### Review Findings

- [x] [Review][Patch] 重复执行迁移会让已升级数据库在再次启动时失败 [src/infrastructure/persistence/ledger/repository.py:23]
- [x] [Review][Patch] 缺少 source_batch_id 回退分支的幂等测试，AC 5 仍未被完整验收 [tests/integration/ledger/test_intake_service.py:144]
- [x] [Review][Patch] 详情与录入/导入时间的验收断言不完整，AC 1、4、6 缺少直接测试证据 [tests/integration/ledger/test_intake_service.py:30]

## Dev Notes

- 本 Story 是 Story 1.1 统一账本模型之上的输入层补强，目标是把“事实如何进入账本”收敛成可追溯、可去重、可默认排除重复样本的统一入口。
- 第一阶段仍坚持模块化单体与关系型数据库，不引入消息总线、流式导入管线或独立接入网关。
- 当前仓库没有 Web 表单或 API scaffold，因此 AC 中的“手工录入接口或表单”应落成可测试的服务边界或输入契约，而不是强行引入前端页面。
- Story 1.2 不负责实现正式净利润汇总或阶段判断，只需为后续 Story 1.3、State Snapshot、Stage Gate 提供默认排除重复保留样本的可复用查询口径。
- Story 1.1 已建立统一账本基础表、校验器与查询骨架；本 Story 应优先扩展既有 Ledger 模块，不要旁路新建第二套事实存储。

### Technical Requirements

- 必须沿用 Story 1.1 已实现的统一账本写入链路：任何 manual 或 adapter 输入都先经过账本校验，再进入持久化，不允许绕过 Ledger 校验器直接落库。
- 本 Story 必须显式补齐来源追踪契约，至少能够表达：来源类型、来源主体标识、原始来源标识、导入或录入时间，以及可供详情查看的原始来源摘要。
- 本 Story 必须显式补齐适配器幂等契约，至少要求 adapter 路径支持 source_event_id 或 source_batch_id 二选一中的一种稳定幂等依据；如果两者都支持，优先先按 source_event_id 幂等，再按批次隔离兜底。
- 本 Story 必须显式补齐重复保留样本契约，至少能够表达：是否为重复保留样本、是否为人工说明样本、默认是否进入正式聚合、关联的重复组或说明信息。
- 手工重复检测不得依赖模糊相似度作为唯一判定依据；必须为四类账本定义确定性的关键字段组合，并在实现中保持可测试、可重放、可解释。
- 为避免 Story 1.2 再次进入实现阻断，本 Story 采用以下最小重复判定键口径：
  - market：date、platform、track、competitor_sample、observation_summary
  - execution：date、ceu_id、strategy_card_id、platform、content_form、published_at
  - risk：date、platform、account、risk_type、severity
  - operating：date、platform、ceu_id，以及曝光/阅读或播放/互动/导流/询盘/收入/成本/人工耗时等经营事实组合
- 重复事实如果被明确保留为独立记录，必须默认不进入正式聚合、统一核算或阶段判断；该排除规则必须在仓储查询或等价聚合边界中可复用，而不是仅存在于调用方约定。
- “查看详情”在本 Story 中可以通过详情查询接口、服务方法或等价测试入口满足，不要求在当前阶段实现完整 Workbench 页面。

### Architecture Compliance

- 对齐 Ledger 模块职责：统一存储、校验、查询、对象反查、手工录入与适配器导入来源标记、审计日志挂接。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#5.1 Ledger 模块]
- 对齐 LedgerEntry 抽象：沿用统一基表加类型扩展方式，不要为 manual 或 adapter 单独新建平行账本表；需要的来源与重复处理元数据应在统一事实层中扩展或通过明确关联结构承载。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#6.4 LedgerEntry 抽象]
- 对齐 Observe 流程：第一阶段默认同时支持手工录入与适配器导入两条路径，但适配器导入不得绕过账本校验与审计。[Source: _bmad-output/planning-artifacts/glimpse-8.1-prd.md#7.1 Observe 流程]
- 保持模块化单体与关系型数据库方案，不引入微服务拆分、复杂流式计算管线或重型数据湖。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#4. 架构风格与约束]

### Library / Framework Requirements

- 优先沿用当前仓库已建立的 Python + SQLite 最小实现方式，不额外引入 ORM、消息队列客户端或 Web 框架。
- 迁移、仓储、校验和测试继续使用 Story 1.1 已建立的代码风格和 unittest 测试框架，避免为 Story 1.2 引入第二套技术栈。

### File Structure Requirements

- 领域模型、去重规则与输入契约应继续围绕 Ledger 模块落位，不要把 CEU、Experiment、State Snapshot 逻辑提前引入本 Story。
- 默认代码落点继续沿用 Story 1.1 的语义目录：
  - 领域模型与输入/去重规则：src/domain/ledger/
  - 持久化映射与迁移：src/infrastructure/persistence/ledger/ 与 src/infrastructure/persistence/migrations/
  - 单元测试：tests/unit/ledger/
  - 集成测试：tests/integration/ledger/
- 如果需要新增“手工录入 / 适配器导入”服务边界，优先放在现有 Ledger 模块下的等价语义文件中，不要为当前最小工程骨架额外发散出完整 application 层目录。

### Testing Requirements

- 必须至少覆盖：manual 来源写入、adapter 来源写入、手工重复录入冲突提示、重复保留样本默认排除、重复导入幂等。
- 必须验证重复样本默认不会进入正式聚合口径，而不是仅验证有标记字段存在。
- 必须验证适配器重复导入不会生成新的正式经营事实，即同一 source_event_id 或同一 source_batch_id 不能被重复计入。
- 必须验证详情查询能返回来源类型、来源标识、录入/导入时间与原始来源信息。

### Project Structure Notes

- 当前仓库仍是文档优先工作区，implementation_artifacts 只用于 BMAD 实施追踪；真实实现仍应写入 src/ 与 tests/。
- Story 1.1 已完成并沉淀了统一账本主表、校验器、基础仓储和最小测试骨架，因此 Story 1.2 应以增量迁移和增量测试方式推进，而不是重建账本模块。
- 目前实现前审阅已确认 3 个关键阻断点：重复事实判定键、重复保留样本默认排除模型、适配器幂等来源契约；本 Story 已在 Technical Requirements 中将其转化为明确实现约束，供后续 VS 和 DS 使用。

### References

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L146)
- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L186)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L129)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L202)
- [_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L216)
- [_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L278)
- [src/domain/ledger/models.py](/workspace/Glimpse-2.0/src/domain/ledger/models.py)
- [src/domain/ledger/validators.py](/workspace/Glimpse-2.0/src/domain/ledger/validators.py)
- [src/infrastructure/persistence/ledger/repository.py](/workspace/Glimpse-2.0/src/infrastructure/persistence/ledger/repository.py)
- [src/infrastructure/persistence/migrations/0001_create_ledger_entries.sql](/workspace/Glimpse-2.0/src/infrastructure/persistence/migrations/0001_create_ledger_entries.sql)
- [tests/integration/ledger/test_repository.py](/workspace/Glimpse-2.0/tests/integration/ledger/test_repository.py)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Debug Log References

- python -m unittest tests.unit.ledger.test_validation tests.unit.ledger.test_intake_service tests.integration.ledger.test_repository tests.integration.ledger.test_intake_service
- python -m unittest discover -s tests -t . -p 'test_*.py'

### Completion Notes List

- 已根据 PRD、Architecture、Epics/Stories 与 Story 1.1 已有实现生成 Story 1.2 的 ready-for-dev 级别上下文。
- 已把实现前审阅识别出的 3 个阻断点转译为 Story 级 Technical Requirements：重复事实判定键、重复保留样本默认排除模型、适配器幂等来源契约。
- 已扩展 LedgerEntry 元数据与增量迁移，补齐来源摘要、重复状态、默认聚合标记、重复组和适配器幂等键。
- 已新增 LedgerIntakeService、手工录入请求契约与适配器导入请求契约，支持手工冲突提示、merge/annotate/retain 三种决策与 adapter 幂等导入。
- 已新增详情查询与默认聚合查询骨架，并通过 unittest 覆盖 manual 来源落库、重复冲突、重复样本聚合排除、adapter 详情与 source_event 幂等。
- 已根据 code review 修复迁移重复执行问题，并补齐 source_batch_id 幂等测试及详情中的 source_id/recorded_at 断言。

### File List

- _bmad-output/implementation-artifacts/1-2-manual-and-adapter-input-paths.md
- _bmad-output/implementation-artifacts/sprint-status.yaml
- src/domain/ledger/models.py
- src/domain/ledger/validators.py
- src/domain/ledger/intake_service.py
- src/domain/ledger/__pycache__/models.cpython-39.pyc (deleted)
- src/domain/ledger/__pycache__/validators.cpython-39.pyc (deleted)
- src/infrastructure/persistence/ledger/repository.py
- src/infrastructure/persistence/ledger/__pycache__/repository.cpython-39.pyc (deleted)
- src/infrastructure/persistence/migrations/0002_add_ledger_intake_metadata.sql
- tests/unit/ledger/test_intake_service.py
- tests/unit/ledger/__pycache__/test_validation.cpython-39.pyc (deleted)
- tests/integration/ledger/test_intake_service.py
- tests/integration/ledger/__pycache__/test_repository.cpython-39.pyc (deleted)

## Change Log

- 2026-04-15: 创建 Story 1.2 implementation artifact，补齐手工录入、重复检测、默认聚合排除与适配器幂等的实现约束。
- 2026-04-15: 完成 Story 1.2 开发，实现双路径 intake 服务、重复决策、适配器幂等、详情查询与回归测试，并将状态更新为 review。
- 2026-04-15: 修复 code review 提出的迁移幂等与验收覆盖缺口，复测通过后将状态更新为 done。