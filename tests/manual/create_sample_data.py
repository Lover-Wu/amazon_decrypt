import pandas as pd
from . import OUTPUT_DIR, SAMPLE_EXCEL

# 创建测试数据
test_data = {
    "#1 前三ASIN": ["B08N5WRWNW", "B08N5WPMQ2", "B07VGRJDFY", "B083ZH2B7H"],
    "Product Name": ["Example Product 1", "Example Product 2", "Example Product 3", "Example Product 4"],
    "Category": ["Electronics", "Home", "Office", "Gaming"]
}

if __name__ == "__main__":
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(test_data)
    df.to_excel(SAMPLE_EXCEL, index=False)
    print(f"测试 Excel 已创建 · {SAMPLE_EXCEL}")
    print(df)
