#!/usr/bin/env python3
"""Read the public ZECTRIX developer directory. Requires only Python 3.8+."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from html.parser import HTMLParser
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

SOURCE = "https://www.zectrix.com/developer.html"
ROUTES = {("sync", "plugin"): "cloud", ("plugins", "plugin"): "cloud",
          ("local", "local"): "lan", ("firmware", "usb"): "firmware",
          ("firmware", "service"): "firmware"}
ROUTE_NAMES = ("cloud", "lan", "firmware", "native", "unknown")
MAX_AGE = 3600
FORMAT = 1
MAX_PAGE = 8 * 1024 * 1024
PROJECT_PATH = re.compile(r"/developer/projects/([A-Za-z0-9_-]+)\.html")
SITE_HOSTS = {"zectrix.com", "www.zectrix.com"}
VOID = set("area base br col embed hr img input link meta param source track wbr".split())


def project_id(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc.lower() not in SITE_HOSTS:
        raise ValueError("官网项目地址格式已改变")
    match = PROJECT_PATH.fullmatch(parsed.path)
    if not match:
        raise ValueError("官网项目详情路径已改变")
    return match.group(1)


class DirectoryParser(HTMLParser):
    """Use the public ItemList as inventory and project cards for facets."""
    def __init__(self):
        super().__init__()
        self.cards = {}
        self.row = None
        self.depth = 0
        self.fields = {}
        self.json_text = None
        self.item_lists = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and attrs.get("type") == "application/ld+json":
            self.json_text = []
        if self.row is None:
            if "data-project-id" not in attrs or not (
                    "data-kind" in attrs or "data-method" in attrs or "data-agent-route" in attrs):
                return
            self.row = {"id": attrs["data-project-id"], "kind": attrs.get("data-kind", ""),
                        "method": attrs.get("data-method", ""),
                        "site_route": attrs.get("data-agent-route"),
                        "devices": (attrs.get("data-devices") or attrs.get("data-device", "")).split(),
                        "search": attrs.get("data-search", ""), "summary": "", "dependency": "",
                        "scenes": attrs.get("data-scene", "").split()}
            self.depth = 0
        if tag in VOID:
            return
        self.depth += 1
        classes = attrs.get("class", "").split()
        for name in ("summary", "dependency"):
            if "project-" + name in classes:
                self.fields[self.depth] = name

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if self.json_text is not None:
            self.json_text.append(data)
        if self.row is not None:
            for name in self.fields.values():
                self.row[name] += data

    def handle_endtag(self, tag):
        if tag == "script" and self.json_text is not None:
            block = json.loads("".join(self.json_text))
            self.json_text = None
            if isinstance(block, dict):
                entity = block.get("mainEntity")
                if isinstance(entity, dict) and entity.get("@type") == "ItemList":
                    self.item_lists.append(entity["itemListElement"])
        if self.row is None or tag in VOID:
            return
        self.fields.pop(self.depth, None)
        self.depth -= 1
        if self.depth == 0:
            key = self.row["id"]
            if key in self.cards:
                raise ValueError("官网出现重复项目卡")
            self.cards[key] = self.row
            self.row = None


def parse_page(data):
    parser = DirectoryParser()
    parser.feed(data)
    parser.close()
    if len(parser.item_lists) != 1 or not parser.item_lists[0]:
        raise ValueError("官网项目目录标记已改变")
    # A removed/renamed card or field should never produce a partial, fresh-looking list.
    ordered = {}
    for item in parser.item_lists[0]:
        key = project_id(item["url"])
        if key in ordered:
            raise ValueError("官网目录项重复")
        ordered[key] = (item["name"], item["url"])
    if set(ordered) != set(parser.cards):
        raise ValueError("官网项目卡与官方结构化目录存在差异")
    rows = []
    for key, (name, url) in ordered.items():
        row = parser.cards[key]
        for field in ("summary", "dependency"):
            row[field] = " ".join(row[field].split())
        if not all((name, row["summary"], row["devices"], row["dependency"])):
            raise ValueError("部分项目的目录字段已改变，请到官网查询")
        # Future categories remain visible through the unfiltered directory.
        site_route = row.pop("site_route")
        if site_route is None:
            route = ROUTES.get((row["kind"], row["method"]), "unknown")
        elif site_route == "native":
            route = "native" if "note" in row["devices"] else "unknown"
        else:
            route = site_route if site_route in ROUTE_NAMES else "unknown"
        row.update(name=name, url=url, route=route)
        rows.append(row)
    return rows


def cache_path():
    base = os.environ.get("XDG_CACHE_HOME")
    if not base:
        base = str(Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache"))
    return Path(base) / "zectrix-app-guide" / "catalog-v1.json"


def read_cache(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["format"] != FORMAT or data["source"] != SOURCE or not data["rows"]:
            return None
        fetched = datetime.fromisoformat(data["fetched_at"])
        if fetched.tzinfo is None:
            return None
        for row in data["rows"]:
            if project_id(row["url"]) != row["id"] or row["route"] not in ROUTE_NAMES:
                return None
            if not all(isinstance(row[k], str) for k in ("name", "summary", "dependency", "kind", "method", "search")):
                return None
            if not all(isinstance(row[k], list) for k in ("devices", "scenes")):
                return None
        return data
    except (OSError, ValueError, TypeError, KeyError):
        return None


def write_cache(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
        tmp = f.name
        try:
            json.dump(data, f, ensure_ascii=False)
        except BaseException:
            f.close()
            os.unlink(tmp)
            raise
    try:
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def query_source(args):
    now = datetime.now(timezone.utc)
    path = cache_path()
    saved = read_cache(path)
    age = (now - datetime.fromisoformat(saved["fetched_at"])).total_seconds() if saved else None
    if args.offline:
        if saved:
            return saved, "offline_cache", "已按要求使用本地副本，查看 fetched_at。"
        raise ValueError("本机没有可用缓存，请联网或打开官网目录。")
    if saved and 0 <= age < MAX_AGE and not args.refresh:
        return saved, "recent_cache", "一小时内同步过；需要此刻结果可加 --refresh。"
    try:
        req = Request(SOURCE, headers={"User-Agent": "ZECTRIX-App-Guide/0.1", "Accept": "text/html"})
        with urlopen(req, timeout=12) as response:
            if urlsplit(response.geturl()).hostname not in SITE_HOSTS:
                raise ValueError("目录请求未返回官网页面")
            raw = response.read(MAX_PAGE + 1)
            if len(raw) > MAX_PAGE:
                raise ValueError("官网目录超过可读取大小")
            rows = parse_page(raw.decode("utf-8"))
    except (OSError, HTTPException, ValueError, KeyError, TypeError) as err:
        if saved:
            return saved, "fallback_cache", "本次官网同步失败，以下来自缓存。原因：" + str(err)
        raise ValueError("本次官网同步失败，请打开官网目录。原因：" + str(err)) from err
    data = {"format": FORMAT, "source": SOURCE, "fetched_at": now.isoformat(timespec="seconds"), "rows": rows}
    try:
        write_cache(path, data)
    except OSError:
        return data, "live", "已实时读取官网；该环境无法保存本地缓存。"
    return data, "live", "已实时读取官网目录。"


def lookup(data, args):
    # The agent supplies separate short concepts/synonyms, e.g. 宠物 养成. Match any,
    # then rank by number of concepts matched, with extra weight for visible text.
    words = sorted(set(w.casefold() for phrase in args.terms for w in phrase.split() if w))
    ranked = []
    for row in data["rows"]:
        if args.device and args.device not in row["devices"]:
            continue
        if args.route and args.route != row["route"]:
            continue
        title, summary = row["name"].casefold(), row["summary"].casefold()
        index = " ".join((row["search"], row["dependency"], row["id"], title, summary)).casefold()
        matches = [w for w in words if w in index]
        if words and not matches:
            continue
        weight = sum(4 if w in title else 2 if w in summary else 1 for w in matches)
        ranked.append((len(matches), weight, row))
    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
    start = (args.page - 1) * args.limit
    return {"catalog_total": len(data["rows"]), "matched_total": len(ranked),
            "catalog_routes": dict(Counter(r["route"] for r in data["rows"])),
            "matched_routes": dict(Counter(r["route"] for _, _, r in ranked)),
            "page": args.page, "limit": args.limit, "has_more": start + args.limit < len(ranked),
            "items": [{k: v for k, v in row.items() if k != "search"}
                      for _, _, row in ranked[start:start + args.limit]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("terms", nargs="*", help="短关键词，可用空格并列；命中任一，按相关度排序。")
    parser.add_argument("--device", choices=("note4", "note4c", "note"))
    parser.add_argument("--route", choices=ROUTE_NAMES)
    parser.add_argument("--page", type=int, default=1)
    parser.add_argument("--limit", type=int, default=8)
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--refresh", action="store_true", help="忽略一小时缓存并立即尝试同步。")
    flags.add_argument("--offline", action="store_true", help="仅读取本机缓存。")
    args = parser.parse_intermixed_args()
    if args.page < 1 or not 1 <= args.limit <= 200:
        parser.error("page 应至少为 1，limit 可取 1–200。")
    try:
        data, status, message = query_source(args)
        result = {"source": SOURCE, "status": status, "fetched_at": data["fetched_at"],
                  "cache_expired": ((datetime.now(timezone.utc) - datetime.fromisoformat(data["fetched_at"])).total_seconds() >= MAX_AGE),
                  "notice": message, **lookup(data, args)}
    except (ValueError, OSError) as err:
        print(json.dumps({"source": SOURCE, "status": "unavailable", "notice": str(err)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
