#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""中转源分类体检（本机运行）

背景：
  ethics_filter_proxy.py 把 360/金鹰/极速/茅台/黑木耳/红牛/光速 等带伦理分类的
  强源接入中转，伦理分类在 HTTP 层被剥掉。这些源的 api 是局域网地址
  （http://192.168.x.x:9979/<route>），GitHub Actions 里的 check_vod_classes.py
  探测不到，会在 vod_check.json 里被记为不可用，从而被排序沉底/误剪。

做法：
  在本机通过 127.0.0.1:9979 中转实测每个中转源的分类健康度，
  结果写入 deploy/vod_check_proxy.json（随仓库提交）。
  build_config.py 会把它与 vod_check.json 合并，Actions 每日运行也不需要访问局域网。

用法：
  python check_proxy_classes.py
"""
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

import requests

BASE = os.path.dirname(os.path.abspath(__file__))
DEPLOY = os.path.join(BASE, "deploy")
OUT = os.path.join(DEPLOY, "vod_check_proxy.json")
LOCAL = "http://127.0.0.1:9979"
TIMEOUT = 30                 # 中转自身已有 30s 上游超时 + 重试，这里给足
EMPTY_THRESHOLD = 5          # 与 check_vod_classes.py 保持一致的判定口径

S = requests.Session()
S.trust_env = False          # 必须绕开系统代理，直连本机中转


def route_of(api):
    """http://192.168.2.201:9979/maotai -> maotai"""
    return api.rstrip("/").rsplit("/", 1)[-1]


def check_site(site):
    route = route_of(site.get("api", ""))
    name = site.get("name", "")
    api = LOCAL + "/" + route
    t0 = time.time()

    head = None
    err = None
    for _ in range(2):
        try:
            r = S.get(api + "?ac=list", timeout=TIMEOUT)
            head = r.json()
            break
        except Exception as e:
            err = str(e)[:60]
            time.sleep(1)

    if not head:
        return {"key": site.get("key"), "name": name, "ok": False, "lan_proxy": True,
                "reason": "中转分类接口失败: %s" % err,
                "ms": int((time.time() - t0) * 1000)}

    classes = head.get("class") or []
    if not classes:
        return {"key": site.get("key"), "name": name, "ok": False, "lan_proxy": True,
                "reason": "无分类", "ms": int((time.time() - t0) * 1000)}

    def one(c):
        tid = c.get("type_id")
        tname = c.get("type_name", "")
        try:
            d = S.get("%s?ac=videolist&t=%s&pg=1" % (api, tid), timeout=TIMEOUT).json()
            total = d.get("total")
            if total is None:
                total = len(d.get("list") or [])
            return {"id": tid, "name": tname, "total": total}
        except Exception:
            return {"id": tid, "name": tname, "total": None}

    with ThreadPoolExecutor(max_workers=6) as ex:
        rows = list(ex.map(one, classes))

    good = [r for r in rows if isinstance(r["total"], int) and r["total"] >= EMPTY_THRESHOLD]
    empty = [r for r in rows if not (isinstance(r["total"], int) and r["total"] >= EMPTY_THRESHOLD)]

    return {
        "key": site.get("key"), "name": name, "ok": bool(good),
        "lan_proxy": True, "ms": int((time.time() - t0) * 1000),
        "class_total": len(classes), "good": good, "empty": empty,
        "reason": "" if good else "全部分类为空",
    }


def main():
    os.makedirs(DEPLOY, exist_ok=True)
    cfg = json.load(open(os.path.join(BASE, "tvbox_config.json"), encoding="utf-8"))
    sites = [s for s in cfg["sites"] if ":9979" in str(s.get("api", ""))]
    print("中转源: %d 个" % len(sites))

    results = []
    for s in sites:
        r = check_site(s)
        results.append(r)
        if r.get("ok"):
            print("  %-10s ✓ 有效分类 %2d/%2d  %5dms  空%2d"
                  % (r["name"][:10], len(r["good"]), r["class_total"], r["ms"], len(r["empty"])))
        else:
            print("  %-10s ✗ %s" % (r["name"][:10], r.get("reason")))

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print("\n已写入 %s（%d 条，ok %d）"
          % (OUT, len(results), sum(1 for r in results if r.get("ok"))))


if __name__ == "__main__":
    main()
