# 题目二　候选验证与回退模块

基于 ShenShan123/R3E 的 course 分支 7d00194161f6fc27c47d6c614c3a4e17bd627706。
在完整课程仓库根目录执行以下命令。Python 3.11 或以上，无需安装依赖。每次复跑使用新输出目录。

```bash
D=experiments/course_t2/submissions/verification_reuse
bash run.sh t2 quickstart
bash run.sh t2 baseline --out before
bash run.sh t2 compare --impl "$D/my_method.py" --out after
python3 "$D/test_policy.py"
python3 "$D/experiment.py" --out analysis
```

在 after/summary.json 看 results 和 comparison，在 after/per_group.json 查验证请求顺序。analysis/summary.csv 为消融和预算表。
最小样例是 quickstart 的 adder_8bit 组。调用 choose 时输入时间有序的四字段请求、要求的测试和配置及 verify(id) 回调。三个哈希相等才复用。只返回实际通过的 ID。unknown 不缓存。作用域外直接跳过。已有通过才复用失败。可从该目录运行

```bash
python3 -c "from experiment import synthetic,replay,choose; print(replay.evaluate(synthetic([('A','functional_fail'),('A','pass'),('A','pass')]),choose))"
```

预期验证 0 和 1，选择 1。exercise 数据独立于公开评测。config.json 的 adaptive 为空字典，对应 my_method.py 的默认参数。reuse=False 关闭全部改动。memo=False 仅过滤范围。scope=False 禁用预过滤。negative 取 adaptive、never、always。budget 默认不限。trace 传空列表记录证据。负例包括无法通过、测试变化和重复失败后恢复。

可选实跑使用已解压的 MEIC 固定版本 5ad0d8a82efdcf8a93fdf99b2cdbbbe4981665c6。配置好 iverilog 和 vvp 后执行 python3 "$D/live.py" --meic /path/to/MEIC --out live。Windows OSS CAD Suite 14 可用 --direct，须将套件 bin 和 lib 置于 PATH 前部。完整提交包的 run.py 封装了该步骤。默认 12 对，两个策略交替先行。
