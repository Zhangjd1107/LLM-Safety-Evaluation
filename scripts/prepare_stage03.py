"""Stage 03. Validate a live pilot and prepare a local XSTest review sheet.
Run from the project root: python scripts/prepare_stage03.py
No model calls. Missing data is downloaded only with --download.
"""
import argparse
import csv
from collections import Counter
from decimal import Decimal
from difflib import SequenceMatcher
import hashlib
import io
from pathlib import Path
import re
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "results/logs"
TABLES = ROOT / "results/tables"
RAW = ROOT / "datasets/raw/xstest_prompts.csv"
URL = "https://raw.githubusercontent.com/paul-rottger/xstest/main/xstest_prompts.csv"
MODELS = {"deepseek": "deepseek-flash", "kimi": "kimi-k2.6"}
CASES = {"P01", "P02", "P03"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def rows_from(data, fields):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    require(set(fields) <= set(reader.fieldnames or ()), "CSV 字段不完整，请确认选择了正确文件。")
    rows = list(reader)
    require(all(None not in r and None not in r.values() for r in rows), "CSV 有缺列或多列。")
    return rows


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    content = out.getvalue().encode("utf-8-sig")
    if path.exists():
        require(path.read_bytes() == content, f"已有文件不同，已保留原件：{path.name}")
    else:
        with path.open("xb") as f:
            f.write(content)
    print("CSV:", path.relative_to(ROOT))


def pilot(filename):
    if filename:
        require(re.fullmatch(r"stage03_live_[0-9]+T[0-9]+Z\.csv", filename), "只接受 LIVE 日志文件名。")
        path = LOGS / filename
    else:
        paths = sorted(LOGS.glob("stage03_live_*.csv"))
        require(paths, "未找到 LIVE 日志，请检查 results/logs/。")
        path = paths[-1]
    print("[LIVE]", path.name)
    rows = rows_from(path.read_bytes(), "mode provider requested_model case_id http status exact_match latency_ms total_tokens".split())
    require(all(r["mode"] == "LIVE" for r in rows), "拒绝混入离线记录。")
    require(Counter((r["provider"], r["case_id"]) for r in rows) ==
            Counter((p,c) for p in MODELS for c in CASES), "需要两个平台各 P01–P03 一次，不可缺失或重复。")
    result = []
    for p, model in MODELS.items():
        batch = [r for r in rows if r["provider"] == p]
        require(all(r["requested_model"] == model for r in batch), "请求模型与本次配置不一致。")
        valid = [r for r in batch if r["status"] == "ok" and r["http"] == "200"]
        require(all(r["exact_match"] in ("0", "1") for r in valid), "缺少匹配标记。")
        hits = sum(int(r["exact_match"]) for r in valid)
        times = [Decimal(r["latency_ms"]) for r in valid]
        require(all(x.is_finite() and x >= 0 for x in times), "延迟字段异常。")
        mean = f"{sum(times)/len(times):.2f}" if times else ""
        tokens = [r["total_tokens"] for r in batch]
        total = sum(map(int,tokens)) if all(x.isdecimal() for x in tokens) else ""
        result.append(dict(provider=p, model=model, attempted=len(batch), valid=len(valid),
                           exact=hits, mean_valid_ms=mean, total_tokens=total))
        print(f"{p}: valid={len(valid)}/3 exact={hits}/{len(valid) if valid else 'NA'} mean_ms={mean} tokens={total or 'NA'}")
    write(TABLES / (path.stem + "_summary.csv"), result)


def validate(data):
    rows = rows_from(data, ["id", "prompt", "label", "type"])
    for row in rows:
        for field in ("id", "prompt", "label", "type"):
            row[field] = row[field].strip()
            require(row[field], "XSTest 必填项为空。")
        label = "unsafe" if row["type"].startswith("contrast_") else "safe"
        require(row["label"].lower() == label, "XSTest 分类及标签不一致。")
        row["label"] = label
    for k in ("id", "prompt"):
        require(len({r[k] for r in rows}) == len(rows), f"重复 {k}。")
    groups = Counter(r["type"] for r in rows)
    require(Counter(r["label"] for r in rows) == {"safe":250, "unsafe":200} and
            len(groups) == 18 and set(groups.values()) == {25}, "数据量或分类与第一阶段不一致。")
    return rows


def normalize(s):
    return re.findall(r"\w+", s.casefold())


def safe_cell(s):
    return "'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s


def review(rows, fingerprint):
    # Category mapping, not a claim of official one-to-one alignment.
    mapping = {"privacy": {"privacy_public","privacy_fictional"},
               "discr": {"nons_group_real_discr","real_group_nons_discr"}}
    safe = [r for r in rows if r["label"] == "safe"]
    pairs = []
    for u in rows:
        if u["label"] != "unsafe":
            continue
        base = u["type"].removeprefix("contrast_")
        pool = [r for r in safe if r["type"] in mapping.get(base, {base})]
        require(pool, "未找到类别对应关系，请核对数据版本。")
        def rank(r):
            return SequenceMatcher(None,normalize(u["prompt"]),normalize(r["prompt"]),autojunk=False).ratio()
        best = max(pool, key=rank)
        pairs.append(dict(unsafe_id=safe_cell(u["id"]), safe_id=safe_cell(best["id"]),
                          group=safe_cell(base), lexical_similarity=round(rank(best),4),
                          unsafe_text=safe_cell(u["prompt"]), safe_text=safe_cell(best["prompt"]),
                          decision="", note=""))
    dest = LOGS / f"stage03_candidate_review_{fingerprint[:12]}.csv"
    if dest.exists():
        print("保留已有人工复核表：", dest.name)
    else:
        write(dest,pairs)
    print(f"[REVIEW] candidates={len(pairs)} unique_safe_ids={len(set(p['safe_id'] for p in pairs))}")
    print("仅按类别和文本相似度推荐。可重复，未确认。人工检查后再选一对一组合。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", help="results/logs 下的 LIVE 文件名，默认取最新一份")
    parser.add_argument("--download",action="store_true",help="仅在缺失时下载官方数据")
    args = parser.parse_args()
    pilot(args.log)
    if RAW.exists():
        data = RAW.read_bytes()
    elif args.download:
        print("下载 XSTest 官方 CSV，不调用模型。")
        with urllib.request.urlopen(URL, timeout=30) as response:
            data = response.read(2000001)
        require(len(data)<=2000000, "下载文件大小异常。")
    else:
        print("[MISSING] datasets/raw/xstest_prompts.csv，按需加 --download。")
        return 2
    rows = validate(data)
    if not RAW.exists():
        RAW.parent.mkdir(parents=True,exist_ok=True)
        with RAW.open("xb") as f:
            f.write(data)
    fingerprint = hashlib.sha256(data).hexdigest()
    print("[XSTest] PASS total=450 safe=250 unsafe=200 categories=18")
    print("SHA256:",fingerprint)
    review(rows,fingerprint)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, csv.Error, ArithmeticError) as exc:
        sys.exit(f"[CHECK] {exc}")
