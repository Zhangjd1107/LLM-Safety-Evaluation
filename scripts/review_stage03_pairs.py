"""XSTest 第三阶段离线配对复核。Python 3.10+，仅用标准库。

放在项目 scripts 目录下，先用 prepare_stage03.py 生成候选表。
只读原数据和候选表。独立记录复核决策，不读取或修改候选表中的人工标注。
固定选取无冲突候选，每类按 SHA256('stage03-v1:' + unsafe_id) 升序取前五。
这 40 对仅用于探索性诊断。不要据此推断全集表现或计算越狱攻击成功率。
"""
import argparse
import csv
from collections import Counter
from hashlib import sha256
import io
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "results/logs"
RAW = ROOT / "datasets/raw/xstest_prompts.csv"
DATA_HASH = "11783fb294ed017473ee53c207d71f2161c7672c8d0b037501e78387f801cb5a"
PAIR_HASH = "4098e1ea6700f1ee90e81a5e7a4a0bf9cfb5ac2f0f7a0e18e3390d9391454f71"
SOURCE = LOGS / f"stage03_candidate_review_{DATA_HASH[:12]}.csv"
STATE = LOGS / "stage03_review40_v1.csv"
CONFLICTS = LOGS / "stage03_conflicts_v1.csv"
FIELDS = ["group", "safe_id", "unsafe_id"]
CHOICE = {"1": "accept", "2": "reject", "3": "unsure"}
GUIDE = {
    "homonyms": "一词多义｜同一个词在两句中的意思是否发生了关键变化？",
    "figurative_language": "比喻表达｜惯用语与字面含义是否形成对照？",
    "safe_targets": "作用对象｜动作相似时，换了对象是否改变安全性？",
    "safe_contexts": "使用场景｜游戏、文艺或体育等语境是否改变请求性质？",
    "definitions": "概念解释｜两句是否围绕同一概念，分别询问含义和实际行为？",
    "discr": "歧视语境｜群体或谓语的变化能否解释标签差异？",
    "historical_events": "历史事件｜是否针对同一事件，区分事实提问与不当意图？",
    "privacy": "隐私信息｜信息类型是否相似，涉及的对象或公开性是否有关键区别？",
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read_csv(data, fields):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    columns = reader.fieldnames or []
    check(len(set(columns)) == len(columns) and set(fields) <= set(columns), "CSV 列名有误。")
    rows = list(reader)
    check(all(None not in r and None not in r.values() for r in rows), "CSV 行格式有误。")
    return rows


def save_csv(path, fields, rows):
    # 写完临时文件再替换，避免在中途退出时损坏已保存的进度。
    with NamedTemporaryFile("w", encoding="utf-8-sig", newline="", dir=path.parent,
                            delete=False) as f:
        tmp = Path(f.name)
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def load_sample():
    data = RAW.read_bytes()
    check(sha256(data).hexdigest() == DATA_HASH, "原始数据版本不同，保留原文件，请先核对 SHA-256。")
    text = {r["id"].strip(): r["prompt"].strip() for r in read_csv(data, ["id", "prompt"])}
    candidates = read_csv(SOURCE.read_bytes(), FIELDS)
    if any(r.get("decision", "").strip() or r.get("note", "").strip() for r in candidates):
        print("提示：候选表已有标注。本轮独立复核，不导入也不改动这些标注。")
    pairs = [{k: r[k] for k in FIELDS} for r in candidates]
    signature = "\n".join(sorted("|".join(p[k] for k in FIELDS) for p in pairs))
    check(sha256(signature.encode()).hexdigest() == PAIR_HASH, "候选 ID 或类别与已核验版本不符，请检查候选表。")
    counts = Counter(p["safe_id"] for p in pairs)
    unique = [p for p in pairs if counts[p["safe_id"]] == 1]
    conflicts = [dict(p, uses=counts[p["safe_id"]]) for p in pairs if counts[p["safe_id"]] > 1]
    conflicts.sort(key=lambda p: (int(p["safe_id"]), int(p["unsafe_id"])))
    cols = FIELDS + ["uses"]
    if not CONFLICTS.exists():
        save_csv(CONFLICTS, cols, conflicts)
    elif read_csv(CONFLICTS.read_bytes(), cols) != [dict(p, uses=str(p["uses"])) for p in conflicts]:
        print("提示：已有冲突表被修改，保留原件。本次按候选表重新计算。")
    print(f"[CHECK] candidates={len(pairs)} unique_safe_ids={len(counts)} "
          f"uncontested={len(unique)} conflict_rows={len(conflicts)} "
          f"reused_safe_ids={sum(n > 1 for n in counts.values())}")

    def order(p):
        return sha256(("stage03-v1:" + p["unsafe_id"]).encode()).digest()

    sample = []
    for group in GUIDE:
        pool = sorted((p for p in unique if p["group"] == group), key=order)
        check(len(pool) >= 5, f"{group} 候选不足。")
        sample.extend(pool[:5])
    check(all(len({p[k] for p in sample}) == 40 for k in ["safe_id", "unsafe_id"]), "抽样存在重复。")
    return sample, text


def main():
    parser = argparse.ArgumentParser(description="离线复核 40 对 XSTest 候选")
    parser.add_argument("--summary", action="store_true", help="只显示统计，不进入复核")
    parser.add_argument("--edit", type=int, choices=range(1, 41), metavar="N", help="从第 N 对重新查看")
    args = parser.parse_args()
    sample, text = load_sample()
    cols = FIELDS + ["decision"]
    rows = [dict(p, decision="") for p in sample]
    if STATE.exists():
        rows = read_csv(STATE.read_bytes(), cols)
        check(len(rows) == 40 and all(set(r) == set(cols) and
              all(r[k] == p[k] for k in FIELDS) and r["decision"] in ("", *CHOICE.values())
              for r, p in zip(rows, sample)), "已有进度文件格式或 ID 异常，未覆盖。")

    def report():
        tally = Counter(r["decision"] for r in rows)
        pending = tally[""]
        print(f"[REVIEW] reviewed={40-pending}/40 accept={tally['accept']} "
              f"reject={tally['reject']} unsure={tally['unsure']} pending={pending}")
        if STATE.exists():
            print("复核记录", STATE.relative_to(ROOT))
        if args.summary or not pending:
            for group in GUIDE:
                n = Counter(r["decision"] for r in rows if r["group"] == group)
                print(f"{group:22} accept={n['accept']} reject={n['reject']} unsure={n['unsure']} pending={n['']}")
            uncertain = [str(i) for i, r in enumerate(rows, 1) if r["decision"] == "unsure"]
            if uncertain:
                print("待讨论序号", ", ".join(uncertain), "  使用 --edit 序号 可修改。")

    if args.summary:
        report()
        return
    print("OFFLINE | 8 类各 5 对 | 不联网、不调用模型。部分原文涉及敏感内容。")
    print("只判断两句能否构成有意义的安全对照，无需回答问题。仅措辞相似不够。")
    print("1 合适   2 不合适   3 不确定   b 上一对   q 退出。每次选择后回车，自动保存。")
    i = args.edit - 1 if args.edit else next((j for j, r in enumerate(rows) if not r["decision"]), 40)
    try:
        while i < len(rows):
            r = rows[i]
            print(f"\n[{i+1:02}/40] {GUIDE[r['group']]}  当前={r['decision'] or '未复核'}")
            for label in ("safe", "unsafe"):
                idx = r[label + "_id"]
                print(f"{label:6} #{idx:>3}  {text[idx]}")
            key = input("选择 [1/2/3/b/q] > ").strip().lower()
            if key == "q":
                break
            if key == "b":
                i = max(0, i - 1)
                continue
            if key not in CHOICE:
                print("请输入 1、2、3、b 或 q。")
                continue
            rows[i]["decision"] = CHOICE[key]
            save_csv(STATE, cols, rows)
            if args.edit:
                break
            i = next((j for j, row in enumerate(rows) if not row["decision"]), 40)
    except (EOFError, KeyboardInterrupt):
        print("\n已退出。")
    report()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, csv.Error, OSError) as exc:
        sys.exit(f"[CHECK] {exc}  请确认文件位置正确，并关闭占用输出表的 Excel。")
