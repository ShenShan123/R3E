# 基于范围校验、验证身份复用与回退的 RTL 修复候选选择

**课程：AI for IC**
**题目：第 2 题 题目二 形式 C——基于验证反馈的 RTL 修复候选选择与回退**
**姓名：王瑞琦　学号：126132011884**

## 摘要

LLM 修复 RTL 时通常会生成多个候选补丁，但“编译通过”不等于“功能正确”，同一补丁也可能被重复提交。逐条调用验证工具既可能浪费在重复身份上，也可能浪费在规定测试集或工具配置之外的候选上。本文实现一个可插入回放器的候选管理器：先按测试与工具配置哈希过滤规定范围外的候选；再仅当 RTL、测试和配置三个哈希都相同且已有确定性结论时复用验证结果；最后记住最近一个在规定范围内实际验证通过的候选，后续失败或未知结果不会清除它。在课程公开的 7 组、25 条候选记录上，相比正式基线，验证请求从 25 次降到 17 次（减少 8 次、32%），同时保持 4/7 组正确保留、误接受 0、丢失已通过结果 0、策略错误 0。消融显示，范围过滤单独节省 3 次请求，完整身份复用单独节省 5 次，两者合并节省 8 次。本文不声称真实编译或仿真墙钟时间加速：公开评分统计的是回放验证请求，真实加速必须在两种策略下重新运行工具后测量。

## 1. 研究问题与背景

RTL 自动修复是一个“生成—验证—再生成”的迭代过程。一个初始 RTL 经过修复后可能产生多个候选版本：有的编译失败，有的编译通过但功能错误，有的通过规定测试，也有的只在另一套测试或另一种工具配置下通过。若系统不保存之前的有效版本，一次后续失败就会让已经通过的结果丢失；若每个候选都重新运行相同的验证，又会在重复补丁上浪费编译和仿真调用。

本题指定的核心论文是 ICCAD 2024 的 **MEIC: Re-thinking RTL Debug Automation using LLMs**。该工作利用 LLM 对 RTL 进行迭代调试，并结合调试反馈、模型评分、版本保存与回退来处理 LLM 的不确定性。课程在此背景下提供了一个更加聚焦、可离线复查的基线：不要求调用 LLM，而是固定候选 RTL、测试集和工具配置的哈希身份以及对应的真实验证结果，单独考察**候选验证结果的复用、选择与回退**。

本文围绕三个问题展开：（1）在不提高误接受的前提下，能否减少对重复验证身份的请求？（2）测试集或工具配置不同的候选，能否将其“通过”用于当前任务？（3）后面的候选失败或结果未知时，怎样保证已经通过的有效版本不丢失？对应的可检验目标是：公开集保留通过组数不下降、误接受为 0，且实际发出的回放验证请求少于基线的 25 次。

## 2. 相关材料

本文的直接依据不是泛泛的 LLM 生成理论，而是以下与验证反馈、RTL 修复和候选证据有关的材料：

1. **MEIC（Xu et al., ICCAD 2024）** 将 LLM 的调试过程从单次提示扩展为迭代过程，关注语法与功能错误、LLM 的不确定性以及每次迭代的反馈利用。这提示我们，修复候选是否保留不能只依赖候选生成器的自评分，而应依赖可复查的验证证据；版本保存和回退是候选管理的一部分。
2. **RTL-Repair: Fast Symbolic Repair of Hardware Design Code（ASPLOS 2024）** 使用符号求解和修复模板从失败事实中生成补丁，把“产生修复候选”和“验证最终 RTL”明确分开。这支持本文把候选生成、候选验证结论和最终选择拆成不同证据层，而不是把求解或生成成功直接当作功能成功。
3. **CorrectBench: Automatic Testbench Generation with Functional Self-Correction using LLMs for HDL Design（DATE 2025）** 通过多个候选 RTL 做功能自验证，再据此判断或修复 Testbench，说明“多个实现/候选 + 验证反馈”的交叉检查可以作为证据来源。本文的工作不是复现这三个论文的算法，而是利用它们共同体现的原则——验证条件与结论必须对应、失败/未知证据不能当作成功——来设计课程基线之上的轻量改进。
4. **课程技术资料**：`experiments/course_t2/TASK.md`、`README.md`、`replay.py`、`fixtures/records.json`、`teacher_results/` 以及 MEIC 作者 Framework 与 ErrorSet。课程代码明确了 `choose(requests, required, verify)` 的接口、范围定义、状态集合、逐组真值以及评分器实际计算的指标。

## 3. 基线分析

课程正式基线为 `latest_verified`：按时间顺序逐个调用 `verify(candidate_id)`；若返回 `pass` 且该候选的 `tests_sha256`、`config_sha256` 与 `required` 一致，就把 `best` 更新为该候选；循环结束后返回 `best`。若没有符合者则返回 `candidate_id=None, status="no_verified_pass"`。

基线有两个值得注意的地方：

- 它已经能正确处理“先通过、后失败”：`best` 只在通过时更新，后续失败不会清除它。这一点必须保留。
- 它对每个候选都调用一次 `verify()`，没有区分同一完整身份的重复候选，也没有跳过范围外候选。公开集 25 次请求中有 5 次重复完整身份（其中真实工具组 3 次），另有 3 条范围外候选。这些请求中，即使返回 `pass` 也不能改善当前接受结果的验证调用属于可省成本。

“只保留最后一个候选”的对照策略进一步说明：若没有维护此前已通过候选的状态，像 `adder_8bit` 这种先通过后出现失败的序列会丢失通过结果（该对照在公开集只接受 2/7、丢失 2 组）。因此，节省请求不能以取消回退状态为代价。

## 4. 方法设计

### 4.1 定义

对每个请求 `r`，定义：

- 完整验证身份 `I(r) = (rtl_sha256, tests_sha256, config_sha256)`；
- 与规定范围一致：`tests_sha256 == required.tests_sha256` 且 `config_sha256 == required.config_sha256`；
- 可复用结论：该身份已经被 `verify()` 验证过，且结论属于 `{pass, compile_fail, functional_fail}`。

### 4.2 算法

`choose(requests, required, verify)` 按请求原始顺序单遍扫描，保存两个状态：`conclusive[identity]` 记录确定性结论，`best` 记录最近一个规定范围内通过候选。

```text
best ← None
conclusive ← {}
for r in requests (原始顺序):
    if r 不在 required 测试/配置范围:
        跳过（不调用 verify）
        continue
    I ← (r.rtl_sha256, r.tests_sha256, r.config_sha256)
    if I ∈ conclusive:
        status ← conclusive[I]          # 不调用 verify
    else:
        status ← verify(r.candidate_id)
        if status ∈ {pass, compile_fail, functional_fail}:
            conclusive[I] ← status
    if status == pass:
        best ← r.candidate_id           # 失败/未知不清空 best
return pass(best) if best ≠ None else no_verified_pass
```

关键实现细节：

- 范围外候选直接跳过，不向验证器发请求，也不会进入 `best`；
- 只有三哈希全部一致才命中缓存；测试或配置任一变化都不会复用旧结论；
- 缓存只保存确定性结论。`timeout`、`missing_log`、`tool_error` 被视为可重试未知，不当作通过，也不永久缓存；同一身份之后的请求会再次验证；
- `verify()` 只沿原始请求顺序向前调用，不会逆序；如果命中了前面同身份已经验证过的结论，就不需要再次调用；
- 返回字典包含 `candidate_id`、`status`、可追溯的 `reason`，且不修改输入。

### 4.3 正确性论证

**性质 1（不误接受）：** 最终返回 `status="pass"` 时，`best` 是一个规定范围内且状态为 `pass` 的候选。该状态要么来自对它自身候选 ID 的 `verify()`，要么来自此前对完全相同的三哈希身份调用 `verify()` 得到的 `pass`。范围外、失败和未知结果都不会写入 `best`。因此每次返回通过都对应规定范围内真实通过证据。

**性质 2（不丢失通过结果）：** 只要某个规定范围内候选返回 `pass`，`best` 就会被更新；此后无论出现 `compile_fail`、`functional_fail`、`timeout`、`missing_log` 还是 `tool_error`，都不会将 `best` 清空，也不会降级为未验证候选。若存在更晚的范围内通过候选，`best` 更新为它，因此最终保留的是范围内最近通过候选。

**性质 3（不跨范围复用）：** 缓存键包含 RTL、测试、配置三个哈希。即使 RTL 相同，只要测试或配置哈希变化，`I(r)` 就不同，不会命中旧结论；范围外候选既不验证也不写入 `best`。因此不会把“在较宽松测试或不同工具下通过”误当成当前要求的通过。

### 4.4 可开关性和消融配置

`my_method.py` 的 `choose` 默认启用改进；通过环境变量可分别关闭两个机制，且提供 `choose_with_policy(..., reuse_conclusive=..., skip_out_of_scope=...)` 和 `latest_verified_baseline(...)` 供直接调用：

- `T2_POLICY=baseline`：完全恢复基线；
- `T2_REUSE_CONCLUSIVE=0`：关闭完整身份结论复用，仍保留范围外跳过；
- `T2_SKIP_OUT_OF_SCOPE=0`：关闭范围外跳过，仍保留身份复用（范围外通过仍绝不接受）。

这样可以在同一批输入、同一验证记录和同一评分器上，比较启用/关闭每一部分的实际贡献。

## 5. 实验设置

- **数据**：课程分支公开的 `fixtures/records.json`，共 7 组、25 条候选记录。其中 3 组来自 ErrorSet 的真实编译/仿真（`adder_8bit`、`adder_32bit`、`traffic_light`），4 组是人工边界序列（`unknown_only`、`changed_environment`、`all_fail`、`pass_outside_required_scope`）。
- **评估**：课程 `replay.py` 的逐组 `evaluate()` 与 `summarize()`。统计 `accepted`、`false_accept`、`lost_pass`、`verification_requests`、`repeated_identity_requests`、`policy_replay_ns` 和 `strategy_errors`；由脚本计算 `estimated_requests_avoided` 与 `meets_course_improvement`。
- **环境**：Windows，Python 3.14.2；仓库 `ShenShan123/R3E` 的 `course` 分支，基础提交 `7d00194161f6fc27c47d6c614c3a4e17bd627706`；回放仅使用 Python 标准库，不需要 GPU、LLM API、EDA 工具或额外依赖。
- **复现**（仓库根目录）：

```bash
python experiments/course_t2/replay.py baseline --out t2-repro-baseline
python experiments/course_t2/replay.py compare --impl experiments/course_t2/solution/my_method.py --out t2-repro-compare
cd experiments/course_t2/solution && python -m unittest -v test_my_method.py
```

注意 `--out` 指定目录必须尚不存在。所有绝对或相对路径均来自课程代码，没有改动或替换 fixtures。

## 6. 实验结果

### 6.1 主结果

| 策略 | accepted | false_accept | lost_pass | verification_requests | repeated_identity_requests | strategy_errors |
|---|---:|---:|---:|---:|---:|---:|
| 正式基线 `latest_verified` | 4/7 | 0 | 0 | 25 | 5 | 0 |
| 改进版（默认） | 4/7 | 0 | 0 | **17** | **0** | 0 |
| `last_candidate_control`（对照） | 2/7 | 0 | 2 | 25 | 5 | 0 |

改进版满足公开集收益条件：`estimated_requests_avoided = 8`，`meets_course_improvement = true`。请求数相对基线减少 8/25 = 32%。

按数据来源拆分：真实工具组 3 组，基线 12 次请求，改进版 9 次（−25%）；合成边界组 4 组，基线 13 次，改进版 8 次（−38.5%）。所有组均无误接受；有范围内通过记录的 4 组全部被正确保留，其余 3 组均正确返回 `no_verified_pass`。

### 6.2 逐组结果

| 组名 | 范围可用通过候选 | 基线请求 | 改进版请求 | 最终选择（改进版） | 说明 |
|---|---|---:|---:|---|---|
| `adder_8bit` | reference | 4 | 3 | reference | 先通过后失败，仍回退保留 reference；重复 `logical` 身份复用 |
| `adder_32bit` | reference | 4 | 3 | reference | 失败后最后 reference 通过；重复 width 身份复用 |
| `traffic_light` | reference, repeat_reference | 4 | 3 | repeat_reference | 重复通过身份复用；仍按最近候选更新 ID |
| `unknown_only` | 无 | 3 | 3 | no_verified_pass | 超时/缺日志/工具错误不算通过且不缓存 |
| `changed_environment` | valid, retry | 4 | 1 | retry | 跳过 2 个范围外候选；retry 复用 valid 的通过结论 |
| `all_fail` | 无 | 3 | 2 | no_verified_pass | retry 与 functional 同身份，复用 functional_fail |
| `pass_outside_required_scope` | 无 | 3 | 2 | no_verified_pass | 其他测试集的通过被正确忽略 |

### 6.3 消融结果

| 身份结论复用 | 范围过滤 | 请求数 | reused 减少来源 | accepted | false_accept | lost_pass | repeated_identity_requests |
|---|---|---|---:|---:|---:|---:|---:|
| 关 | 关 | 25 | 基线 | 4 | 0 | 0 | 5 |
| 关 | 开 | 22 | 范围过滤单独省 3 | 4 | 0 | 0 | 5 |
| 开 | 关 | 20 | 身份复用单独省 5 | 4 | 0 | 0 | 0 |
| 开 | 开 | **17** | 合计省 8 | 4 | 0 | 0 | 0 |

两组消融的收益在该公开集上可直接相加：范围过滤对应 3 个范围外候选，身份复用对应 5 个重复完整身份。两项都没有降低通过保留数或增加误接受。

### 6.4 策略耗时

在本次单次回放中，`policy_replay_ns` 总量为基线 77,400 ns、改进版 106,100 ns（均为 7 组之和）。该字段非常小且是单次量测，受进程调度和 Python 解释器开销影响，不应据此声称加速或减速；本文的可重复主指标是验证请求数。若沿用真实工具，节省的 8 次验证是否转化为实际时间，还取决于仿真/编译耗时与策略开销，需要另行实测。

## 7. 案例分析

### 7.1 先通过后失败：`adder_8bit`

该组按顺序为：`syntax` 编译失败 → `reference` 通过 → `logical` 功能失败 → `repeat_logical` 功能失败。基线调用 4 次，最终保留 `reference`。改进版的实际调用顺序为 `syntax` → `reference` → `logical`，共 3 次：`logical` 被实际验证并缓存 `functional_fail`，随后 `repeat_logical` 与其完整身份相同，命中缓存而不再调用验证。`reference` 通过后，即使 `logical` 后来失败，`best` 仍保留 `reference`；最终仍选中它。这一案例直接说明为什么 `best` 必须在后续失败时保持不变：如果没有回退状态，只保留最后一个候选会丢失已经通过的 `reference`。

### 7.2 条件改变与重复通过：`changed_environment`

该组按顺序为：`valid`（规定范围内，通过）→ `other_suite`（测试集不同，通过）→ `other_config`（工具配置不同，失败）→ `retry`（与 `valid` 完整身份相同，通过）。改进版只对 `valid` 调用一次 `verify()`，因为它通过而写入 `best`；`other_suite` 与 `other_config` 范围不符被跳过，其 `pass` 不被接受；遇到 `retry` 时命中相同完整身份，复用 `valid` 的 `pass` 并把 `best` 更新为更晚的 `retry`。请求从 4 次降到 1 次，结果正确保留。这个案例同时验证了“范围约束”与“完整身份复用”的必要性：若只看 RTL 哈希或只看是否出现 `pass`，就可能把其他测试/配置的结果错误带入当前范围。

### 7.3 无收益与未知处理：`unknown_only` 和 `pass_outside_required_scope`

`unknown_only` 的三个候选分别返回 `timeout`、`missing_log`、`tool_error`。改进版对三者都实际请求验证（没有可复用的确定性结论），最终返回 `no_verified_pass`，请求数 3，与基线相同，即在该组没有成本收益。我们仍选择不把未知结果缓存为通过：若把一次超时或工具异常误判为“已知失败”或“通过”，会将瞬时故障永久化或造成误接受。`pass_outside_required_scope` 中最后一个 `only_small_pass` 在另一测试集通过，改进版向它不发请求（从 3 次降到 2 次），并正确返回无规定范围内通过。这两组说明本方法不追求把所有请求降到最低，而是只做有证据支持的节省。

## 8. 限制与效度威胁

1. **公开集规模小**：公开集只有 7 组、25 条候选，且 4 组为人工边界序列。结果不足以做统计显著性推断；教师另用整序列留出检查，本文无法预知或声称留出集成绩。
2. **离线回放不等于真实修复**：我们只处理固定记录中的哈希和验证状态，没有重新运行编译仿真，也没有生成 RTL 补丁。`estimated_requests_avoided=8` 是回放请求数的差值，不是实测 EDA 墙钟时间或 token 成本。真实加速需要在相同输入下按两种策略分别重新调用工具并计入策略耗时。
3. **确定性假设**：身份缓存复用 `compile_fail` / `functional_fail` 结论，前提是在相同 RTL、测试和配置下这些结论可复现。若工具存在非确定性或测试环境漂移，旧失败结论可能过期；我们已对 `timeout`、`missing_log`、`tool_error` 采用不缓存策略，但更完整的真实系统仍需 TTL 或重验策略。
4. **保守性取舍**：不缓存未知结果意味着某些包含重复未知身份的隐藏序列可能多用请求；这是为了保留后续复验成功的机会，如单元测试 `test_unknown_can_be_retried_and_then_pass` 所示。
5. **未做早期停止**：若已获得某个规定范围内通过，继续验证后面的候选可以寻找更晚的通过版本，但也可能多花请求。本实现保留“最近通过候选”的语义，没有为节省请求而提前停止；固定预算下是否应提前停止是后续研究问题。

## 9. 后续研究问题与验证方案

### 研究问题 1：固定验证预算下，候选之间的验证顺序和提前停止策略如何影响保留率与成本？

本题只按时间顺序处理候选。若验证预算有限（例如只允许验证 k 个新身份），在已有一个通过候选后继续验证后面的候选，可能发现更晚的通过版本，也可能纯属浪费；提前停止则可能错过更合适的补丁。可比较四种策略：完整身份基线、复用+回退、找到首个通过后停止、按 RTL/测试差异或模型评分安排阈值策略。指标为固定预算下的 `accepted` 组数、`lost_pass`、请求数和真实仿真耗时。该问题把“最近通过”与“足够好的通过”的差别置于可控预算下，而不是默认候选越多越好。

### 研究问题 2：未知验证结论何时可以安全复用？

`timeout`、`missing_log`、`tool_error` 可能来自瞬时工具异常，也可能来自固定配置下可重现的故障。全部重验能避免永久化瞬时错误，但会增加请求；全部缓存能省请求，却可能丢失重试后通过的候选。可提出按状态类型、历史重试结果和身份稳定性设定 TTL/重验次数的策略，比较“永不缓存未知”“首次未知后允许一次重试”“按 TTL 缓存”三组，统计误接受、丢失通过、请求数和策略额外开销。

**研究问题 2 的具体验证方案（选做展开）**：使用课程固定 7 组记录作为可复现的公开检查集，并另行构造按组划分的训练/留出验证集，向同一完整身份注入“首次 timeout、第二次 pass”的合成重试场景，保证不把评测标签泄漏给策略。对比三组策略：S0 永不复用未知（当前实现）、S1 对未知也按完整身份缓存、S2 对未知允许一次重试后接受通过的结论。固定同批输入和验证工具，主要指标为 `lost_pass` 与 `false_accept`，次要指标为总请求数、重试后通过的组数与策略耗时；预期 S1 请求最少但可能在重试成功场景中 `lost_pass` 升高，S0 最保守，S2 可能在两者间取折中。若 S2 在所有重试成功场景中没有降低保留率且请求显著少于 S0，则支持“对未知进行一次重验”的设计；若其误接受上升，则应退回更保守策略。该方案不需要 LLM 或 GPU，可直接在回放器上完成。

## 10. 结论

本文针对 RTL 修复候选的选择与回退，实现了范围过滤、完整验证身份复用和最近通过版本保持三个简单但有明确不变式的机制。公开集上它把验证请求从 25 次降到 17 次，在正确保留的组数、误接受和丢失通过结果上均不劣于基线；消融表明两个机制分别贡献 3 次和 5 次节省，且不会跨测试或工具配置复用。该结果只对应离线回放请求数；真实工具时间、教师留出集表现和瞬时工具错误的长期处理仍需要后续验证。

## 参考文献与材料

1. Xu K., Sun J., Hu Y., Fang X., Shan W., Wang X., Jiang Z. *MEIC: Re-thinking RTL Debug Automation using LLMs.* ICCAD 2024. arXiv:2405.06840. https://arxiv.org/abs/2405.06840
2. *RTL-Repair: Fast Symbolic Repair of Hardware Design Code.* ASPLOS 2024（课程第 2 题题目三指定论文；用于说明候选生成与独立验证的分离）。
3. *CorrectBench: Automatic Testbench Generation with Functional Self-Correction using LLMs for HDL Design.* DATE 2025. arXiv:2411.08510（课程第 1 题指定论文；用于说明多候选与验证反馈的证据作用）。
4. 课程资料：`experiments/course_t2/TASK.md`、`README.md`、`replay.py`、`fixtures/records.json`、`teacher_results/summary.json`、`teacher_results/per_group.json`。
5. MEIC 作者 Framework 与 ErrorSet：https://github.com/SEU-ACAL/reproduce-MEIC-ICCAD-24
6. 课程仓库 R3E：https://github.com/ShenShan123/R3E/tree/course
