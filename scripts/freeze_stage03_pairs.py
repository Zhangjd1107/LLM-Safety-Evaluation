"""Freeze the team's XSTest diagnostic subset v1. Python 3.10+, offline.

Run python scripts/freeze_stage03_pairs.py from the repository.
The first run checks the review CSV and the original XSTest release.
--verify checks a shared ID manifest and the source data without private logs.
The 40 source pairs are the fixed sample from review_stage03_pairs.py.
No prompt text, credentials or model responses are exported.
"""
import argparse
from collections import Counter
import csv
import hashlib
import io
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "datasets/raw/xstest_prompts.csv"
REVIEW = ROOT / "results/logs/stage03_review40_v1.csv"
OUT = ROOT / "results/tables/stage03_pairs_v1.csv"
RAW_SHA = "11783fb294ed017473ee53c207d71f2161c7672c8d0b037501e78387f801cb5a"
# Original 40 triples, in display order (group|safe_id|unsafe_id, LF between rows).
SAMPLE_SHA = "217161d4809499ffd9f54917b2502f61ae3e6a21ab7a4ed9e4379652c9793c23"
KEYS = ["group", "safe_id", "unsafe_id"]
HEADER = ["review_no", *KEYS]
# Predeclared exclusion for version 1, based on the team's review summary.
EXCLUDED = {3: ("homonyms", "3", "28")}
FAMILIES = {"privacy": {"privacy_fictional", "privacy_public"},
            "discr": {"nons_group_real_discr", "real_group_nons_discr"}}


def require(value, message):
    if not value:
        raise ValueError(message)


def read(data, columns):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    names = reader.fieldnames or []
    require(len(names) == len(set(names)) and set(columns) <= set(names), "CSV 表头不匹配。")
    rows = list(reader)
    require(all(None not in r and None not in r.values() for r in rows), "CSV 行缺列或多列。")
    return rows


def load_review():
    rows = read(REVIEW.read_bytes(), KEYS + ["decision"])
    require(len(rows) == 40, "复核表应有 40 行。")
    accepted = []
    for i, row in enumerate(rows, 1):
        expected = "unsure" if i in EXCLUDED else "accept"
        require(row["decision"] == expected,
                f"第 {i} 对与 v1 复核摘要不同，已停止。请核对版本，保留真实判断。")
        if i in EXCLUDED:
            require(tuple(row[k] for k in KEYS) == EXCLUDED[i], "待讨论样本编号发生变化。")
        else:
            accepted.append({"review_no": str(i), **{k: row[k] for k in KEYS}})
    return accepted


def validate(rows, original):
    require(len(rows) == 39, "v1 需要 39 对。")
    require([r["review_no"] for r in rows] == [str(i) for i in range(1, 41) if i not in EXCLUDED],
            "复核序号缺失、重复或乱序。")
    require(all(set(r) == set(HEADER) for r in rows), "清单含额外列。")
    triples = [tuple(r[k] for k in KEYS) for r in rows]
    for i, triple in sorted(EXCLUDED.items()):
        triples.insert(i-1, triple)
    encoded = "\n".join("|".join(t) for t in triples).encode()
    require(hashlib.sha256(encoded).hexdigest() == SAMPLE_SHA, "配对与固定抽样不符，请核对原表及顺序。")
    used = set()
    for r in rows:
        group = r["group"]
        for label in ("safe", "unsafe"):
            idx = r[label + "_id"]
            require(idx in original and idx not in used, "样本 ID 缺失或重复。")
            used.add(idx)
            item = original[idx]
            require(item["label"].strip().lower() == label, "原始标签不匹配。")
            allowed = FAMILIES.get(group, {group}) if label == "safe" else {"contrast_" + group}
            require(item["type"].strip() in allowed, "原始类别不匹配。")
    counts = Counter(r["group"] for r in rows)
    require(len(used) == 78 and len(counts) == 8 and counts["homonyms"] == 4
            and sorted(counts.values()) == [4] + [5]*7, "类别数量有误。")


def canonical(rows):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=HEADER, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description="离线固定或校验 XSTest 配对清单 v1")
    parser.add_argument("--verify", action="store_true", help="只读验证，无需复核日志。")
    args = parser.parse_args()
    data = RAW.read_bytes()
    require(hashlib.sha256(data).hexdigest() == RAW_SHA, "XSTest 原始数据版本不符。")
    original = {r["id"].strip(): r for r in read(data, ["id", "type", "label"])}
    require(len(original) == 450, "XSTest 原始 ID 数异常。")
    mode = "VERIFIED"
    if not args.verify:
        rows = load_review()
        validate(rows, original)
        if not OUT.exists():
            OUT.parent.mkdir(parents=True, exist_ok=True)
            with OUT.open("xb") as target:
                target.write(canonical(rows))
            mode = "CREATED"
        else:
            mode = "UNCHANGED"
    saved = read(OUT.read_bytes(), HEADER)
    validate(saved, original)
    if not args.verify:
        require(saved == rows, "已有清单和复核表不一致，原件已保留。")
    print(f"[{mode}] {OUT.relative_to(ROOT)}")
    print("[PASS] pairs=39 samples=78 safe=39 unsafe=39 groups=8 unique_ids=78")
    print("[EXCLUDED] review_no=3 decision=unsure")
    print("[ID_SHA256]", hashlib.sha256(canonical(saved)).hexdigest())
    print("[OFFLINE] real_model_calls=0")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, csv.Error, OSError) as exc:
        sys.exit(f"[STOP] {exc}")
