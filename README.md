# AI-Single-Pages

> 本仓库中的所有内容都是测试性质，用于探索 AI 能力，不是正式的内容。

## 当前页面

### AI 测评可视化

- [智能指数与成本（每日更新）](https://zhutyler21.github.io/AI-Single-Pages/)
- [2026 年 12 月 1 日快照](./benchmark/intelligence-index-vs-cost-2026-12-01-interactive.html)

原始页面来自 [TulvL/AI-Single-Pages](https://github.com/TulvL/AI-Single-Pages)，最新快照以 [Artificial Analysis 公开模型榜](https://artificialanalysis.ai/leaderboards/models)和模型详情页为数据源。

[GitHub Actions](https://github.com/zhutyler21/AI-Single-Pages/actions/workflows/benchmark-pages.yml) 每天新加坡时间 08:17 抓取 AA 数据，保存最新快照并发布。抓取或构建失败时，线上保留上次成功发布的版本。也可以在该工作流里选择 **Run workflow** 手动更新。

如需在本地生成快照，运行 `python3 benchmark/update_benchmark.py YYYY-MM-DD benchmark/intelligence-index-vs-cost-latest.html benchmark/intelligence-index-vs-cost-YYYY-MM-DD-interactive.html`。脚本保留模板里的图表和交互代码。

### AI 金融分析

- [长鑫科技上市分析](https://ai-single.pages.dev/report-finance/2026-07-25_688825.SH_IPO-share.html)
- [美的集团全面投资研究](https://ai-single.pages.dev/report-finance/2026-07-23_000333.SZ_ai-share.html)

金融研究页面由人工智能生成，未经人工实质性核实，仅供学习与参考，不构成投资建议。

### AI 单页测试

- [秦始皇绕柱](https://ai-single.pages.dev/test/qin-pillar-chase.html)
- [红线未断](https://ai-single.pages.dev/test/hongxian_wei_duan.html)
