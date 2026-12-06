#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成源健康看板，自动写进 README 的标记区段（借鉴 laoma528/awesome-zhuiju-free）。"""
import json
import re
import os
from datetime import datetime, timezone, timedelta

BASE = os.path.dirname(os.path.abspath(__file__))
DEPLOY = os.path.join(BASE, "deploy")
README = os.path.join(BASE, "README.md")
MARK_START = "<!-- TVBOX-STATUS:START -->"
MARK_END = "<!-- TVBOX-STATUS:END -->"
CST = timezone(timedelta(hours=8))


def load(name):
    p = os.path.join(DEPLOY, name)
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return None


def main():
    probe = load("_vod_probe.json") or []
    cfg = load("tvbox.json") or {}
    check = load("vod_check.json") or []
    proxy_check = load("vod_check_proxy.json") or []

    # 中转源（局域网 9979）的体检数据在单独文件里，按 key 合并（中转优先）
    merged = {r.get("key"): r for r in check if r.get("ok")}
    for r in proxy_check:
        if r.get("ok"):
            merged[r.get("key")] = r
    site_keys = [s.get("key") for s in cfg.get("sites", [])]
    alive_sites = [merged[k] for k in site_keys if k in merged]

    alive = [r for r in probe if r.get("ok")]
    restricted = [r for r in probe if not r.get("ok") and r.get("restricted")]
    dead = [r for r in probe if not r.get("ok") and not r.get("restricted")]
    if not probe:
        # 本机没有 _vod_probe.json（Actions 才有）时，退化为按分类体检结果统计，
        # 否则看板会显示"0 在线"，与实际不符
        alive = alive_sites
        restricted = []
        dead = [{"name": s.get("name"), "reason": "无分类体检数据"}
                for s in cfg.get("sites", [])
                if str(s.get("type")) == "1" and s.get("key") not in merged]
    lives = cfg.get("lives") or []
    ch = sum(len(g.get("channels", [])) for g in lives)
    urls = sum(len(c.get("urls", [])) for g in lives for c in g.get("channels", []))

    now = datetime.now(CST).strftime("%Y-%m-%d %H:%M")
    lines = [
        MARK_START,
        "## 源健康看板",
        "",
        "> 🤖 每天由 GitHub Actions 自动检测并更新本节（北京时间 %s）" % now,
        "",
        "| 指标 | 数值 |",
        "|---|---|",
        "| 点播源总数 | %d |" % len(cfg.get("sites", [])),
        "| 实测在线 | %d |" % len(alive),
        "| 🟡 受限（反爬，保留不删） | %d |" % len(restricted),
        "| 🔴 失效（已自动剪除） | %d |" % len(dead),
        "| 直播频道 | %d 频道 / %d 线路 |" % (ch, urls),
        "",
    ]

    if restricted:
        lines.append("**🟡 受限源（不参与剪枝）**：%s"
                     % "、".join(str(r.get("name")) for r in restricted[:15]))
        lines.append("")

    if dead:
        lines += ["**🔴 今日剪除**：", "",
                  "| 源 | 原因 |", "|---|---|"]
        for r in dead[:25]:
            lines.append("| %s | %s |" % (r.get("name"), (r.get("reason") or "")[:40]))
        if len(dead) > 25:
            lines.append("| …共 %d 个 | |" % len(dead))
        lines.append("")

    healthy = sorted(alive_sites,
                     key=lambda x: -len(x.get("good", [])))[:5]
    if healthy:
        lines += ["**🟢 分类最健康的前 5 个采集源**（首页默认源取第 1 名）：", ""]
        for r in healthy:
            lines.append("- %s — %d 个分类有内容，共 %d 部"
                         % (r.get("name"), len(r.get("good", [])),
                            sum(c["total"] for c in r.get("good", []))))

    lines.append(MARK_END)   # 块必须自带结束标记，否则每次运行都会被当成"没找到旧块"而追加
    block = "\n".join(lines)

    if os.path.exists(README):
        txt = open(README, encoding="utf-8").read()
        # 看板块多次运行会累积（历史逻辑每次只替换第一个），这里统一收敛成一个
        pat = re.compile(re.escape(MARK_START) + r".*?" + re.escape(MARK_END), re.S)
        if pat.search(txt):
            # 先把所有历史看板块整体剥掉（历史上有多份累积），再把唯一一份追加到末尾
            txt = "".join(pat.split(txt))
            txt = txt.rstrip() + "\n\n" + block + "\n"
        else:
            txt = txt.rstrip() + "\n\n" + block + "\n"
        open(README, "w", encoding="utf-8").write(txt)
        print("README 已更新（%d 在线 / %d 受限 / %d 失效）"
              % (len(alive), len(restricted), len(dead)))
    else:
        print(block)


if __name__ == "__main__":
    main()
