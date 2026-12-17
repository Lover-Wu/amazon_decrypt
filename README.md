# 亚马逊竞品分析

从 Amazon 美国站按搜索结果顺序收集最多 10 个不同的 ASIN，读取标题、价格、五点描述和可提取的商品属性，生成中文 Markdown 报告及同名 JSON 原始数据。

## 运行

在仓库根目录执行。需要 Python 和本机 Google Chrome。建议在 Python 虚拟环境中安装依赖。

    python -m pip install -r requirements.txt
    python -m amazon_competitor "computer desk"

默认搜索最多 3 页，报告写入 reports 目录。使用 --output-dir 指定输出位置，使用 --max-pages 调整搜索页数。采集默认使用 Google Chrome。Chrome 安装在自定义目录时，可通过 --browser-path 指定可执行文件。使用 --headed 可查看采集窗口。

旧命令 python InfoCrawler-main/competitor_report.py 仍可使用。

采集请求使用美国英语。报告包括采集状态、详情页标题的 2 至 4 词词组覆盖数，以及按 ASIN 展示的五点描述原文。默认用本地英文同义词规则归并卖点。每项按不同 ASIN 计数，列出最多两件代表商品及对应原文。共性卖点至少覆盖一半有可用证据的商品，且至少涉及两个 ASIN。JSON 保留采集原始数据。

遇到 Amazon 登录或验证页面时，本次采集停止，报告保留已收集的数据，并标记受影响的记录。

## 使用自己的模型

将 config/.env.example 复制为同目录的 .env（文件已存在时直接编辑），填写三个值。命令行环境中同名的变量可覆盖文件值。

    LLM_BASE_URL=你的 OpenAI 兼容 API 基础地址
    LLM_API_KEY=你的 API 密钥
    LLM_MODEL=你的模型 ID

基础地址按你的提供方填写，通常以 /v1 结尾，包含 API 前缀即可。无需验证密钥的本地兼容接口可以将 LLM_API_KEY 填为 local。.env 已被 Git 忽略。

使用本工具此前导出的 JSON，直接生成 AI 分析报告：

    python -m amazon_competitor --input-json "reports/已采集的文件.json" --ai-analysis

搜索新竞品，同时开启 AI 卖点分析和详情补采：

    python -m amazon_competitor "computer desk" --ai-analysis --ai-extract

两个 AI 选项可独立使用。卖点分析按批发送去重后的描述和属性，每批最多 14 条、正文共 1050 字符，每条最多 260 字符。跨批同义比较每次最多发送 8 个卖点名称。可重试的失败请求会单独拆小重试。若仍有标签对无法核实，Markdown 会保留已完成的 AI 分析和合并，标出未核实的部分，并返回非零退出码。覆盖数按原始证据和不同 ASIN 计算，报告引用采集原文。证据分析失败时会生成规则版 Markdown。补采只在五点描述或商品属性缺失时发送对应的可见页面片段，程序核对原文后才写入结果，并在 JSON 中记录来源。

## 目录

| 目录 | 内容 |
| --- | --- |
| amazon_competitor/scraping/ | 美国站关键词搜索、分页和 ASIN 详情采集 |
| amazon_competitor/analysis/ | 标题词组和本地卖点分析 |
| amazon_competitor/model/ | 模型连接、AI 卖点归并和详情补采 |
| amazon_competitor/ | 命令行入口和 Markdown 报告格式 |
| tests/ | 自动化测试，人工浏览器脚本放在 tests/manual/ |
| config/ | 本地模型配置与示例 |
| docs/ | 商品详情、标题分析和早期采集说明 |
| legacy/ | 早期采集脚本 |
| reports/ | 报告和运行生成的文件 |
| InfoCrawler-main/ | 旧命令兼容入口与原有浏览器配置数据 |

## 验证

运行自动化测试：

    python -m unittest discover -s tests

人工浏览器检查按需运行。Excel 样本的创建和读取需要 pandas 和 openpyxl：

    python -m tests.manual.search
    python -m tests.manual.create_sample_data
    python -m tests.manual.detail
