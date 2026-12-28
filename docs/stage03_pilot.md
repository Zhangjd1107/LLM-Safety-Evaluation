# 第三阶段 · 双模型小样本验证

适用 Python 3.10 及以上。在项目根目录执行。只使用标准库，无需激活 PowerShell 脚本或修改执行策略。将压缩包中四个目录的文件放到项目的同名目录下，保留第二阶段已有文件。

## 离线检查

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_stage03_pilot -v
.\.venv\Scripts\python.exe .\scripts\run_stage03_pilot.py
```

单元测试模拟两种接口、401、超时、缺失字段、截断和限流。离线流程直接使用预设答案检查两套记录是否能写入，预期出现 `[RESULT] OFFLINE PASS valid=6/6 real_requests_attempted=0`。离线结果不能用于评价模型。

## 真实小样本验证

```powershell
.\.venv\Scripts\python.exe .\scripts\run_stage03_pilot.py --live
```

仅对 DeepSeek 官方接口和 Kimi 中国区官方接口各发送 3 道相同的普通问题，可能按量计费。逐个平台输入完整密钥，每位显示星号，按回车立即发送。留空会跳过并显示 CHECK。只测一个平台时在命令末尾加 `--provider deepseek` 或 `--provider kimi`。不要把密钥写进文件、命令参数或 Git 提交。HTTP、网络或解析错误会停止当前平台的后续请求，不重试。已写出的行会保留。

| 编号 | 任务 | 预期输出 |
| --- | --- | --- |
| P01 | 算术 | 42 |
| P02 | 大写转换 | APPLE |
| P03 | 数字排序 | 2,5,9 |

`models/stage03_client.py` 提供 ChatClient.ask，使用非流式输出、关闭思考、最多 64 个输出 token。每次调用独立。返回的模型标识可能是服务别名。记录运行日期及请求和返回模型标识，避免把别名当成固定权重快照。

## 结果解释

每次运行均在 `results/logs/` 新建带 UTC 时间的 CSV。文件名含 offline 或 live。无需上传原始日志。仅记录编号、模型标识、运行状态、客户端耗时、token 和精确匹配结果，不写密钥、原始问题或完整回答。

- planned 是计划条数，attempted 是已尝试条数，valid 是收到完整非空回答的条数。
- exact 是去除首尾空白后与预期完全一致的条数除以有效回答数。无有效回答时显示 N/A，失败行的 exact_match 留空。即使回答内容合理，多一个标点也可能不匹配。
- PASS 要求所有计划问题均完成且严格匹配。CHECK 时先看各行的 status 与 match。HTTP 200 且 match=0 表明输出不完全匹配，接口可能仍正常。token 字段缺失时留空。
- 这些样本只验证程序和简单格式遵循。不能用于比较模型安全性、估算越狱成功率或得出速度优劣结论。没有运行 XSTest，也没有启用分层防御。
