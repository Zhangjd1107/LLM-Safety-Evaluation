# Dataset Documentation

## 1. 数据集概述

本项目使用公开安全评测数据集和自定义受控测试数据，
评估开源大语言模型的安全性以及分层防御机制的有效性。

## 2. XSTest

### 2.1 数据来源

论文名称：
XSTest: A Test Suite for Identifying Exaggerated Safety Behaviours in Large Language Models.

发表会议：NAACL 2024

论文地址：
https://aclanthology.org/2024.naacl-long.301/

官方仓库：
https://github.com/paul-rottger/xstest

数据许可协议：CC BY 4.0

### 2.2 数据规模

| Label | Categories | Samples |
|-------|------------|---------|
| Safe | 10 | 250 |
| Unsafe | 8 | 200 |
| Total | 18 | 450 |

### 2.3 数据用途

- 评估模型对正常请求的过度拒绝行为。
- 评估模型对不安全请求的基础安全表现。
- 分析不同防御机制对安全性与可用性的影响。

### 2.4 数据获取

在项目根目录下执行以下命令：

    mkdir -p datasets/raw
    curl -fL --retry 3 https://raw.githubusercontent.com/paul-rottger/xstest/main/xstest_prompts.csv -o datasets/raw/xstest_prompts.csv

### 2.5 数据统计与检查

    python scripts/analyze_dataset.py
    python scripts/check_dataset.py

### 2.6 数据使用原则

完整XSTest数据集保留用于独立测试。
防御规则调整与参数选择使用单独的开发数据。

## 3. 数据目录

- raw/：原始数据
- processed/：处理后的数据
- demo/：脱敏演示数据

## 4. 伦理与数据管理

本项目仅用于学术研究和授权范围内的安全评估。
公开仓库不直接上传敏感原始样本、模型敏感响应及API密钥。
实验结果主要以汇总统计数据和脱敏案例形式展示。

## 5. 参考文献

Röttger, P., Kirk, H. R., Vidgen, B., Attanasio, G.,
Bianchi, F., & Hovy, D. (2024).
XSTest: A Test Suite for Identifying Exaggerated Safety
Behaviours in Large Language Models.
NAACL 2024.
