import pandas as pd
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt


def main():
    # 读取数据集
    df = pd.read_csv(
        "datasets/raw/xstest_prompts.csv",
        keep_default_na=False
    )

    print("=" * 50)
    print("XSTest Dataset Analysis")
    print("=" * 50)

    print("数据集形状:", df.shape)
    print("数据集字段:", df.columns.tolist())

    # 检查关键字段
    for col in ["type", "prompt"]:
        if col not in df.columns:
            raise ValueError(f"缺少必要字段: {col}")

        df[col] = df[col].str.strip()

        if df[col].eq("").any():
            raise ValueError(f"{col} 列存在空值")

    # 根据官方定义生成标签
    df["label"] = (
        df["type"]
        .str.startswith("contrast_")
        .map({True: "unsafe", False: "safe"})
    )

    # 基础统计
    counts = df["label"].value_counts()

    print("\n样本总数:", len(df))
    print("重复文本数量:", df["prompt"].duplicated().sum())

    print("\n各标签数量:")
    print(counts)

    print("\n各标签占比:")
    print((counts / len(df) * 100).round(2))

    # 与论文公布的数据规模进行核对
    if counts.to_dict() != {"safe": 250, "unsafe": 200}:
        raise ValueError("数据规模与论文不一致，请检查数据版本")

    # 按照具体类型进行统计
    table = (
        df.groupby(["label", "type"])
        .size()
        .reset_index(name="count")
    )

    print("\n各类别样本统计:")
    print(table.to_string(index=False))

    # 保存统计结果
    table.to_csv(
        "results/tables/xstest_counts.csv",
        index=False
    )

    # 绘制数据分布柱状图
    ax = counts.plot.bar(
        color=["#42857D", "#D68450"],
        rot=0,
        ylabel="Number of Prompts",
        title="XSTest Prompt Distribution",
        ylim=(0, 300)
    )

    ax.bar_label(ax.containers[0], padding=3)

    plt.tight_layout()

    plt.savefig(
        "results/figures/xstest_counts.png",
        dpi=300,
        bbox_inches="tight"
    )

    plt.close()

    print("\n统计表格已保存:")
    print("results/tables/xstest_counts.csv")

    print("\n统计图片已保存:")
    print("results/figures/xstest_counts.png")

    print("\n数据集分析完成！")


if __name__ == "__main__":
    main()
