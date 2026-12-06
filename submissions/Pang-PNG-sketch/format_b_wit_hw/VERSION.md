# 版本与依赖锁定

## 代码来源与版本参考

- 上游项目：<https://github.com/magicYang1573/Wit-HW>
- 上游参考提交（2026-11-29 查询的 `HEAD`）：`0ac47ed716e9a40b30de6a42f0a19a82ef51ed15`
- 本次实验使用的本地工作副本：`Wit-HW-main` 文件快照。该副本来自课程环境中的源码归档，未保留 `.git` 元数据；因此以上提交号作为上游版本参考，而非对本地快照的未经验证的提交断言。
- 未修改 Wit-HW、Tarsel 的定位算法、待测 RTL 或 testbench；本提交仅增加统一运行、统计、清单与证据材料。

## 运行环境

| 项目 | 实际版本 | 说明 |
|---|---:|---|
| 操作系统 | Ubuntu 24.04（WSL） | WSL 环境 |
| Python | 3.12.3 | 满足仓库要求 `>= 3.11` |
| Verilator | 5.030（2024-10-27 rev v5.030） | 满足仓库要求 `>= 5.027` |
| NumPy | 1.26.4+ds-6ubuntu1 | Ubuntu 系统包 |
| SciPy | 1.11.4-6build1 | Ubuntu 系统包 |
| fastdtw | 0.3.4-3build1 | Ubuntu 系统包 |

## 固定实验配置

- 案例数：10（ALU 4、Counter 3、FSM-16 3）
- Wit-HW：`iter=10`
- Tarsel：`delta_F=2`、`delta_f=1`
- 单案例外层超时：180 秒
- 两种方法均接收同一 `bug-info` 配置与该配置指定的初始缺陷触发输入；人工真值只用于离线 Top-K 评价。

完整的批处理参数见 `结果/run_config.txt`。
