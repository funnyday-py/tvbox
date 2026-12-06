# TVBox 配置 · 每日自动更新

由 GitHub Actions 每天（北京时间 04:10）自动：刷新直播源 → 更新 spider jar → 实测点播源剔除失效项 → 重建配置并提交。

## 配置地址

在 TVBox / 影视仓等空壳的「配置地址」里填：

1. `http://192.168.2.201:9979/tvbox.json` —— **局域网直供**（本机中转服务分发，改完立刻生效、无 CDN 缓存；需要电脑开机）
2. `https://gh-proxy.com/https://raw.githubusercontent.com/funnyday-py/tvbox/main/deploy/tvbox.json` —— 公网镜像
3. `https://cdn.jsdelivr.net/gh/funnyday-py/tvbox@main/deploy/tvbox.json` —— jsDelivr，约 12h 缓存

TVBox 空壳不会定时自动刷新，但**每次冷启动（杀进程重开）都会重新拉配置地址**。每天 Actions 推送新配置后，电视上重启一下 App 即拿到最新版；也可在 设置 → 配置地址 里手动重刷。

## 关于「点分类是空的」

采集站的「电影片 / 电视剧 / 连续剧」一级分类多为空壳，真实内容挂在「动作片 / 国产剧 / 喜剧片」等二级分类下。这是源站数据结构问题，配置层无法隐藏（TVBox 源码里 `categories` 字段只解析、不消费）。

应对方式：首页默认源按「有效分类数」排序，永远取分类最全的那个源；空壳分类过半的源自动沉到后面。全网统计见 `deploy/vod_check.json`。

## 结构

```
deploy/tvbox.json           ← 电视端最终订阅的配置（自动生成，勿手改）
deploy/live.txt             ← 直播源原始 txt（自动刷新）
deploy/spider.jar           ← 本地 jar 备份（远端 403 时可用）
deploy/vod_check.json       ← 直接源分类体检（Actions 每日刷新）
deploy/vod_check_proxy.json ← 中转源分类体检（本机 check_proxy_classes.py 刷新）
build_config.py             ← 构建脚本（补 spider / 换直播 / 镜像改写 / 剪枝 / 排序）
probe_vod.py                ← 点播源实测（结果供剪枝）
check_vod_classes.py        ← 直接源分类体检（全分类实测）
check_proxy_classes.py      ← 中转源分类体检（本机跑，绕开系统代理）
gen_status.py               ← 生成本页看板
ethics_filter_proxy.py      ← 伦理过滤中转（端口 9979，本机常驻）
.github/workflows/daily.yml ← 每日自动化
```

## 伦理过滤中转

部分采集源内容质量最好，但带「伦理片 / 福利 / 擦边短剧」分类，而 TVBox 无法按源隐藏分类。这些源改走本机中转（端口 9979），分类与内容在 HTTP 层被剥掉，电视端看不到。

- 中转源：黑木耳、茅台采集、360资源、光速、红牛资源、金鹰资源、极速资源
- 依赖：电脑开机登录后自动启动（已注册 HKCU Run 自启）
- 分类列表带 1 小时缓存 + 陈旧优先刷新，慢源（光速）也不会让电视端等超时

## 常用命令

```bash
python probe_vod.py               # 实测点播源
python check_vod_classes.py       # 直接源分类体检
python check_proxy_classes.py     # 中转源分类体检（需中转在跑）
python build_config.py --check    # 重建并校验
python gen_status.py              # 刷新本页看板
```

<!-- TVBOX-STATUS:START -->
## 源健康看板

> 🤖 每天由 GitHub Actions 自动检测并更新本节（北京时间 2026-12-06 12:02）

| 指标 | 数值 |
|---|---|
| 点播源总数 | 17 |
| 实测在线 | 12 |
| 🟡 受限（反爬，保留不删） | 0 |
| 🔴 失效（已自动剪除） | 0 |
| 直播频道 | 192 频道 / 358 线路 |

**🟢 分类最健康的前 5 个采集源**（首页默认源取第 1 名）：

- 黑木耳 — 53 个分类有内容，共 105899 部
- 茅台采集 — 48 个分类有内容，共 149339 部
- 360资源 — 42 个分类有内容，共 74837 部
- 魔都 — 38 个分类有内容，共 92950 部
- 光速 — 36 个分类有内容，共 115311 部
<!-- TVBOX-STATUS:END -->
