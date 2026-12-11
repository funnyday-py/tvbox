# TVBox 配置 · 每日自动更新

由 GitHub Actions 每天（北京时间 04:10）自动：刷新直播源 → 更新 spider jar → 实测点播源剔除失效项 → 重建配置并提交。

## 配置地址

在 TVBox / 影视仓等空壳的「配置地址」里填：

1. `https://gh-proxy.com/https://raw.githubusercontent.com/funnyday-py/tvbox/main/deploy/tvbox.json` —— **推荐**，国内可直连
2. `https://cdn.jsdelivr.net/gh/funnyday-py/tvbox@main/deploy/tvbox.json` —— jsDelivr，约 12h 缓存
3. `https://raw.githubusercontent.com/funnyday-py/tvbox/main/deploy/tvbox.json` —— 原链，部分地区需代理

配置纯公网分发，不依赖任何本机服务（电脑关机、换网络都不影响）。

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
build_config.py             ← 构建脚本（补 spider / 换直播 / 镜像改写 / 剪枝 / 排序）
probe_vod.py                ← 点播源实测（结果供剪枝）
check_vod_classes.py        ← 直接源分类体检（全分类实测）
gen_status.py               ← 生成本页看板
.github/workflows/daily.yml ← 每日自动化
```

## 关于伦理分类

TVBox 内核无法按源隐藏分类（源码里 `categories` 只解析、不消费）。2026-12 的方案是给带伦理分类的源加本机 HTTP 中转剥离分类，但这会把配置绑死在「电脑开着」上，已废弃。

现在的处理方式是**排序**：带伦理/福利分类的源一律沉底，首页默认源永远是不带伦理分类的那个。配置里仍为这些源写了 `categories` 白名单——TVBox 不读，换成 FongMi 内核的客户端（影视仓等）就能自动生效。

## 常用命令

```bash
python probe_vod.py               # 实测点播源
python check_vod_classes.py       # 直接源分类体检
python build_config.py --check    # 重建并校验
python gen_status.py              # 刷新本页看板
```

<!-- TVBOX-STATUS:START -->
## 源健康看板

> 🤖 每天由 GitHub Actions 自动检测并更新本节（北京时间 2026-12-11 18:11）

| 指标 | 数值 |
|---|---|
| 点播源总数 | 12 |
| 实测在线 | 7 |
| 🟡 受限（反爬，保留不删） | 0 |
| 🔴 失效（已自动剪除） | 1 |
| 直播频道 | 600 频道 / 776 线路 |

**🔴 今日剪除**：

| 源 | 原因 |
|---|---|
| 创享影视 | ReadTimeout |

**🟢 分类最健康的前 5 个采集源**（首页默认源取第 1 名）：

- 黑木耳 — 55 个分类有内容，共 111518 部
- 360资源 — 43 个分类有内容，共 76881 部
- 火狐采集 — 42 个分类有内容，共 119742 部
- 光速 — 38 个分类有内容，共 120654 部
- 红牛资源 — 38 个分类有内容，共 120059 部
<!-- TVBOX-STATUS:END -->
