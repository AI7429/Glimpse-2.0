# Glimpse 8.1 技术架构文档

**版本**：8.1  
**日期**：2026-04-15  
**状态**：Draft  
**文档类型**：独立架构文档  
**作者**：运营者 × Copilot  
**上游业务基线**：[_bmad-output/planning-artifacts/glimpse-8.1-business-plan.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-business-plan.md)  
**上游产品契约**：[_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md)

---

## 目录

1. 文档目标
2. 架构目标与约束
3. 设计原则
4. 总体架构
5. 核心模块划分
6. 核心数据模型
7. 关键流程与数据流
8. 状态、审批与熔断架构
9. 存储与集成边界
10. 可观测性与审计
11. 安全与治理控制
12. 分阶段实施架构
13. 技术决策摘要
14. 风险与待定项

---

## 1. 文档目标

本文档定义 Glimpse 8.1 的最小正确技术架构，用于把业务基线与 PRD 翻译成可实现、可测试、可回退的系统结构。

本架构文档重点回答以下问题：

- 系统应拆成哪些模块。
- 核心对象如何存储与关联。
- Observe 到 Evolve 的主循环如何在系统中落地。
- 审批、熔断、回退如何成为架构能力，而不是流程口号。
- 第一阶段应做什么，哪些能力必须明确延后。

本文档不要求读者依赖历史版本文档才能理解。

---

## 2. 架构目标与约束

### 2.1 架构目标

Glimpse 8.1 的技术架构必须同时满足六个目标：

1. 让关键经营对象有统一数据地基。
2. 让关键经营动作留下完整审计轨迹。
3. 让评价、审批、熔断和回退成为系统内建能力。
4. 让复杂度服从 1-2 人团队的维护能力。
5. 让未来自动化扩张有清晰边界。
6. 让每个阶段都能在不推翻前一阶段的前提下演进。

### 2.2 硬约束

- 单人或 1-2 人团队可维护。
- 允许逐步上线，而不是一次性建设完整中台。
- 高风险动作必须可阻断。
- 关键状态必须可回放、可回退。
- 默认不依赖重型分布式系统。
- 默认不依赖自建训练基础设施。

---

## 3. 设计原则

### 3.1 单体优先，能力分层

第一阶段优先采用模块化单体，而不是微服务。原因很直接：8.1 当前的核心问题不是服务解耦，而是经营控制面的正确性、审计性和低运维成本。

### 3.2 数据先于自动化

所有自动化都必须建立在统一数据契约之上。没有统一账本与对象关联，自动化只会制造更快的混乱。

### 3.3 审批和熔断是一等能力

审批、熔断、回退、恢复不是外围流程，而是系统主干能力。任何高风险动作如果不能被系统阻断，说明架构没有成立。

### 3.4 事件驱动优于同步耦合

关键动作应通过领域事件串联，例如 ExperimentStarted、CriticEvaluated、RiskTriggered、ApprovalGranted。这样可以保留审计轨迹，并降低模块间硬耦合。

### 3.5 可回放优于即时聪明

8.1 优先保证之后能解释为什么做出某个经营决策，而不是追求一开始就让系统“看起来更聪明”。

---

## 4. 总体架构

### 4.1 逻辑架构总览

```text
外部输入层
	市场信号 / 平台规则 / 竞品样本 / 经营结果 / 风险事件 / 人工审批
				↓
接入与记录层
	市场账本记录器 / 执行账本记录器 / 风险账本记录器 / 经营账本记录器
				↓
领域控制层
	CEU 服务 / Strategy Card 服务 / Experiment 服务 / Approval 服务 / Critic 服务 / Archive 服务
				↓
决策与治理层
	状态建模器 / 评分器 / 阶段门槛检查器 / 熔断引擎 / 回退协调器
				↓
呈现与操作层
	市场观察台 / CEU 工作台 / Strategy Card 工作台 / Experiment 工作台 / Critic 回放中心 / 审批与熔断中心 / 档案与阶段中心
```

### 4.2 架构风格

8.1 推荐采用：

- 模块化单体
- 领域驱动分层
- 事件日志辅助的事务型核心
- 后台工作任务处理异步计算

不推荐在第一阶段采用：

- 微服务拆分
- 多代理自治编排平台
- 复杂流式计算管线
- 自建特征仓或重型数据湖

---

## 5. 核心模块划分

### 5.1 Ledger 模块

职责：承载四层账本的统一存储、校验、查询与关联能力。

子模块：

- Market Ledger
- Execution Ledger
- Risk Ledger
- Operating Ledger

输出能力：

- 统一编号
- 字段校验
- 手工录入与适配器导入来源标记
- 时间窗口查询
- 对象反查
- 审计日志挂接

### 5.2 CEU 模块

职责：管理 CEU 的生命周期、关联对象与状态。

核心能力：

- 创建与编辑 CEU
- 关联平台变体
- 关联 Strategy Card
- 汇总表现、风险与人工耗时摘要
- 控制是否进入候选执行集合

### 5.3 Strategy 模块

职责：管理 Strategy Card 的定义、状态机与档案关系。

核心能力：

- 记录适用场景与收益路径
- 记录最近 30 天胜率与利润贡献
- 驱动放量 / 保留 / 观察 / 冻结 / 淘汰状态切换
- 将状态切换写入审计事件流

### 5.4 Experiment 模块

职责：管理试验定义、执行窗口与结果归档。

核心能力：

- 定义假设、预算、窗口、成功标准、失败标准
- 校验审批要求
- 记录执行结果
- 将结果交给 Critic 评价

### 5.5 Critic 模块

职责：实现多目标评价、窗口评分与回放比较。

核心能力：

- 执行五维评分
- 维护 Critic 权重版本
- 支持 7 天、30 天、90 天窗口
- 输出建议状态
- 生成评分依据摘要
- 为回放中心提供比较视图数据

### 5.6 State Snapshot 模块

职责：将窗口期账本事实固化为可查询、可回放、可用于阶段检查的状态快照。

核心能力：

- 生成 State Snapshot
- 存储时间窗口和对象范围
- 提供历史 Snapshot 查询
- 为阶段门槛检查和回放提供中间事实层

### 5.7 Approval 模块

职责：管理风险分级、审批单、审批阻断和审批审计。

核心能力：

- 根据动作类型判断低中高风险
- 生成审批请求
- 阻断未审批执行
- 记录审批人、审批时间、审批说明

### 5.8 Control 模块

职责：实现阶段门槛检查、熔断、回退和恢复。

核心能力：

- 检查阶段升级条件
- 执行禁止自动化事项硬保护
- 响应熔断触发条件
- 协调 Skill / Strategy / Resource / System 四层回退
- 校验恢复前提是否满足

### 5.9 Archive 模块

职责：维护当前主策略、历史高绩效策略、冻结策略和淘汰策略的长期档案。

核心能力：

- 记录策略历史
- 记录淘汰原因
- 记录阶段切换历史
- 提供回退目标查询

### 5.10 Workbench 模块

职责：提供运营者与系统交互的统一后台界面。

建议视图：

- 市场观察台
- CEU 工作台
- Strategy Card 工作台
- Experiment 工作台
- State Snapshot 工作台
- Critic 回放中心
- 审批与熔断中心
- 档案与阶段中心

---

## 6. 核心数据模型

### 6.1 领域实体

第一阶段最少需要以下实体：

- CEU
- CEUVariant
- StrategyCard
- Experiment
- ApprovalRequest
- LedgerEntry
- StateSnapshot
- CriticEvaluation
- CriticWeightVersion
- RiskEvent
- ProtectedActionRule
- RollbackRecord
- ArchiveRecord
- StageCheckpoint

### 6.2 关键关系

```text
CEU 1 --- n CEUVariant
CEU n --- n StrategyCard
StrategyCard 1 --- n Experiment
Experiment 1 --- n LedgerEntry
Experiment 0..1 --- n ApprovalRequest
Experiment 0..n --- n RiskEvent
Experiment 0..n --- n CriticEvaluation
CriticEvaluation n --- 1 CriticWeightVersion
StateSnapshot n --- n LedgerEntry
StrategyCard 1 --- n ArchiveRecord
System 1 --- n ProtectedActionRule
System 1 --- n StageCheckpoint
```

### 6.3 统一标识规则

建议所有核心对象使用可读编号：

- CEU-0001
- STR-0001
- EXP-0001
- APR-0001
- STS-0001
- RSK-0001
- EVA-0001
- WGT-0001
- GAR-0001

编号必须稳定，不得因状态变更而重建。

### 6.4 LedgerEntry 抽象

四层账本建议采用统一基表加类型扩展的建模方式：

- 通用字段：id、ledger_type、occurred_at、source_type、source_id、payload、created_by
- 类型字段：按市场、执行、风险、经营四类扩展

这样可以保证统一审计、统一查询窗口和统一事件回放。

其中 source_type 在第一阶段至少支持 manual 和 adapter 两种来源，并且任何导入路径都必须先落账本校验，再进入领域服务。

### 6.5 StateSnapshot 抽象

StateSnapshot 必须作为独立实体落表，而不是仅在阶段检查时动态计算。建议字段至少包含：

- id
- object_scope
- window_start
- window_end
- platform_role_state
- track_maturity
- pattern_effectiveness
- risk_health
- primary_frontstage_priority
- source_summary
- generated_at

### 6.6 CriticWeightVersion 抽象

Critic 权重必须版本化管理。建议字段至少包含：

- id
- effective_month
- weight_payload
- change_reason
- expected_impact
- review_due_at
- approval_request_id
- rolled_back_from_id

### 6.7 ProtectedActionRule 抽象

禁止自动化事项建议通过 ProtectedActionRule 建模，至少包含：

- id
- action_type
- protection_level
- block_mode
- extra_approval_required
- double_confirm_required
- status
- updated_reason

---

## 7. 关键流程与数据流

### 7.1 Observe 数据流

```text
外部信号输入
	→ 手工录入或适配器导入校验
	→ 市场观察记录创建
	→ Market Ledger 入账
	→ 生成状态建模待处理事件
```

关键要求：

- 观察记录不能直接改写策略状态。
- 所有外部信号必须先成为账本事实，再进入后续判断。

### 7.2 Model 数据流

```text
四层账本窗口数据
	→ 状态建模器
	→ 生成状态快照
	→ 写入 State Snapshot
	→ 按需生成 StageCheckpoint
```

状态快照至少包含：

- 平台角色状态
- 赛道成熟度
- 模式有效度
- 风险健康度
- 收益前台优先级

### 7.3 Hypothesize 数据流

```text
状态快照
	→ 策略建议生成器
	→ 生成新 StrategyCard 或 Experiment 草案
	→ 如有风险要求则进入审批前校验
```

### 7.4 Experiment 数据流

```text
Experiment 草案
	→ 审批模块校验
	→ 执行中状态
	→ Execution Ledger / Operating Ledger / Risk Ledger 持续写入
	→ Experiment 结束
```

### 7.5 Judge 数据流

```text
Experiment 结果 + 时间窗口数据 + CriticWeightVersion
	→ Critic 评分
	→ 生成 CriticEvaluation
	→ 产出放量 / 保留 / 观察 / 冻结 / 淘汰建议
```

### 7.6 Evolve 数据流

```text
CriticEvaluation + 审批结果 + ProtectedActionRule 检查
	→ Strategy 状态机
	→ Archive 记录变更
	→ StageCheckpoint 重算
	→ 必要时触发回退或升级提示
```

---

## 8. 状态、审批与熔断架构

### 8.1 Strategy 状态机

StrategyCard 只能在以下状态间迁移：

- 观察
- 保留
- 放量
- 冻结
- 淘汰

建议限制迁移规则：

- 观察 可转 保留 / 冻结 / 淘汰
- 保留 可转 放量 / 冻结 / 淘汰
- 放量 可转 保留 / 冻结 / 淘汰
- 冻结 可转 观察 / 淘汰
- 淘汰 为终态，不可直接回到主干

### 8.2 Experiment 状态机

建议状态：

- Draft
- PendingApproval
- Approved
- Running
- Completed
- Stopped
- RolledBack

任何中高风险 Experiment 都不能从 Draft 直接跳到 Running。

### 8.3 审批架构

审批建议采用独立实体 ApprovalRequest，而不是在业务表中直接塞审批字段。原因是：

- 可以保留多轮审批历史
- 可以支持驳回、重提、补充说明
- 可以完整审计

### 8.4 禁止自动化保护架构

禁止自动化事项不应散落在各模块的 if 判断中。建议由 Control 模块统一维护 ProtectedActionRule，并在高风险状态变更、治理动作和恢复动作前执行硬保护检查。

默认受保护动作至少包括：

- 修改硬边界
- 关闭 kill switch
- 删除风险账本记录
- 覆盖当前主策略档案
- 绕过审批上线高风险试验

### 8.5 熔断架构

熔断不应只是一条布尔标志。建议使用：

- trigger_source
- trigger_reason
- severity
- blocked_scope
- rollback_level
- recovery_requirements

这样才能支撑后续的恢复判断和回放解释。

### 8.6 回退协调器

回退协调器负责在熔断后按层级执行回退：

1. Skill 回退
2. Strategy 回退
3. Resource 回退
4. System 回退

每一层回退都必须记录：

- 目标版本或目标状态
- 执行时间
- 执行人或执行器
- 回退原因
- 回退后验证结果

---

## 9. 存储与集成边界

### 9.1 存储建议

第一阶段建议使用关系型数据库作为主存储，因为 8.1 的核心是：

- 强关联对象
- 可审计状态变更
- 明确约束
- 时间窗口查询

推荐最低组合：

- 主数据库：PostgreSQL 或等价关系型数据库
- 对象存储：用于母资产、附件、回放素材
- 任务队列：用于异步评分、回放生成、阶段检查

### 9.2 集成边界

外部系统只通过适配器层接入，不允许业务核心直接依赖第三方接口格式。

建议设置三类适配器：

- 输入适配器：采集市场信号、平台规则变化、经营结果
- 执行适配器：触发内容生成、平台适配、外部动作执行
- 输出适配器：导出报表、回放视图、审计记录

输入适配器只能写入标准化导入接口，不得直接改写核心对象状态；所有 adapter 输入与 manual 输入都必须经过相同的账本校验与审计链路。

### 9.3 Skill 集成边界

Skill 不应直接改写核心表状态。Skill 的职责应是：

- 处理输入
- 产生候选结果
- 通过标准接口提交结果

真正改变业务状态的必须是领域服务，而不是 Skill 本身。

---

## 10. 可观测性与审计

### 10.1 业务审计日志

以下动作必须写入业务审计日志：

- CEU 创建、归档、恢复
- Strategy 状态切换
- Experiment 启动、停止、完成
- 审批通过、驳回
- 熔断触发、回退、恢复
- 阶段门槛通过或失败

### 10.2 系统观测指标

至少监控：

- 账本写入成功率
- 关键字段缺失率
- 审批阻断命中率
- critic 任务执行成功率
- 熔断触发次数
- 回退成功率

### 10.3 回放能力

回放中心至少应支持三种视角：

- 按 StrategyCard 回放
- 按 Experiment 回放
- 按时间窗口回放

每次回放必须能看到：

- 当时的状态快照
- 实际动作
- 实际结果
- critic 结论
- 最终状态变化

---

## 11. 安全与治理控制

### 11.1 权限分层

第一阶段至少区分三类权限：

- 只读观察
- 运营操作
- 治理审批

### 11.2 关键保护规则

以下动作必须受额外保护：

- 修改硬边界
- 修改评分权重
- 执行高风险恢复
- 覆盖当前主策略
- 删除风险账本记录

这些动作必须统一进入 ProtectedActionRule 检查，不能由各模块自行决定是否放行。

### 11.3 数据不可抵赖

关键操作记录必须保留操作者、时间、原因和变更前后状态，避免后续无法解释“是谁在什么时候改了什么”。

---

## 12. 分阶段实施架构

### 12.1 第一阶段架构

目标：建立最小经营控制面。

必须落地：

- Ledger 模块
- CEU 模块
- Strategy 模块
- Experiment 模块
- Approval 模块
- State Snapshot 模块
- Critic 模块
- Control 模块中的熔断与阶段检查基础能力
- Control 模块中的禁止自动化硬保护
- Workbench 的基础界面

可以简化：

- 状态建模器先用规则与汇总视图实现
- Critic 先用可配置评分规则实现
- Critic 权重先用版本表和月度复核实现
- 回放先做列表与详情视图，不做复杂可视化

### 12.2 第二阶段架构

目标：增强参数化策略升级能力。

新增重点：

- 更丰富的状态快照
- 多策略组合比较
- 前台主角色动态切换
- 更细的阶段门槛判断

### 12.3 第三阶段架构

目标：进入受控自进化。

新增重点：

- teacher / student / judge 结构化学习
- 自动主干提议机制
- 更高自治度实验循环

但即使到第三阶段，也不应允许未经审批的高风险自动并入主干。

---

## 13. 技术决策摘要

### ADR-01：第一阶段采用模块化单体

原因：低运维、低复杂度、易审计、适配 1-2 人团队。

### ADR-02：关系型数据库作为主存储

原因：对象关联强、状态转换多、审计要求高。

### ADR-03：业务核心通过领域服务改写状态

原因：避免 Skill 或外部适配器绕过治理规则直接写核心状态。

### ADR-04：审批作为独立领域对象

原因：支撑阻断、审计、多轮审批与恢复场景。

### ADR-05：熔断与回退作为控制层核心能力

原因：这是 8.1 是否成立的关键，不是外围补丁。

### ADR-06：State Snapshot 作为独立领域实体

原因：阶段检查、历史回放和策略判断都需要稳定的中间事实层，不能依赖实时重算。

### ADR-07：Critic 权重必须版本化并月内冻结

原因：评价器本身必须可审计、可回滚，避免结果驱动下的即时漂移。

### ADR-08：禁止自动化事项采用统一规则引擎保护

原因：治理边界必须集中执行，不能分散在局部模块里被绕过。

---

## 14. 风险与待定项

### 14.1 当前主要风险

- 如果账本字段定义过于宽泛，后续回放与比较会失真。
- 如果 Critic 权重治理不严，系统会重新退化为“看流量做决策”。
- 如果适配器层直接写核心状态，审批和熔断会失效。
- 如果第一阶段就试图覆盖过多平台和执行动作，系统复杂度会先于证据增长。

### 14.2 待定项

- 第一阶段 Workbench 是先做单页后台还是多视图后台。
- Skill 注册中心是先做轻量配置表，还是从一开始就做独立模块。
- 回放中心第一版是否需要图表，还是先以结构化时间线为主。

---

**一句话结论**

Glimpse 8.1 的正确架构，不是先造一台更复杂的自动化机器，而是先造一台对经营事实、评价逻辑、审批边界和回退路径都足够诚实的控制系统；只有这个控制面成立，后续更强的自动化才有资格进入主干。