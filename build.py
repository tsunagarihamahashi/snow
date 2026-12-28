"""
Static site build: data/resorts/<id>.json + templates/ -> lp_prototype_<id>.html, index.html

    python build.py            # build everything
    python build.py naeba      # build one resort (and the index)
"""
import hashlib
import json
import re
import sys
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"

env = Environment(
    loader=FileSystemLoader(ROOT / "templates"),
    undefined=StrictUndefined,
    autoescape=False,
    trim_blocks=False,
    lstrip_blocks=False,
)



def asset(name: str) -> str:
    """CSS/JSはサーバー側で7日間キャッシュされるため、中身が変わったらURLも変わるようにする。"""
    data = (ROOT / "assets" / name).read_bytes().replace(b"\r\n", b"\n")
    return f"assets/{name}?v={hashlib.sha256(data).hexdigest()[:8]}"


env.globals["asset"] = asset

# keys the browser-side script needs; everything else stays server-rendered
PAYLOAD_KEYS = ("price", "rental", "weather", "snow", "season", "livecam")


def out_name(rid: str) -> str:
    return f"lp_prototype_{rid}.html"


def load_resort(rid: str) -> dict:
    return json.loads((DATA / "resorts" / f"{rid}.json").read_text(encoding="utf-8"))


# 標準的なリフト輸送力（人/時）。公式値がある場合は capacity_official を優先
LIFT_CAPACITY = {"gondola": 2000, "ropeway": 1000, "quad": 2400, "triple": 1800, "pair": 1200, "single": 600}
LIFT_LABEL = {"gondola": "ゴンドラ", "ropeway": "ロープウェイ", "quad": "クワッド", "triple": "トリプル", "pair": "ペア", "single": "シングル"}


def crowd_index(all_resorts: dict) -> dict:
    """混雑しにくさ: 滑走面の余裕(㎡/台)とリフトの余裕(人時/台)を算出し、対象ゲレンデ内で順位付けする。"""
    rows = {}
    for rid, r in all_resorts.items():
        c = r.get("crowd")
        if not c or c.get("exclude"):
            continue
        cap = c.get("capacity_official") or sum(LIFT_CAPACITY[k] * n for k, n in c["lifts"].items())
        rows[rid] = {"slope": c["area_ha"] * 10000 / c["parking"], "lift": cap / c["parking"], "capacity": cap}
    n = len(rows)
    for i, k in enumerate(sorted(rows, key=lambda k: -rows[k]["slope"]), 1):
        rows[k]["slope_rank"] = i
    for i, k in enumerate(sorted(rows, key=lambda k: -rows[k]["lift"]), 1):
        rows[k]["lift_rank"] = i
    by_total = sorted(rows, key=lambda k: (rows[k]["slope_rank"] + rows[k]["lift_rank"], -rows[k]["slope"]))
    for i, k in enumerate(by_total, 1):
        rows[k]["total_rank"] = i
        rows[k]["n"] = n
        rows[k]["tier"] = "good" if i <= n / 3 else ("mid" if i <= 2 * n / 3 else "low")
    return rows


def inject_crowd_stats(r: dict, idx: dict):
    c = r.get("crowd")
    if not c:
        return
    if c.get("exclude"):
        # 指標が出せない場合も項目自体は残し、「算出不可」と理由を示す
        r["scale"]["stats"] += [
            {"num": "算出不可", "num_unit": None, "unit": "ゲレンデの余裕 ㎡/台<br>（総面積÷駐車場台数）",
             "wide": False, "tier": None, "idx_tag": "算出対象外", "na": True},
            {"num": "算出不可", "num_unit": None, "unit": "リフトの余裕 人時/台<br>（輸送力÷駐車場台数）",
             "wide": False, "tier": None, "idx_tag": "算出対象外", "na": True},
            {"num": "算出不可", "num_unit": None, "unit": "混雑しにくさ 総合（ゲレンデとリフトの順位平均）",
             "wide": True, "tier": None, "idx_tag": "算出対象外", "na": True},
        ]
        r["scale"]["crowd_note"] = f"混雑しにくさ指標：{c['exclude']}。"
        return
    x = idx[r["id"]]
    lifts = "・".join(f"{LIFT_LABEL[k]}{n}" for k, n in c["lifts"].items() if n)
    cap_src = "公式発表値" if c.get("capacity_official") else f"{lifts}の標準値から推定"
    r["scale"]["stats"] += [
        {"num": f"{x['slope']:,.0f}", "num_unit": None, "unit": "ゲレンデの余裕 ㎡/台<br>（総面積÷駐車場台数）",
         "wide": False, "tier": None, "idx_tag": f"{x['n']}件中{x['slope_rank']}位"},
        {"num": f"{x['lift']:,.1f}", "num_unit": None, "unit": f"リフトの余裕 人時/台<br>（輸送力{x['capacity']:,}人/時÷駐車場台数）",
         "wide": False, "tier": None, "idx_tag": f"{x['n']}件中{x['lift_rank']}位"},
        {"num": f"{x['total_rank']}", "num_unit": f"位 / {x['n']}件", "unit": "混雑しにくさ 総合（ゲレンデとリフトの順位平均）",
         "wide": True, "tier": x["tier"], "idx_tag": None},
    ]
    est = f"（{c['note']}）" if c.get("estimated") else ""
    r["scale"]["crowd_note"] = (
        f"混雑しにくさは駐車場台数を来場者数の代理指標として算出した参考値。輸送力は{cap_src}{est}。"
        f"順位は算出対象{x['n']}ゲレンデ中。"
    )


def even_out_stat_grid(stats: list):
    """2列グリッドで空セルが出ないよう、奇数個並んだ通常セルの最後を全幅にする。"""
    run = []
    for s in stats + [{"wide": True}]:
        if s.get("wide"):
            if len(run) % 2 == 1:
                run[-1]["wide"] = True
            run = []
        else:
            run.append(s)


def price_range(r: dict) -> dict:
    """大人1日券（窓口の一般価格）の最安〜最高。料金セクションと同じデータから出すので食い違わない。"""
    p, keys = r["price"], r["facets"]["price_options"]
    if p["mode"] == "toggle":
        vals = [p["price_table"][k]["adult"] for k in keys]
    elif p["mode"] == "flat":
        vals = [p["prices"]["adult"]]
    else:
        ticket = next(t for t in p["ticket_types"] if t["id"] == keys)
        cat = next(c for c in ticket["categories"] if c["key"] == "adult")
        vals = [cat["prices"]["madoguchi"]]
    lo, hi = min(vals), max(vals)
    return {"lo": lo, "hi": hi, "text": f"¥{lo:,}" if lo == hi else f"¥{lo:,}〜{hi:,}"}


def longest_run(r: dict):
    """規模欄の「最長滑走」を m の数値で返す。載せていないゲレンデは None。"""
    for s in r["scale"]["stats"]:
        if s["unit"].startswith(("最長滑走", "最長コース")):
            return int(re.sub(r"\D", "", s["num"]))
    return None


def tags(r: dict) -> list:
    f, out = r["facets"], []
    if f["ski_only"]:
        out.append("スキーヤー専用")
    if f["night"]:
        out.append("ナイター" + ("" if f["night"] == "あり" else f"（{f['night']}）"))
    if f["onsen"]:
        out.append(f"温泉（{f['onsen']}）")
    if f["kids_free"]:
        out.append("小学生以下リフト無料")
    if f["park_free"]:
        out.append("駐車場無料")
    return out


CAVEAT = re.compile("参考|2025-26|未確認|推定|休業|中止|要予約")


def split_note(text):
    """長い注記を「最初の一文」と「残り」に分ける。

    料金が前シーズン値であるなど、読み落とすと困る但し書きが残り側に入る場合は分けない。
    """
    if not text:
        return "", ""
    plain = re.sub(r"<[^>]+>", "", text)
    i = text.find("。") + 1
    head, rest = text[:i], text[i:].strip()
    if len(plain) <= 90 or not i or len(rest) < 30 or CAVEAT.search(rest) or head.count("<") % 2 or head.count("<a") != head.count("</a"):
        return text, ""
    return head, rest


env.filters["split_note"] = split_note


def build_resort(rid: str, idx: dict) -> Path:
    r = load_resort(rid)
    inject_crowd_stats(r, idx)
    even_out_stat_grid(r["scale"]["stats"])
    payload = {k: r[k] for k in PAYLOAD_KEYS}
    html = env.get_template("resort.html.j2").render(r=r, payload=payload, price=price_range(r), tags=tags(r))
    out = ROOT / out_name(rid)
    out.write_text(html, encoding="utf-8", newline="\n")
    return out


def group_by_pref(site: dict, idx: dict) -> list:
    """都道府県ごとにまとめる。都道府県の並び順・県内の並び順は site.json の並び順に従う。"""
    groups = {}
    for rid in site["resorts"]:
        r = load_resort(rid)
        pref = re.match(r"..[都道府県]|...[都道府県]", r["pref"]).group()
        area = r["eyebrow"].split("/", 1)[1].strip() if "/" in r["eyebrow"] else ""
        groups.setdefault(pref, []).append({
            "id": rid, "name": r["name"], "out": out_name(rid), "area": area, "pref": pref,
            "f": r["facets"], "tags": tags(r), "price": price_range(r), "run": longest_run(r),
            "rank": idx[rid]["total_rank"] if rid in idx else None,
            "cam": r["livecam"]["type"] != "linkout", "season": r["season"], "snow_key": r["snow"]["key"],
        })
    return [{"pref": p, "items": items} for p, items in groups.items()]


def build_index(site: dict, idx: dict) -> Path:
    groups = group_by_pref(site, idx)
    total = sum(len(g["items"]) for g in groups)
    html = env.get_template("index.html.j2").render(site=site, groups=groups, total=total)
    out = ROOT / "index.html"
    out.write_text(html, encoding="utf-8", newline="\n")
    return out


def main(argv):
    site = json.loads((DATA / "site.json").read_text(encoding="utf-8"))
    idx = crowd_index({rid: load_resort(rid) for rid in site["resorts"]})
    targets = argv or site["resorts"]
    for rid in targets:
        print("built", build_resort(rid, idx).name)
    print("built", build_index(site, idx).name)


if __name__ == "__main__":
    main(sys.argv[1:])
