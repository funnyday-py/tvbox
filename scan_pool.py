#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""从历史源池批量筛选：不带伦理分类 + 播放地址是直链 + 分类有内容。

两阶段：
  1) ac=list 拿分类（快）→ 淘汰带伦理/无分类/超时
  2) 对通过的源，取一个干净分类的列表 → 详情 → 试拉播放地址首字节

用法：python scan_pool.py [--limit N]
输出：deploy/_pool_candidates.json
"""
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

BASE = os.path.dirname(os.path.abspath(__file__))
DEPLOY = os.path.join(BASE, "deploy")
POOLS = ["tvbox_config_alive.json", "old_full.json"]
TIMEOUT = 10
ETH = ("伦理", "福利", "写真", "擦边", "情色", "色情")


def new_sess():
    s = requests.Session()
    s.trust_env = False
    s.headers["User-Agent"] = "okhttp/3.12.0"
    return s


def collect():
    """去重汇总候选源（按 api 基址）"""
    seen = {}
    for name in POOLS:
        p = os.path.join(BASE, name)
        if not os.path.exists(p):
            continue
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        for s in (d.get("sites") if isinstance(d, dict) else d) or []:
            if str(s.get("type")) != "1":
                continue
            api = str(s.get("api") or "")
            if not api.startswith("http"):
                continue
            key = api.split("?")[0]
            if key not in seen:
                seen[key] = {"name": s.get("name"), "api": key,
                             "searchable": s.get("searchable", 1)}
    return list(seen.values())


def stage1(site):
    """分类检查：快，只拉 ac=list"""
    s = new_sess()
    t0 = time.time()
    try:
        r = s.get(site["api"], params={"ac": "list"}, timeout=TIMEOUT)
        ms = int((time.time() - t0) * 1000)
        txt = r.text.strip()
        m = re.search(r"\{.*\}", txt, re.S)
        j = json.loads(m.group(0)) if m else json.loads(txt)
        cls = j.get("class") or []
        names = [c.get("type_name", "") for c in cls]
        eth = [n for n in names if any(k in n for k in ETH)]
        site.update({"ms": ms, "class_total": len(cls), "ethics": eth,
                     "classes": [{"type_id": c.get("type_id"), "type_name": c.get("type_name")}
                                 for c in cls]})
        site["stage1"] = "ok"
    except Exception as e:
        site["stage1"] = "err:%s" % str(e)[:30]
    return site


def stage2(site):
    """可播性检查：干净分类 → 列表 → 详情 → 拉流首字节"""
    s = new_sess()
    clean = [c for c in site.get("classes") or []
             if not any(k in (c.get("type_name") or "") for k in ETH)]
    random_pick = clean[:3]
    good_cls = 0
    play_ok = 0
    sample = None
    for c in random_pick:
        try:
            d = s.get(site["api"], params={"ac": "detail", "pg": 1, "t": c["type_id"]},
                      timeout=TIMEOUT)
            m = re.search(r"\{.*\}", d.text, re.S)
            j = json.loads(m.group(0)) if m else d.json()
            lst = j.get("list") or []
            if lst:
                good_cls += 1
            if not sample and lst:
                vid = lst[0].get("vod_id")
                v = s.get(site["api"], params={"ac": "detail", "ids": vid},
                          timeout=TIMEOUT)
                mv = re.search(r"\{.*\}", v.text, re.S)
                jv = json.loads(mv.group(0)) if mv else v.json()
                det = (jv.get("list") or [{}])[0]
                urls = [x for x in re.split(r"[#\$]", det.get("vod_play_url") or "")
                        if x.startswith("http")]
                sample = {"title": det.get("vod_name"), "ep": urls[0] if urls else None}
                if urls:
                    r = s.get(urls[0], timeout=8, verify=False, stream=True)
                    head = r.raw.read(48)
                    r.close()
                    if head.startswith(b"#EXTM3U"):
                        play_ok = 2          # m3u8 直链
                    elif head[:4] == b"\x00\x00\x00\x18" or head[:3] == b"\x47\x40\x11":
                        play_ok = 2          # mp4/ts
                    elif not any(k in urls[0] for k in
                                 ("v.qq.com", "youku", "iqiyi", "mgtv", "bilibili.com/video")):
                        play_ok = 1          # 非网页型，给部分分
        except Exception:
            pass
    site.update({"good_cls": good_cls, "play": play_ok, "sample": sample})
    return site


def main():
    requests.packages.urllib3.disable_warnings()
    limit = None
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])

    sites = collect()
    if limit:
        sites = sites[:limit]
    print("候选源池: %d 个（已按 api 去重）" % len(sites))

    # 阶段 1
    t0 = time.time()
    done = []
    with ThreadPoolExecutor(max_workers=24) as ex:
        futs = {ex.submit(stage1, s): s for s in sites}
        for i, f in enumerate(as_completed(futs), 1):
            done.append(f.result())
            if i % 50 == 0:
                print("  ac=list 进度 %d/%d  %.0fs" % (i, len(sites), time.time() - t0))
    ok1 = [s for s in done if s.get("stage1") == "ok"]
    print("阶段1 通过: %d 个（返回正常）" % len(ok1))

    # 过滤：不带伦理 + 分类 >= 8
    cand = [s for s in ok1 if not s.get("ethics") and (s.get("class_total") or 0) >= 8]
    print("无伦理分类且分类>=8: %d 个" % len(cand))

    # 阶段 2
    t1 = time.time()
    with ThreadPoolExecutor(max_workers=12) as ex:
        futs = [ex.submit(stage2, s) for s in cand]
        for i, f in enumerate(as_completed(futs), 1):
            f.result()
            if i % 20 == 0:
                print("  可播性进度 %d/%d  %.0fs" % (i, len(cand), time.time() - t1))

    final = [s for s in cand if s.get("play") == 2]
    final.sort(key=lambda x: (-(x.get("good_cls") or 0), x.get("ms") or 99999))

    os.makedirs(DEPLOY, exist_ok=True)
    out = os.path.join(DEPLOY, "_pool_candidates.json")
    json.dump(final, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print("\n=== 可播且不带伦理的源: %d 个 ===" % len(final))
    for s in final[:25]:
        print("  %-14s 分类%-3d 样本%-2d %5dms  %s"
              % ((s.get("name") or "")[:12], s.get("class_total") or 0,
                 s.get("good_cls") or 0, s.get("ms") or 0, s["api"][:40]))
    print("\n结果: %s" % out)


if __name__ == "__main__":
    main()
