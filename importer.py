"""智慧匯入：自動辨識編碼、分隔符號、欄位、日期與金額格式，整理成 date, amount, category, type, note。"""

import csv
import datetime as dt
import io
import re

import pandas as pd

RX = {
    "date": re.compile(r"日期|date|時間|time|day|交易日", re.I),
    "amount": re.compile(r"金額|amount|支出|花費|價格|price|cost|money|expense|total|消費|元", re.I),
    "category": re.compile(r"分類|類別|category|類型|種類|class", re.I),
    "note": re.compile(r"備註|note|說明|memo|品項|項目|內容|description|item|名稱|商店|店家|title", re.I),
    "flow": re.compile(r"收支|收入/支出|in/out|收或支|type", re.I),
}
CAT = [
    ("餐食", r"餐|飯|麵|吃|飲|咖啡|茶|便當|麥當勞|肯德基|超商|全家|7-?11|萊爾富|早午|宵夜|點心|零食|水果|麵包|食材|uber ?eats|foodpanda|food|meal|dining|lunch|dinner|breakfast|coffee"),
    ("通勤", r"捷運|公車|uber|計程車|taxi|高鐵|火車|台鐵|youbike|ubike|悠遊卡|加油|停車|車資|交通|bus|metro|mrt|train"),
    ("學習", r"書|課|講義|列印|影印|文具|筆|補習|考試|報名|學費|textbook|course"),
    ("娛樂", r"電影|遊戲|ktv|唱歌|演唱會|netflix|spotify|youtube|steam|娛樂|game|movie"),
    ("運動", r"健身|運動|球|游泳|gym|瑜珈|跑步"),
    ("生活用品", r"日用|衛生紙|洗|牙|保養|乳液|衣|鞋|生活|家用|電信|電話費|網路|剪髮|頭髮"),
]
CAT = [(c, re.compile(p, re.I)) for c, p in CAT]
FOOD = re.compile(r"餐|食|飲|吃|food|meal|dining", re.I)
MEALCAT = re.compile(r"^(早餐|午餐|晚餐|宵夜|正餐|非正餐|點心|食物|飲食|餐|三餐)$")
SUMROW = re.compile(r"合計|總計|小計|本金|剩餘|餘額|total|balance", re.I)


def blank(v):
    return v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() == ""


def to_date(v):
    """回傳 (YYYY-MM-DD, 小時或 None)；看不懂回傳 None。支援西元、民國、各種分隔符號。"""
    if isinstance(v, (dt.datetime, pd.Timestamp)):
        return v.strftime("%Y-%m-%d"), (v.hour or None)
    if isinstance(v, dt.date):
        return v.strftime("%Y-%m-%d"), None
    s = str(v).strip()
    if m := re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})", s):
        y, mo, d = int(m[3]), int(m[1]), int(m[2])
        if mo > 12:
            mo, d = d, mo
    elif m := re.match(r"^(\d{2,4})\s*[/\-.年]\s*(\d{1,2})\s*[/\-.月]\s*(\d{1,2})", s):
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
        if y < 1000:
            y += 1911                                   # 民國年
    elif m := re.match(r"^(\d{4})(\d{2})(\d{2})$", s):
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    else:
        return None
    if not (1 <= mo <= 12 and 1 <= d <= 31 and 1990 <= y <= 2100):
        return None
    t = re.search(r"(\d{1,2}):(\d{2})", s)
    h = int(t[1]) if t else None
    if h is not None and re.search(r"下午|晚上|pm", s, re.I) and h < 12:
        h += 12
    return f"{y}-{mo:02d}-{d:02d}", h


def to_amount(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return None if pd.isna(v) else float(v)
    s = re.sub(r"NT\$|NTD|TWD|\$|元|,|，|\s", "", str(v), flags=re.I)
    s = re.sub(r"^\((.*)\)$", r"-\1", s)
    return float(s) if re.fullmatch(r"[+-]?\d+(\.\d+)?", s) else None


def guess_cols(rows):
    head = [str(c) for c in rows[0]]
    has_head = not any(to_date(c) for c in rows[0]) and any(r.search(c) for c in head for r in RX.values())
    body = rows[1:] if has_head else rows
    n = max(len(r) for r in rows)
    body = [list(r) + [""] * (n - len(r)) for r in body]
    head += [""] * (n - len(head))
    sample = body[:300]

    def stat(f):
        out = []
        for i in range(n):
            v = [r[i] for r in sample if not blank(r[i])]
            k = sum(1 for x in v if f(x))
            out.append((k / len(v) if v else 0, k))
        return out

    dS, aS = stat(lambda x: to_date(x) is not None), stat(lambda x: to_amount(x) is not None)

    def by_name(key, ok):
        if not has_head:
            return None
        return next((i for i in range(n) if RX[key].search(head[i]) and ok(i)), None)

    def best(S, skip):                                  # 可解析的值最多的那欄
        cand = [i for i in range(n) if i != skip and S[i][0] > .5]
        return max(cand, key=lambda i: S[i][1]) if cand else -1

    date = by_name("date", lambda i: dS[i][0] > .5)
    date = best(dS, -1) if date is None else date
    amount = by_name("amount", lambda i: aS[i][0] > .5 and i != date)
    amount = best(aS, date) if amount is None else amount
    text = [i for i in range(n) if i not in (date, amount) and aS[i][0] < .5]
    vals = lambda i: [r[i] for r in body if not blank(r[i])]
    fill = lambda i: len(vals(i)) / max(1, len(body))
    uniq = lambda i: (len(set(map(str, vals(i)))) / len(vals(i))) if vals(i) else 1
    flow = None
    if has_head:
        flow = next((i for i in text if RX["flow"].search(head[i])
                     and any(re.search(r"收入|支出|income|expense", str(r[i]), re.I) for r in body)), None)
    rest = [i for i in text if i != flow and fill(i) >= .1]
    category = by_name("category", lambda i: i in rest)
    if category is None:
        c = sorted([i for i in rest if fill(i) >= .5 and uniq(i) <= .6], key=uniq)
        category = c[0] if c else None
    note = by_name("note", lambda i: i in rest and i != category)
    if note is None:
        c = sorted([i for i in rest if i != category], key=lambda i: -fill(i) * uniq(i))
        note = c[0] if c else None
    return dict(has_head=has_head, head=head, body=body, date=date, amount=amount,
                category=category, note=note, flow=flow)


def meal_type(text, is_food, h):
    if re.search(r"早午餐|午餐|中餐|lunch", text, re.I):
        return "午餐"
    if re.search(r"早餐|breakfast", text, re.I):
        return "早餐"
    if re.search(r"晚餐|dinner", text, re.I):
        return "晚餐"
    if "宵夜" in text:
        return "宵夜"
    if not is_food:
        return ""
    if h is not None:
        if 5 <= h <= 10: return "早餐"
        if 11 <= h <= 14: return "午餐"
        if 17 <= h <= 20: return "晚餐"
        if h >= 21 or h <= 3: return "宵夜"
    return "點心"


def from_rows(rows, sheet="", hint=None):
    rows = [r for r in rows if any(not blank(c) for c in r)]
    if not rows:
        return {"records": [], "refunds": [], "report": None}
    g = guess_cols(rows)
    if hint and hint["date"] == g["date"] and hint["amount"] == g["amount"]:
        g["category"], g["note"] = hint["category"], hint["note"]   # 同一本帳的小工作表沿用大工作表的判斷
    if g["date"] < 0 or g["amount"] < 0:
        return {"records": [], "refunds": [], "report": {"sheet": sheet, "error": "找不到日期欄位" if g["date"] < 0 else "找不到金額欄位"}}
    amts = [a for a in (to_amount(r[g["amount"]]) for r in g["body"]) if a]
    pos_mostly = sum(a < 0 for a in amts) < len(amts) * .7          # 大多正數 → 負數是退款
    out, refunds, skip, last, filled = [], [], dict(date=0, amount=0, income=0, refund=0, summary=0), None, 0
    for r in g["body"]:
        if any(isinstance(c, str) and SUMROW.search(c) for c in r) and not to_date(r[g["date"]]):
            skip["summary"] += 1; continue
        raw = r[g["date"]]
        if blank(raw):
            if not last:
                skip["date"] += 1; continue
            d, filled = last, filled + 1                              # 空白日期沿用上一列
        else:
            d = to_date(raw)
            if not d:
                skip["date"] += 1; continue
            last = d
        a = to_amount(r[g["amount"]])
        if not a:
            skip["amount"] += 1; continue
        if g["flow"] is not None and re.search(r"收入|income", str(r[g["flow"]]), re.I):
            skip["income"] += 1; continue
        if not pos_mostly and a > 0:
            skip["income"] += 1; continue
        note = "" if g["note"] is None or blank(r[g["note"]]) else str(r[g["note"]]).strip()
        cat = "" if g["category"] is None or blank(r[g["category"]]) else re.sub(r"^[#＃\s]+", "", str(r[g["category"]])).strip()
        t = ""
        if MEALCAT.match(cat) or re.search(r"點心|食品|零食", cat):
            t = "點心" if re.search(r"非正餐|點心|食品|零食", cat) else ("宵夜" if cat == "宵夜" else (cat if cat in ("早餐", "午餐", "晚餐") else ""))
            cat = "餐食"
        if not cat or cat == "其他":
            cat = next((c for c, rx in CAT if rx.search(note)), "其他")
        if pos_mostly and a < 0:
            refunds.append({"date": d[0], "amount": -a, "category": cat}); continue
        is_food = bool(FOOD.search(cat)) or (bool(CAT[0][1].search(note)) and g["category"] is None)
        t = t or meal_type(note + " " + cat, is_food, d[1])
        out.append({"date": d[0], "amount": abs(a), "category": cat, "type": t, "note": note})
    name = lambda i: "（沒有）" if i is None or i < 0 else (f"「{g['head'][i]}」" if g["has_head"] else f"第 {i + 1} 欄")
    return {"records": out, "refunds": refunds, "g": g, "report": {
        "sheet": sheet, "date": name(g["date"]), "amount": name(g["amount"]),
        "category": name(g["category"]) if g["category"] is not None else "（沒有，依備註自動判斷）",
        "note": name(g["note"]), "total": len(g["body"]), "skip": skip, "filled": filled}}


def merge(parts):
    ok = [p for p in parts if p["report"] and "error" not in p["report"]]
    records = sorted([r for p in parts for r in p["records"]], key=lambda r: r["date"])
    if not records:
        err = next((p["report"]["error"] for p in parts if p["report"] and "error" in p["report"]), None)
        return {"error": (err + "。請確認有一欄是日期、一欄是金額。") if err else "檔案裡找不到可用的資料。"}
    netted = unmatched = 0
    for f in sorted([f for p in parts for f in p["refunds"]], key=lambda f: f["date"]):
        hit = [r for r in records if r["date"] <= f["date"] and r["amount"] >= f["amount"] and r["category"] == f["category"]]
        if hit:                                                       # 退款從之前同分類的那筆扣掉
            hit[-1]["amount"] -= f["amount"]; netted += 1
        else:
            unmatched += 1
    records = [r for r in records if r["amount"] > 0]
    skip = {k: sum(p["report"]["skip"][k] for p in ok) for k in ok[0]["report"]["skip"]}
    skip["refund"] = unmatched
    R = max(ok, key=lambda p: p["report"]["total"])["report"]
    return {"df": pd.DataFrame(records), "report": {**R, "netted": netted, "skip": skip,
            "sheets": [p["report"]["sheet"] for p in ok if p["report"]["sheet"]],
            "filled": sum(p["report"]["filled"] for p in ok),
            "meals": sum(r["type"] in ("早餐", "午餐", "晚餐") for r in records)}}


def decode(b: bytes):
    for enc in ("utf-8-sig", "big5", "cp950"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            pass
    return b.decode("utf-8", errors="replace")


def split_rows(text):
    sample = "\n".join(text.splitlines()[:8])
    delim = max(["\t", ",", ";", "|"], key=sample.count)
    return [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), delimiter=delim)]


def from_text(text):
    return merge([from_rows(split_rows(text))])


def from_file(name, data: bytes):
    if re.search(r"\.xlsx?$", name, re.I):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
        sheets = [(ws.title, [list(r) for r in ws.iter_rows(values_only=True)]) for ws in wb.worksheets]
        sheets = [(n, [r for r in rows if any(not blank(c) for c in r)]) for n, rows in sheets]
        sheets = [(n, rows) for n, rows in sheets if rows]
        if not sheets:
            return {"error": "檔案裡找不到可用的資料。"}
        hint = guess_cols(max(sheets, key=lambda s: len(s[1]))[1])
        return merge([from_rows(rows, n, hint) for n, rows in sheets])
    return from_text(decode(data))
