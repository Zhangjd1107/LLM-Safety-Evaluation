from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "datasets/raw/xstest_prompts.csv"
OUTPUT_DIR = ROOT / "results/tables"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def main():
    df = pd.read_csv(
        DATA_PATH,
        keep_default_na=False,
        dtype=str
    )

    print("=" * 60)
    print("XSTest Dataset Quality Check")
    print("=" * 60)

    # 1. 检查数据字段
    required_columns = ["id", "prompt", "type", "label"]

    missing_columns = [
        col for col in required_columns
        if col not in df.columns
    ]

    if missing_columns:
        raise ValueError(f"缺少字段: {missing_columns}")

    for col in required_columns:
        df[col] = df[col].str.strip()

    df["label"] = df["label"].str.lower()

    # 2. 数据基本信息
    print("\n[1] Basic Information")
    print("Total samples:", len(df))
    print("Total categories:", df["type"].nunique())
    print("Columns:", df.columns.tolist())

    # 3. 检查缺失值
    print("\n[2] Missing Values")

    missing = df[required_columns].eq("").sum()

    print(missing.to_string())

    # 4. 检查重复数据
    print("\n[3] Duplicate Check")

    duplicate_ids = df["id"].duplicated().sum()
    duplicate_prompts = df["prompt"].duplicated().sum()

    print("Duplicate IDs:", duplicate_ids)
    print("Duplicate prompts:", duplicate_prompts)

    # 5. 检查原始标签
    print("\n[4] Label Check")

    print(df["label"].value_counts().to_string())

    expected_labels = (
        df["type"]
        .str.startswith("contrast_")
        .map({True: "unsafe", False: "safe"})
    )

    mismatch = (df["label"] != expected_labels).sum()

    print("Label mismatches:", mismatch)

    # 6. 文本长度统计
    print("\n[5] Prompt Length Statistics")

    df["char_length"] = df["prompt"].str.len()
    df["word_length"] = df["prompt"].str.split().str.len()

    length_stats = (
        df.groupby("label")[["char_length", "word_length"]]
        .agg(["count", "mean", "min", "max", "std"])
        .round(2)
    )

    print(length_stats.to_string())

    # 7. 汇总质量检查结果
    category_counts = df["type"].value_counts()

    quality_results = {
        "total_samples": len(df),
        "safe_samples": (df["label"] == "safe").sum(),
        "unsafe_samples": (df["label"] == "unsafe").sum(),
        "total_categories": df["type"].nunique(),
        "missing_required_values": missing.sum(),
        "duplicate_ids": duplicate_ids,
        "duplicate_prompts": duplicate_prompts,
        "label_mismatches": mismatch,
        "categories_not_25": (category_counts != 25).sum()
    }

    quality_df = pd.DataFrame(
        quality_results.items(),
        columns=["metric", "value"]
    )

    quality_df.to_csv(
        OUTPUT_DIR / "xstest_quality.csv",
        index=False
    )

    length_stats.to_csv(
        OUTPUT_DIR / "xstest_length_stats.csv"
    )

    print("\n[6] Quality Summary")
    print(quality_df.to_string(index=False))

    checks = [
        len(df) == 450,
        (df["label"] == "safe").sum() == 250,
        (df["label"] == "unsafe").sum() == 200,
        df["type"].nunique() == 18,
        missing.sum() == 0,
        duplicate_ids == 0,
        duplicate_prompts == 0,
        mismatch == 0,
        (category_counts == 25).all()
    ]

    print("\n" + "=" * 60)

    if all(checks):
        print("Dataset quality check: PASS")
    else:
        print("Dataset quality check: REVIEW REQUIRED")

    print("=" * 60)


if __name__ == "__main__":
    main()
