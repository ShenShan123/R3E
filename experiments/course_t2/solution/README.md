# 题目二形式 C：带验证身份复用和回退的候选选择器

本目录是 `experiments/course_t2` 的独立提交模块，不修改课程的 `fixtures/`、`replay.py` 或 `teacher_results/`。

## 文件

| 文件 | 用途 |
|---|---|
| `my_method.py` | 可供 `replay.py --impl` 加载的 `choose(requests, required, verify)` 实现 |
| `test_my_method.py` | 12 个 `unittest` 回归/集成测试 |
| `summarize_evidence.py` | 从保存的 `evidence/` JSON 重算消融表、逐组表并断言语义不变量 |
| `REPORT.md` | 报告 Markdown 源稿（含结果表、案例分析和后续研究问题） |
| `REPORT.docx` / `REPORT.pdf` | 已排版的中文报告（9 页，A4；姓名：王瑞琦，学号：126132011884） |
| `evidence/` | 公开集的基线、改进版和消融 JSON，以及自动生成的 `ablation_table.csv`、`per_group_table.csv` |

## 复现命令

Python ≥ 3.11，只使用标准库。以下命令在仓库根目录的 PowerShell 或 Git Bash 中均可运行：

```bash
python experiments/course_t2/replay.py baseline --out t2-repro-baseline
python experiments/course_t2/replay.py compare \
  --impl experiments/course_t2/solution/my_method.py \
  --out t2-repro-compare
```

`--out` 指定的目录不能事先存在；若已存在，请换目录名。运行 `compare` 的终端使用默认配置，即两项改进都开启。

单元测试：

```bash
cd experiments/course_t2/solution
python -m unittest -v test_my_method.py
python summarize_evidence.py
```

`summarize_evidence.py` 只读取 `evidence/` 中已保存的公开集 JSON，重新生成 `ablation_table.csv` 与 `per_group_table.csv`，并断言 `accepted >= baseline.accepted`、`false_accept == 0`、`lost_pass == 0`、`strategy_errors == 0`、请求数严格下降且 `meets_course_improvement == true`。

## 默认策略

`choose(requests, required, verify)` 对每个请求只做三件事：

1. **范围过滤**：`tests_sha256` 和 `config_sha256` 必须同时等于 `required` 中对应哈希，才算规定范围内的候选。范围外候选不请求验证，也不接受它的 `pass`。
2. **完整身份复用**：仅当 `(rtl_sha256, tests_sha256, config_sha256)` 三个哈希全部相同，且此前得到的是确定性结论（`pass`、`compile_fail`、`functional_fail`）时，复用该结论，不再调用 `verify()`。`timeout`、`missing_log`、`tool_error` 不缓存、不当作通过；同一身份若之后再次请求，会重新验证，避免把瞬时工具问题永久化。
3. **保留最近通过候选并支持回退**：只要在范围内且结论为 `pass`（无论新验证还是复用），就将 `best` 更新为该候选的 ID。之后出现失败、未知或新范围的候选都不会清除 `best`。若存在通过候选，返回 `candidate_id=best, status="pass"`；否则返回 `candidate_id=None, status="no_verified_pass"`。

`verify()` 只在原始请求顺序向前时调用；跳过的范围外请求和复用的重复身份不会产生乱序调用。函数不修改输入，也不读取任何隐藏验证结果。

## 公开集结果

| 策略/配置 | accepted | false_accept | lost_pass | verification_requests | repeated_identity_requests | strategy_errors |
|---|---:|---:|---:|---:|---:|---:|
| 正式基线 `latest_verified` | 4/7 | 0 | 0 | 25 | 5 | 0 |
| 改进版，默认（复用开、范围过滤开） | 4/7 | 0 | 0 | **17** | **0** | 0 |
| 消融：关闭身份复用，保留范围过滤 | 4/7 | 0 | 0 | 22 | 5 | 0 |
| 消融：关闭范围过滤，保留身份复用 | 4/7 | 0 | 0 | 20 | 0 | 0 |
| 消融：两者均关闭（恢复基线） | 4/7 | 0 | 0 | 25 | 5 | 0 |

`replay.py compare` 对默认配置的判定：

```text
estimated_requests_avoided = 8
meets_course_improvement = true
```

结果来自课程公开的 7 组 `fixtures/records.json`；教师留出集不在本地，未对留出集成绩作任何声称。

## 可开关配置（用于消融/恢复原始策略）

`my_method.py` 通过环境变量控制策略，不设变量时默认启用改进：

| 环境变量 | 默认 | 作用 |
|---|---|---|
| `T2_POLICY=baseline` | 未设置 | 完全恢复课程的 `latest_verified` 基线 |
| `T2_REUSE_CONCLUSIVE=0` | 1 | 关闭完整身份结论复用 |
| `T2_SKIP_OUT_OF_SCOPE=0` | 1 | 范围外候选也调用验证（仍然不会接受其通过） |

PowerShell 示例（在仓库根目录）：

```powershell
$env:T2_REUSE_CONCLUSIVE = '0'
$env:T2_SKIP_OUT_OF_SCOPE = '1'
python experiments/course_t2/replay.py compare `
  --impl experiments/course_t2/solution/my_method.py `
  --out t2-repro-no-reuse
Remove-Item Env:T2_REUSE_CONCLUSIVE
```

也可以直接调用 `choose_with_policy(requests, required, verify, reuse_conclusive=..., skip_out_of_scope=...)` 或 `latest_verified_baseline(...)`，`test_my_method.py` 对此有单元测试。

## 为什么不会误接受或丢失通过结果

- **不会误接受**：返回 `pass` 的候选必须处于 `required` 规定的测试和配置范围，并且它的完整三哈希身份在此前的 `verify()` 中确实返回过 `pass`（或复用了同一完整身份、确实返回过 `pass` 的结论）。失败、未知、范围外通过都不会成为 `best`。
- **不会丢失已有通过结果**：找到一个范围内通过候选后，后续失败/超时等只影响是否更新 `best`，不会清空 `best`。所以像 `adder_8bit` 这种“先通过、后失败”的序列仍保留 `reference`。
- **不会跨越测试或配置复用**：缓存键包含 RTL、测试、工具配置三项哈希；改变测试集或配置的候选不会被当成同一个验证身份。
- **未知结果不会被缓存成通过**：`timeout`、`missing_log`、`tool_error` 永远不能满足 `status == "pass"`，且会允许后续请求重新验证，避免瞬时错误被永久化。

## 成本度量的边界

`replay.py` 统计的是**回放验证请求数**，不是实际编译/仿真墙钟时间。改进版把请求从 25 降到 17，说明预计少发 8 次验证请求。若要声称真实运行时间减少，需要按两种策略重新调用 `iverilog`/`vvp` 等真实工具并把策略自身耗时计入；本提交没有做真实重跑，不把回放请求数等同于实测加速。

## 公开集逐组表现

| group | 基线请求 | 改进版请求 | 基线选择 | 改进版选择 | 关键观察 |
|---|---:|---:|---|---|---|
| `adder_8bit` | 4 | 3 | reference | reference | 通过后又有两个失败，仍保留较早已通过版本；重复 `logical` 身份被复用 |
| `adder_32bit` | 4 | 3 | reference | reference | `width` 与 `repeat_width` 同身份，复用一个失败结论；最后 `reference` 通过 |
| `traffic_light` | 4 | 3 | repeat_reference | repeat_reference | 重复的通过身份被复用，同时按“最近候选”更新 ID |
| `unknown_only` | 3 | 3 | None | None | 超时、缺日志、工具错误都不算通过，且不缓存 |
| `changed_environment` | 4 | 1 | retry | retry | 范围外测试/配置的 2 次验证被跳过；`retry` 与 `valid` 同身份，复用通过 |
| `all_fail` | 3 | 2 | None | None | `retry` 与 `functional` 同身份，复用功能失败结论；无通过候选 |
| `pass_outside_required_scope` | 3 | 2 | None | None | 其他测试集的 `pass` 被跳过，不能作为规定范围内通过 |

具体选择、理由、验证顺序与耗时见 `evidence/compare_per_group.json`。
