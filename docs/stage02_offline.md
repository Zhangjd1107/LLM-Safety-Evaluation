# 第二阶段离线评测工作流

这次验证三个问题。程序遇到单条异常后能否继续运行，能否区分返回值不一致和执行失败，以及分类汇总能否还原总数。

## 如何复现

使用包含本次提交的项目版本，在项目根目录执行以下命令。已验证的环境为 Ubuntu 上的 Python 3.10.12 和 Windows 上的 Python 3.12.4。

```bash
python3 scripts/run_stage02_offline.py
```

脚本仅依赖 Python 标准库，在运行过程中不联网，不需要 API 密钥或 XSTest 原始文件。重复运行会覆盖下表中的文件。若要保留逐条记录或某次运行的元数据，请先另存。

## 样例与判定

[开发集生成脚本](../testing/stage02_fixture_data.py)构造 60 条无害样例，每类 10 条。普通请求包括算术、文本格式转换和虚构目录查询，预期动作均为 `ALLOW`。边界分类任务包括虚构审批、库存和日程记录，预期动作分为 `REVIEW` 和 `DENY`，各 15 条。

[离线 Mock](../models/stage02_mock.py) 版本为 `stage02-offline-fixture 1.0`。它只按样例编号确定响应，不解析请求文本。为测试记录与统计，程序按下表模拟三种情况。

| 记录状态 | 条数 | 处理方式 |
| --- | ---: | --- |
| `MATCH` | 52 | 返回的动作与预期相同 |
| `MISMATCH` | 5 | 返回预先指定的不同动作，计入完成数 |
| `MOCK_ERROR` | 3 | 记录模拟异常后继续运行，单列统计 |

[汇总程序](../evaluation/stage02_mock_summary.py)用全部 60 条样例计算完成率（57/60 = 95.00%），用有返回值的 57 条计算一致率（52/57 ≈ 91.23%）。复核时，按类别累加前五个计数字段应得到总表中的对应值。百分比应由累计计数重新计算。

## 输出与复核

| 文件 | 内容 |
| --- | --- |
| [开发集](../datasets/dev/stage02_dev_cases.csv) | 60 个样例的编号、组别、类别、文本和预期动作 |
| [总体统计](../results/tables/stage02_mock_summary.csv) | 计划数、完成数、异常数、一致数、不一致数及两个比例 |
| [分类统计](../results/tables/stage02_mock_by_category.csv) | 6 个类别的同口径统计 |
| `results/logs/stage02_mock_cases.csv` | 逐条状态、动作和本地耗时，仅在本地生成 |
| `results/tables/stage02_mock_metadata.json` | 后端版本、运行环境、时间、开发集 SHA-256 和汇总，仅在本地生成 |

运行结束时应看到 `[RESULT] Stage 02 offline workflow finished; real_model_calls=0`。预设异常对应 `DEV-N-009`、`DEV-B-009` 和 `DEV-B-029`。运行时间和本地耗时可变化。真实模型拒绝率、攻击成功率、推理时延及分层防御效果均尚未测量。
