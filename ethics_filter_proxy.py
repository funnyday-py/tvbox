#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""TVBox 点播源中转过滤代理

背景：饭太硬/肥猫/王二小等大仓全用 type=3 爬虫源（jar 层控制分类）；
裸 type=1 采集接口的分类列表来自源站 API，TVBox 配置层无法隐藏
（site 级 categories 字段在 TVBoxOSC 源码中只解析不消费，是死字段）。
本服务在 HTTP 中转层把伦理类分类与内容剥掉，让这些优质采集源可以干净接入。

用法：
  python ethics_filter_proxy.py          # 前台运行
  pythonw ethics_filter_proxy.py         # 无窗口运行（开机自启用这个）

电视端配置写法：site 的 api 填 http://192.168.2.201:9979/<路由key>
"""
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib import request as urlreq
from urllib.error import URLError, HTTPError

HOST = "0.0.0.0"
PORT = 9979
UPSTREAM_TIMEOUT = 30   # 部分采集站（金鹰/极速/火狐）响应慢且不稳，给足超时
RETRIES = 2             # 超时重试次数（采集站间歇性抽风常见）
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

# 中转路由：本地路径段 -> 上游接口基址
UPSTREAMS = {
    # --- 第一批（2026-10-31）：带伦理分类的强源 ---
    "360":      "https://360zy.com/api.php/provide/vod",
    "jinying":  "https://jyzyapi.com/provide/vod/from/jinyingyun/at/json",
    "jinying2": "https://jyzyapi.com/provide/vod/",
    "jisu":     "https://jszyapi.com/api.php/provide/vod/",
    "huohu":    "https://hhzyapi.com/api.php/provide/vod/",
    # --- 第二批（2026-12-06）：分类最全的 4 个源，过滤后可当首页默认 ---
    "maotai":   "https://caiji.maotaizy.cc/api.php/provide/vod/at/josn/",
    "heimuer":  "https://api.yyzy-tv.vip/inc/apijson.php",
    "hongniu":  "https://www.hongniuzy2.com/api.php/provide/vod/at/josn/",
    "guangsu":  "https://api.guangsuapi.com/api.php/provide/vod/josn",
}

# 分类黑名单：命中的分类连同其内容整个剔除（可按需增删）
ETHICS_RE = re.compile(r"伦理|福利|写真|擦边")

# 分类列表缓存：采集站 ac=list 慢（光速实测 38s），而 TVBox 每次进首页都会拉。
# 策略 = 陈旧优先（stale-while-revalidate）：缓存过期后先秒回旧数据，
# 同时后台线程去刷新，电视端永远不用等上游几十秒。
CACHE_TTL = 3600
_CACHE = {}          # url -> (ts, json bytes)
_CACHE_REFRESHING = set()
_CACHE_MAX = 64

# 配置分发：TVBox 的配置地址可以直接填 http://<本机IP>:9979/tvbox.json，
# 这样 GitHub 推送不通时电视端也能拿到最新配置（反正中转源本就要求电脑开机）
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "deploy", "tvbox.json")

LOG = "%Y-%m-%d %H:%M:%S"


def filter_payload(data):
    """剥掉黑名单分类及其下内容，返回 (过滤后数据, 统计)

    注意：各站 type_id 有的给整数、有的给字符串（如黑木耳 19/118 是字符串），
    统一转成 str 再比对，否则按 id 剔内容会漏。
    """
    stats = {"classes_removed": 0, "videos_removed": 0}
    removed_ids = set()
    classes = data.get("class")
    if isinstance(classes, list):
        kept = []
        for c in classes:
            if ETHICS_RE.search(str(c.get("type_name", ""))):
                removed_ids.add(str(c.get("type_id")))
                stats["classes_removed"] += 1
            else:
                kept.append(c)
        data["class"] = kept
    lst = data.get("list")
    if isinstance(lst, list):
        kept = []
        for v in lst:
            tn = str(v.get("type_name", ""))
            if ETHICS_RE.search(tn) or str(v.get("type_id")) in removed_ids:
                stats["videos_removed"] += 1
            else:
                kept.append(v)
        data["list"] = kept
    return data, stats


def fetch_upstream(url):
    """带上游重试；成功返回 body 字节，失败返回 None"""
    for attempt in range(1, RETRIES + 2):
        try:
            req = urlreq.Request(url, headers={
                "User-Agent": UA,
                "Accept": "application/json,text/plain,*/*",
            })
            with urlreq.urlopen(req, timeout=UPSTREAM_TIMEOUT) as resp:
                return resp.read()
        except (HTTPError, URLError, TimeoutError, OSError) as e:
            if attempt <= RETRIES:
                print("[%s] %-9s attempt %d fail: %s, retrying"
                      % (time.strftime(LOG), url.split("/")[2], attempt, str(e)[:50]))
                time.sleep(0.8)
    return None


def _cache_put(url, body):
    if len(_CACHE) >= _CACHE_MAX:
        oldest = min(_CACHE.items(), key=lambda kv: kv[1][0])[0]
        _CACHE.pop(oldest, None)
    _CACHE[url] = (time.time(), body)


def _refresh_in_bg(url):
    """后台刷新单条缓存（同一 url 同时只跑一个）"""
    if url in _CACHE_REFRESHING:
        return
    _CACHE_REFRESHING.add(url)

    def run():
        try:
            body = fetch_upstream(url)
            if body:
                _cache_put(url, body)
                print("[%s] 后台刷新完成 %s" % (time.strftime(LOG), url.split("/")[2]))
        finally:
            _CACHE_REFRESHING.discard(url)

    threading.Thread(target=run, daemon=True).start()


def warm_cache():
    """后台预热各路由的分类列表，避免电视端第一次进来等几十秒"""
    import threading

    def one(route, upstream):
        url = upstream + "?ac=list"
        body = fetch_upstream(url)
        if body:
            _CACHE[url] = (time.time(), body)
            try:
                data = json.loads(body.decode("utf-8", errors="replace"))
                _, st = filter_payload(data)
                print("[%s] 预热 %-9s 分类%d 剥离伦理%d"
                      % (time.strftime(LOG), route,
                         len(data.get("class") or []), st["classes_removed"]))
            except Exception:
                pass

    for route, upstream in UPSTREAMS.items():
        threading.Thread(target=one, args=(route, upstream), daemon=True).start()


class ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass  # 静默默认日志，用下面自定义的

    def do_GET(self):
        parts = self.path.lstrip("/").split("?", 1)
        route = parts[0].rstrip("/")
        query = parts[1] if len(parts) > 1 else ""

        if route == "ping":
            self._send_json({"ok": True, "routes": sorted(UPSTREAMS),
                             "filter": ETHICS_RE.pattern, "ts": time.strftime(LOG)})
            return

        # 配置分发：电视端配置地址 = http://<本机IP>:9979/tvbox.json
        if route in ("tvbox.json", "config"):
            try:
                with open(CONFIG_FILE, "rb") as f:
                    payload = f.read()
            except OSError as e:
                self._send_json({"code": 500, "msg": "config missing: %s" % e}, 500)
                return
            print("[%s] 分发配置 %d 字节 -> %s"
                  % (time.strftime(LOG), len(payload), self.client_address[0]))
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            try:
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return

        upstream = UPSTREAMS.get(route)
        if upstream is None:
            self._send_json({"code": 404, "msg": "unknown route: %s" % route}, 404)
            return

        url = upstream + ("?" + query if query else "")
        t0 = time.time()

        # 分类列表（ac=list / 无参数）走缓存；其余请求直连
        is_list = ("ac=list" in query) or (query == "")
        cached = _CACHE.get(url) if is_list else None
        if cached:
            body = cached[1]
            if time.time() - cached[0] > CACHE_TTL:
                _refresh_in_bg(url)      # 过期就先用旧数据顶上，后台刷新
            print("[%s] %-9s cache hit | %s"
                  % (time.strftime(LOG), route, query[:60]))
        else:
            body = fetch_upstream(url)
            if body is not None and is_list:
                _cache_put(url, body)

        if body is None:
            print("[%s] %-9s UPSTREAM FAIL %s"
                  % (time.strftime(LOG), route, url.split("?")[0]))
            self._send_json({"code": 502, "msg": "upstream fail"}, 502)
            return

        ms = int((time.time() - t0) * 1000)
        try:
            data = json.loads(body.decode("utf-8", errors="replace"))
        except Exception:
            # 非 JSON（极端情况）原样透传
            self._send_raw(body, "application/json; charset=utf-8")
            return

        if isinstance(data, dict):
            data, stats = filter_payload(data)
            print("[%s] %-9s %5dms cls-%d vid-%d | %s"
                  % (time.strftime(LOG), route, ms,
                     stats["classes_removed"], stats["videos_removed"], query[:60]))
            payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self._send_raw(payload, "application/json; charset=utf-8")
        else:
            self._send_raw(body, "application/json; charset=utf-8")

    def _send_json(self, obj, code=200):
        self._send_raw(json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8", code)

    def _send_raw(self, payload, ctype, code=200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    srv = ThreadingHTTPServer((HOST, PORT), ProxyHandler)
    srv.daemon_threads = True
    print("[%s] TVBox 过滤中转已启动: http://0.0.0.0:%d" % (time.strftime(LOG), PORT))

    for k, v in sorted(UPSTREAMS.items()):
        print("  /%-9s -> %s" % (k, v))

    print("  过滤规则: %s" % ETHICS_RE.pattern)
    print("  分类缓存: %ds" % CACHE_TTL)

    warm_cache()

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("exit", flush=True)


if __name__ == "__main__":
    main()
