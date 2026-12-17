# RSS Radar v0.2.0 · AI 资讯雷达

把公开 RSS/Atom 订阅滚动筛成过去 24 小时的候选，再把最匹配的三条放在前面。**Python 本地网页，不是浏览器插件，也不需要 Skill、账号或付费 API。**

## 5 分钟上手

1. 安装 [Python 3.9 或以上](https://www.python.org/downloads/)。Windows 安装时建议勾选 Add Python to PATH。
2. 完整解压。Windows 双击 `start_windows.bat`，它会尝试 `py -3`，没有再试 `python`。macOS / Linux：进入目录执行 `python3 radar.py --open`。
3. 如浏览器没有自动弹出，手动打开 `http://127.0.0.1:8765`。点 **立即扫描**。默认是 OpenAI News 和 Google Innovation & AI。首轮后台扫描也可能已经开始，等它结束即可。
4. 展开 **订阅设置**，按「名称 | HTTPS 地址」填写，每行一个（最多 8 个）。可设置包含词、排除词和优先词，逗号隔开；保存后扫描。默认每 60 分钟自动扫描一次；程序、电脑和网络必须保持可用，单独关闭网页不影响程序，关掉程序就停。

端口占用：`python radar.py --port 8766 --open`。只跑一次看 JSON：`python radar.py --once`。查看详细参数：`python radar.py --help`。

## 结果怎么读

- **24 小时**按文章发布字段计算，不按抓取时间算。无可用时区或明确发布时间的条目不进入首页；未来时间也不进入。适用于 RSS 及有 published 字段的 Atom。不会从网站正文猜日期。
- **去重**按规范化文章链接：去常见营销参数、片段和末尾斜杠，相同链接跨订阅合并；保留可能改变真实内容的查询参数。不能识别不同网址的同一篇改写新闻。
- **先看三条**按优先关键词的命中数排序，同分按发布时间。它不生成 AI 摘要、不核验事实，也不保证每次都有三条。完整列表独立按时间倒序展示（最多 100 条）。
- **上次新增**是本轮新进入 24 小时池的链接数，在关键词筛选前。某个源失败时会显示失败原因，同时保留仍在 24 小时窗口的历史记录；不能把失败理解成当天无更新。
- 默认只在本机运行，不部署为公网服务，不读取登录页面或绕过网站限制。程序只接收公开 HTTPS 订阅；网络、代理和各源策略决定可达性。
- 本版使用新的 `data/radar-v020.sqlite3`，不覆盖旧版 `radar.db`，旧订阅可手动粘贴。不要把数据库、访问记录或订阅配置提交到 GitHub。

## 验证

```bash
python -m unittest discover -s tests -v
```

可选浏览器测试需要开发依赖，**正常使用不需要安装**：

```bash
python -m pip install playwright
python -m playwright install --only-shell chromium
python -m tests.browser_smoke
```

测试范围和实际抓取结果见 [TEST-RESULTS.md](TEST-RESULTS.md)。源站条数随发布时间和网络变化。

本版延续原仓库 README 声明的 [MIT 许可](LICENSE)。
