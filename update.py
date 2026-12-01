#!/usr/bin/env python3
"""每天检测直播源，去掉失效的，生成 live.m3u（给 Apple TV 上的 APTV 用）。

来源：iptv-org 公开整理的列表（中国大陆 / 香港 / 澳门 / 台湾）+ sources.txt 里你自己加的 m3u 链接。
每个地址真下载一段测速；同一路流只测一次；每个台按速率留最多 3 条，
同一台服务器只算 1 条（避免一台机器挂了三条一起挂）。
"""
import concurrent.futures as cf
import re
import sys
import time
import urllib.parse
import urllib.request

REGIONS = {  # 区域代码 -> APTV 里的分组名
    "cn": "央视",  # 大陆频道里再细分成 央视 / 卫视，见 group_for()
    "hk": "香港",
    "mo": "澳门",
    "tw": "台湾",
}
LIST_URL = "https://raw.githubusercontent.com/iptv-org/iptv/master/streams/{}.m3u"
EPG_URL = ""  # 想要节目单可以填一个 XMLTV 地址；留空也能看直播
TIMEOUT = 8
MAX_PER_CHANNEL = 3  # 每个台最多留几条备用源
UA = "Mozilla/5.0 (AppleTV; CPU OS 17_0 like Mac OS X) AppleWebKit/605.1.15"

# 大陆只要央视 + 卫视；tvg-id -> 显示名
CN_NAMES = {
    "BeijingSatelliteTV": "北京卫视", "TianjinTV": "天津卫视", "HebeiTV": "河北卫视",
    "NeiMonggolTV": "内蒙古卫视", "LiaoningTV": "辽宁卫视", "HeilongjiangTV": "黑龙江卫视",
    "JiangsuSatelliteTV": "江苏卫视", "ZhejiangSatelliteTV": "浙江卫视", "AnhuiTV": "安徽卫视",
    "JiangxiTV": "江西卫视", "ShandongTV": "山东卫视", "ShandongSatelliteTV": "山东卫视",
    "HunanTV": "湖南卫视", "ShenzhenSatelliteTV": "深圳卫视", "SichuanSatelliteTV": "四川卫视",
    "GuizhouTV": "贵州卫视", "YunnanSatelliteTV": "云南卫视", "QinghaiTV": "青海卫视",
    "NingxiaSatelliteChannel": "宁夏卫视", "KangbaTV": "康巴卫视", "YanbianSatelliteTV": "延边卫视",
    "BingtuanSatelliteTV": "兵团卫视", "DragonTV": "东方卫视", "GuangdongSatelliteTV": "广东卫视",
    "HubeiTV": "湖北卫视", "HenanTV": "河南卫视", "ChongqingTV": "重庆卫视",
    "XinjiangTV": "新疆卫视", "XizangTV": "西藏卫视", "GansuTV": "甘肃卫视", "ShaanxiTV": "陕西卫视",
    "ShanxiTV": "山西卫视", "JilinTV": "吉林卫视", "FujianSoutheastTV": "东南卫视",
    "XiamenStarTV": "厦门卫视", "GuangxiTV": "广西卫视", "HainanSatelliteTV": "海南卫视",
}


def fetch(url, n=65536):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.status, r.geturl(), r.read(n)


def parse_m3u(text, default_group=None):
    """返回 [(tvg_id, name, attrs_line, url)]"""
    out, info = [], None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#EXTINF"):
            info = line
        elif line and not line.startswith("#") and info:
            m = re.search(r'tvg-id="([^"]*)"', info)
            tid = (m.group(1) if m else "").split("@")[0]
            name = info.rsplit(",", 1)[1].strip()
            out.append((tid, name, default_group, line))
            info = None
    return out


def clean_name(name):
    return re.sub(r"\s*(\(\d+[pi]\)|\[[^\]]*\])", "", name).strip()


def normalise(name):
    """把各家源里五花八门的台名统一：CCTV1 / CCTV-1 综合 / CCTV-1 HD -> CCTV-1。"""
    n = clean_name(name)
    m = re.match(r"(?i)CCTV[-\s]?(\d+K|\d+\+?|5\+)", n)
    if m:
        return "CCTV-" + m.group(1).upper()
    m = re.search(r"([\u4e00-\u9fff]{2,3}卫视)", n)
    if m:
        return m.group(1)
    return re.sub(r"(?i)\s*(高清|超清|标清|HD|FHD|UHD)$", "", n)


def resolution(name):
    m = re.search(r"\((\d+)[pi]\)", name)
    return int(m.group(1)) if m else 0


def group_for(region, tid, name):
    tid = tid.rsplit(".", 1)[0]  # HunanTV.cn -> HunanTV
    if region == "cn":
        if re.match(r"CCTV\d", tid):
            return "央视"
        if tid in CN_NAMES or "卫视" in name:
            return "卫视"
        return None  # 其他地方台不要
    return REGIONS[region]


def display_name(region, tid, name):
    tid = tid.rsplit(".", 1)[0]
    if region == "cn" and tid in CN_NAMES:
        return CN_NAMES[tid]
    if region == "cn" and tid.startswith("CCTV"):
        n = clean_name(name)
        return n.replace(" Asia", " 亚洲").replace(" Europe", " 欧洲") if " " in n else normalise(n)
    return clean_name(name)


def probe(url):
    """真下载一次：返回 (速率 MiB/s, 首包延迟 s)；不能播返回 None。"""
    try:
        t0 = time.time()
        status, final, body = fetch(url)
        latency = time.time() - t0
        if status != 200:
            return None
        text = body.decode("utf-8", "ignore")
        if "#EXTM3U" not in text:
            return None
        if "#EXT-X-STREAM-INF" in text:  # 主列表：选码率最高的子列表
            subs, bw = [], 0
            for l in text.splitlines():
                l = l.strip()
                if l.startswith("#EXT-X-STREAM-INF"):
                    m = re.search(r"BANDWIDTH=(\d+)", l)
                    bw = int(m.group(1)) if m else 0
                elif l and not l.startswith("#"):
                    subs.append((bw, l))
            sub = max(subs)[1]
            status, final, body = fetch(urllib.parse.urljoin(final, sub))
            text = body.decode("utf-8", "ignore")
            if status != 200 or "#EXTM3U" not in text:
                return None
        segs = [l.strip() for l in text.splitlines() if l.strip() and not l.startswith("#")]
        if not segs:
            return None
        got, t1 = 0, time.time()
        for seg in segs[-2:]:  # 下最新的两个分片，最多 4 MB
            status, _, chunk = fetch(urllib.parse.urljoin(final, seg), 4 * 2**20 - got)
            if status not in (200, 206) or not chunk:
                return None
            got += len(chunk)
            if got >= 4 * 2**20:
                break
        speed = got / 2**20 / max(time.time() - t1, 1e-3)
        return speed, latency
    except Exception:
        return None


def same_stream_key(url):
    """地址只差参数 = 同一路流。"""
    p = urllib.parse.urlsplit(url)
    return (p.netloc.lower(), p.path)


def main():
    candidates = []  # (group, display, tvg_id, res, url)
    for region in REGIONS:
        try:
            text = fetch(LIST_URL.format(region), 10**7)[2].decode("utf-8", "ignore")
        except Exception as e:
            print(f"!! 拿不到 {region} 列表: {e}", file=sys.stderr)
            continue
        for tid, name, _, url in parse_m3u(text):
            if not tid or "Geo-blocked" in name:
                continue
            g = group_for(region, tid, name)
            if g:
                candidates.append((g, display_name(region, tid, name), tid, resolution(name), url))

    # 自己加的源：sources.txt 每行一个 m3u 链接，频道按原名放进「自选」分组
    try:
        for src in open("sources.txt", encoding="utf-8"):
            src = src.strip()
            if not src or src.startswith("#"):
                continue
            try:
                text = fetch(src, 10**7)[2].decode("utf-8", "ignore")
                for tid, name, _, url in parse_m3u(text):
                    n = normalise(name)
                    g = "央视" if n.startswith("CCTV") else "卫视" if n.endswith("卫视") else "自选"
                    candidates.append((g, n, tid or n, resolution(name), url))
            except Exception as e:
                print(f"!! 拿不到 {src}: {e}", file=sys.stderr)
    except FileNotFoundError:
        pass

    # 同一路流（只差参数）只测一次
    seen, urls = set(), []
    for c in candidates:
        k = same_stream_key(c[4])
        if k not in seen:
            seen.add(k)
            urls.append(c[4])
    print(f"候选 {len(candidates)} 条，去掉同一路流后测速 {len(urls)} 条…")
    with cf.ThreadPoolExecutor(32) as ex:
        result = dict(zip(urls, ex.map(probe, urls)))
    alive = {u: r for u, r in result.items() if r}

    # 每个台：按速率排序，同一台服务器只算 1 条，最多留 MAX_PER_CHANNEL 条
    by_channel = {}
    for c in candidates:
        if c[4] in alive:
            by_channel.setdefault((c[0], c[1]), []).append(c)
    best = {}
    for key, cs in by_channel.items():
        cs.sort(key=lambda c: (-alive[c[4]][0], alive[c[4]][1]))
        hosts, keep = set(), []
        for c in cs:
            h = urllib.parse.urlsplit(c[4]).hostname
            if h not in hosts:
                hosts.add(h)
                keep.append(c)
            if len(keep) == MAX_PER_CHANNEL:
                break
        best[key] = keep

    order = ["央视", "卫视", "香港", "澳门", "台湾", "自选"]

    def sort_key(c):
        num = re.search(r"CCTV-?(\d+)", c[1])
        return (order.index(c[0]), int(num.group(1)) if num else 999, c[1])

    header = f'#EXTM3U x-tvg-url="{EPG_URL}"' if EPG_URL else "#EXTM3U"
    lines = [header]
    for chan in sorted(best.values(), key=lambda cs: sort_key(cs[0])):
        for g, name, tid, res, url in chan:  # 同名多条 = APTV 里同一个台的多个源
            lines.append(f'#EXTINF:-1 tvg-name="{name}" group-title="{g}",{name}')
            lines.append(url)
    with open("live.m3u", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    n_out = sum(len(v) for v in best.values())
    print(f"真能播 {len(alive)}/{len(urls)}，输出 {len(best)} 个频道、{n_out} 条源")
    for g in order:
        names = [cs[0][1] for cs in sorted(best.values(), key=lambda cs: sort_key(cs[0])) if cs[0][0] == g]
        if names:
            print(f"  {g}({len(names)}): {'、'.join(names)}")


if __name__ == "__main__":
    main()
