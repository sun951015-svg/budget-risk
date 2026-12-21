"""月底會不會破產？— 超支風險模型

方法：集體風險模型（frequency–severity）＋ 蒙地卡羅模擬
    月底總支出 = 已花金額 + Σ(剩餘每天的日常支出) + Σ(大額支出)
    日常支出：從歷史的某一天隨機抽一整天（bootstrap），保留真實波動
    大額支出：每天發生次數 ~ Poisson(λ)，金額從歷史大額中隨機抽
              分成「必要」（學費、房租、醫療…）與「非必要」兩組
    參數不確定性：λ 本身也是估出來的，每條路徑先抽 λ ~ Gamma(次數 + 1/2, 天數)（Poisson–Gamma）
"""

import re
from math import comb
from dataclasses import dataclass

import numpy as np
import pandas as pd

BIG = 500                          # 單筆 >= $500 視為大額支出
N_SIM = 10_000                     # 每次模擬的次數
MAIN = ["早餐", "午餐", "晚餐"]     # 正餐（宵夜不算正餐）
SNACK = ["點心", "宵夜"]            # 可以少買的
ESS = "學費|學雜費|房租|租金|押金|一押|居住|醫療|看診|掛號|保險|電信|電話費|水電|手續費"
COMMUTE = "通勤|交通"
rng = np.random.default_rng()
# 參數不確定性：大額發生率 λ 是從有限的天數估出來的，不是確定的值。
# True 時每條模擬路徑先從後驗分配 λ ~ Gamma(次數 + 1/2, 天數) 抽一個 λ（Poisson–Gamma，Jeffreys 先驗），再抽每天的次數。
PARAM_UNC = True
PRIOR_SHAPE = 0.5
# 平日、週末分開：True 時週末那幾天只從過去的週末抽，大額發生率也分平日、週末各自估
WEEKPART = False


def var_tvar(x, level):
    """精算的風險衡量。VaR：level 分位數（有 level 的機率不會超過它）；
    TVaR：超過 VaR 的那些情況的平均（最糟的 1-level 平均花多少）。"""
    x = np.asarray(x, float)
    v = float(np.quantile(x, level))
    return v, float(x[x >= v].mean())


def place_name(n):
    n = re.sub(r"[（）()\[\]#*]", "", str(n)).strip()
    return re.sub(r"\s*(早午餐|早餐|午餐|晚餐|宵夜|中餐)$", "", n).strip()


@dataclass
class Model:
    days: pd.DatetimeIndex
    small: pd.DataFrame
    opt: np.ndarray        # 非必要大額的金額
    ess: np.ndarray        # 必要大額的金額
    lam_opt: float         # 非必要大額每天發生率
    lam_ess: float         # 必要大額每天發生率
    we_opt: int = 0        # 非必要大額裡，發生在週末的筆數
    we_ess: int = 0        # 必要大額裡，發生在週末的筆數

    @property
    def big(self):
        return np.concatenate([self.opt, self.ess])

    @property
    def lam(self):
        return self.lam_opt + self.lam_ess


class Ledger:
    """一本記帳資料。欄位：date, amount, category, type（早餐/午餐/晚餐/宵夜/點心/空白）, note"""

    def __init__(self, df: pd.DataFrame, start=None, param_unc=None, weekpart=None):
        self.unc = PARAM_UNC if param_unc is None else param_unc   # 要不要考慮參數不確定性
        self.wp = WEEKPART if weekpart is None else weekpart       # 要不要平日、週末分開
        df = df.copy()
        for c in ["category", "type", "note"]:
            df[c] = df[c].fillna("").astype(str) if c in df else ""
        df["date"] = pd.to_datetime(df["date"])
        self.df = df[df["amount"] > 0].sort_values("date").reset_index(drop=True)
        first = self.df["date"].min()
        self.train_from = max(pd.Timestamp(start), first) if start else first
        self.as_of = self.df["date"].max()
        self.month_start = self.as_of.replace(day=1)
        self.month_end = self.month_start + pd.offsets.MonthEnd(0)
        self.D = (self.month_end - self.as_of).days                    # 本月剩幾天
        this_month = self.df[self.df["date"] >= self.month_start]
        self.base = float(this_month["amount"].sum())                  # 本月已花
        self.model = self.fit(self.train_from, self.as_of)

    # ---------- 模型 ----------
    def fit(self, start, end):
        w = self.df[(self.df["date"] >= start) & (self.df["date"] <= end)]
        days = pd.date_range(start, end)
        big = w[w["amount"] >= BIG]
        ess = big["category"].str.contains(ESS) | big["note"].str.contains(ESS)
        we = big["date"].dt.dayofweek >= 5
        return Model(days, w[w["amount"] < BIG],
                     big.loc[~ess, "amount"].to_numpy(float), big.loc[ess, "amount"].to_numpy(float),
                     (~ess).sum() / len(days), ess.sum() / len(days), int((we & ~ess).sum()), int((we & ess).sum()))

    @staticmethod
    def day_totals(m: Model, P=None):
        """套用省錢情境 P 後，歷史上每一天的日常支出總額。
        P = {"cap": {"晚餐": 180}, "skip": {"宵夜": 1}, "commute": .5,
             "catMul": {"生活用品": .8}, "noteCut": {"麥當勞": .5}, "freq": .5}"""
        P = P or {}
        s = m.small
        a = s["amount"].astype(float).copy()
        for meal, cap in P.get("cap", {}).items():
            a[s["type"] == meal] = np.minimum(a[s["type"] == meal], cap)
        for kind, frac in P.get("skip", {}).items():
            a[s["type"] == kind] *= 1 - frac
        a[s["category"].str.contains(COMMUTE)] *= P.get("commute", 1)
        for cat, mul in P.get("catMul", {}).items():
            a[s["category"] == cat] *= mul
        if P.get("noteCut"):
            key = s["note"].map(lambda n: place_name(n).lower())
            for k, frac in P["noteCut"].items():
                a[key == k] *= 1 - frac
        return a.groupby(s["date"]).sum().reindex(m.days, fill_value=0).to_numpy()

    def weekend(self, m: Model, first, D):
        """要模擬的 D 天裡，哪幾天是週末（不分平日週末、或歷史裡沒有週末時回傳 None）。"""
        if not self.wp or first is None:
            return None
        hist = m.days.dayofweek >= 5
        if hist.all() or not hist.any():
            return None
        return pd.date_range(first, periods=D).dayofweek.to_numpy() >= 5

    def routine(self, m: Model, totals, n, D, wk):
        """抽 n×D 天的日常支出。wk 不是 None 時，週末只從過去的週末抽，平日只從平日抽。"""
        if wk is None:
            return rng.choice(totals, size=(n, D))
        hist = m.days.dayofweek >= 5
        return np.where(wk, rng.choice(totals[hist], size=(n, D)), rng.choice(totals[~hist], size=(n, D)))

    def simulate(self, m: Model, base, D, P=None, n=N_SIM, first=None):
        """模擬 n 條「剩下 D 天」的累積支出路徑，回傳 n×D 矩陣。first 是要模擬的第一天（平日週末分開時用）。"""
        P = P or {}
        if D <= 0:
            return np.full((n, 1), float(base))
        wk = self.weekend(m, first, D)
        routine = self.routine(m, self.day_totals(m, P), n, D, wk)
        return base + np.cumsum(routine + self.big_days(m, n, D, P.get("freq", 1), self.unc, wk), axis=1)

    @staticmethod
    def big_days(m: Model, n, D, freq=1, unc=False, wk=None):
        """模擬 n 條路徑、每天的大額支出總額（n×D）。freq 是非必要大額發生率的倍數。
        wk 不是 None 時，平日和週末的發生率分開估（各自用平日、週末的筆數÷天數）。"""
        big_day = np.zeros((n, D))
        T = len(m.days)
        T_we = int((m.days.dayofweek >= 5).sum())
        for pool, lam, n_we, f in ((m.opt, m.lam_opt * freq, m.we_opt, freq), (m.ess, m.lam_ess, m.we_ess, 1)):
            if len(pool) and lam > 0:
                if wk is not None:                                      # 平日、週末各一個 λ
                    rate = lambda c, t: (rng.gamma(c + PRIOR_SHAPE, 1 / t, size=(n, 1)) if unc else c / t) * f
                    lam = np.where(wk, rate(n_we, T_we), rate(len(pool) - n_we, T - T_we))
                elif unc:                                               # 每條路徑各自的 λ
                    lam = rng.gamma(len(pool) + PRIOR_SHAPE, 1 / T, size=(n, 1)) * (lam * T / len(pool))
                k = rng.poisson(lam, size=(n, D))                       # 每天發生幾次大額
                kmax = int(k.max())
                if kmax:
                    draws = rng.choice(pool, size=(n, D, kmax))
                    big_day += (draws * (np.arange(kmax) < k[..., None])).sum(axis=-1)
        return big_day

    def solve_cap(self, budget, target, freq=1, n=N_SIM):
        """反推：剩下的每一天，日常支出（單筆 < $500）最多花多少，超支機率才會 ≤ target。
        做法：模擬一次 n 條路徑，再對「每天上限」做二分搜尋（上限越高機率越高）。
        回傳 {"status": "ok"／"none"／"impossible", "cap": 每天上限, "now": 現在平均每天, "prob": 達成的機率}"""
        m, D = self.model, self.D
        days = self.day_totals(m)
        now = float(days.mean())
        if D <= 0 or not len(days):
            return {"status": "impossible", "cap": None, "now": now, "prob": None}
        wk = self.weekend(m, self.as_of + pd.Timedelta(days=1), D)
        routine = self.routine(m, days, n, D, wk)
        room = budget - self.base - self.big_days(m, n, D, freq, self.unc, wk).sum(axis=1)   # 每條路徑留給日常支出的錢
        prob = lambda x: float((np.minimum(routine, x).sum(axis=1) > room).mean())
        hi = float(days.max())
        if prob(hi) <= target:                                  # 不用省就已經達標
            return {"status": "none", "cap": None, "now": now, "prob": prob(hi)}
        if prob(0) > target:                                    # 一毛都不花也達不到
            return {"status": "impossible", "cap": None, "now": now, "prob": prob(0)}
        lo = 0.0
        for _ in range(40):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if prob(mid) <= target else (lo, mid)
        cap = float(np.floor(lo))
        return {"status": "ok", "cap": cap, "now": now, "prob": prob(cap),
                "cut": now - float(np.minimum(days, cap).mean())}   # 平均每天要少花多少

    # ---------- 給網頁用的結果 ----------
    def run(self, budget, P=None):
        paths = self.simulate(self.model, self.base, self.D, P, first=self.as_of + pd.Timedelta(days=1))
        final = paths[:, -1]
        band = np.percentile(paths, [5, 50, 95], axis=0)
        over = np.nonzero(band[1] > budget)[0]
        return {
            "prob": float((final > budget).mean()),
            "p5": float(np.percentile(final, 5)), "p50": float(np.median(final)),
            "p95": float(np.percentile(final, 95)),
            "final": final, "band": band if self.D > 0 else None,
            "over_day": int(self.as_of.day + over[0] + 1) if len(over) else None,
            "allow": (budget - self.base) / self.D if self.D > 0 else 0.0,
        }

    def next_month(self, P=None, n=N_SIM):
        """模擬下個月整個月（從 $0 開始）的總支出，回傳 (月份第一天, n 個月底總額)。"""
        first = self.month_end + pd.Timedelta(days=1)
        return first, self.simulate(self.model, 0.0, first.days_in_month, P, n, first)[:, -1]

    def actual_cum(self):
        w = self.df[self.df["date"] >= self.month_start]
        return (w.groupby("date")["amount"].sum()
                .reindex(pd.date_range(self.month_start, self.as_of), fill_value=0).cumsum())

    def stats(self):
        m = self.model
        return {"daily": float(self.day_totals(m).mean()), "lam": m.lam,
                "sev": float(m.big.mean()) if len(m.big) else 0.0}

    def weekpart_stats(self):
        """平日、週末的花費差多少。p 是「平日週末其實一樣，只是碰巧」時，
        週末大額筆數至少這麼多的機率（二項分配，單尾）。"""
        m = self.model
        we = m.days.dayofweek >= 5
        d = self.day_totals(m)
        n_big, k_we, p_we = len(m.big), m.we_opt + m.we_ess, we.mean()
        p = sum(comb(n_big, i) * p_we ** i * (1 - p_we) ** (n_big - i) for i in range(k_we, n_big + 1))
        return {"days_wd": int((~we).sum()), "days_we": int(we.sum()),
                "small_wd": float(d[~we].mean()) if (~we).any() else 0.0, "small_we": float(d[we].mean()) if we.any() else 0.0,
                "big_wd": n_big - k_we, "big_we": k_we, "p": float(p)}

    def saving(self, P):
        """某個策略平均每 30 天能省多少（期望值，不用模擬）。"""
        m = self.model
        sev = m.opt.mean() if len(m.opt) else 0
        daily = self.day_totals(m).mean() - self.day_totals(m, P).mean()
        return round((daily + m.lam_opt * sev * (1 - P.get("freq", 1))) * 30)

    def strategies(self):
        """依這本帳的習慣自動產生省錢策略，依每月可省金額排序。"""
        m, n_days = self.model, len(self.model.days)
        per30 = lambda x: x / n_days * 30
        hist = self.df[(self.df["date"] >= self.train_from)]
        w, out = m.small, []
        for meal in MAIN:                                      # 正餐目標＝自己平均的八成
            a = hist.loc[hist["type"] == meal, "amount"]
            if len(a) >= 5:
                target = max(10, round(a.mean() * 0.8 / 10) * 10)
                out.append({"id": "cap-" + meal, "t": f"{meal}從平均 ${a.mean():,.0f} 降到 ${target:,} 以內",
                            "d": f"你過去 {len(a)} 次{meal}，有 {(a > target).sum()} 次超過 ${target:,}。",
                            "P": {"cap": {meal: target}}})
        for kind, label, frac in [("宵夜", "戒宵夜", 1.0), ("點心", "點心、飲料、咖啡減半", 0.5)]:
            a = w.loc[w["type"] == kind, "amount"]
            if len(a) >= 2:
                what = "宵夜" if kind == "宵夜" else "點心飲料"
                out.append({"id": "skip-" + kind, "t": label,
                            "d": f"你平均每月買 {per30(len(a)):.0f} 次{what}，每次約 ${a.mean():,.0f}。",
                            "P": {"skip": {kind: frac}}})
        cm = w[w["category"].str.contains(COMMUTE)]
        if len(cm) >= 3:
            out.append({"id": "commute", "t": "短程改走路或騎 YouBike",
                        "d": f"你平均每月有 {per30(len(cm)):.0f} 筆交通小額支出，兩站以內可以改走路。",
                        "P": {"commute": 0.5}})
        other = w[(w["type"] == "") & ~w["category"].str.contains(COMMUTE) & ~w["category"].str.contains(ESS)]
        for cat, v in other.groupby("category")["amount"].sum().nlargest(2).items():
            if per30(v) >= 300:
                out.append({"id": "cat-" + cat, "t": f"{cat}支出打八折",
                            "d": f"你平均每月在{cat}花 ${per30(v):,.0f}（不含大額），比價或買大包裝就能省。",
                            "P": {"catMul": {cat: 0.8}}})
        key = w["note"].map(lambda n: place_name(n).lower())
        st = w.assign(k=key)[key.str.len() >= 2].groupby("k")["amount"].agg(["count", "sum"])
        st = st[(st["count"] >= 4) & ~st.index.isin(["早餐", "午餐", "晚餐", "宵夜", "點心", "食材", "捷運", "公車"])]
        for k, r in st.nlargest(2, "sum").iterrows():
            out.append({"id": "note-" + k, "t": f"「{k}」少去一半",
                        "d": f"你在這裡消費了 {int(r['count'])} 次，共 ${r['sum']:,.0f}，是最常花錢的地方之一。",
                        "P": {"noteCut": {k: 0.5}}})
        if len(m.opt) >= 2:
            out.append({"id": "big", "t": "非必要的大筆購物少一半",
                        "d": f"扣掉學費、房租、醫療這類必要開銷，你平均每 {1 / m.lam_opt:.1f} 天就有一筆 $500 以上，"
                             f"平均 ${m.opt.mean():,.0f}。先列清單，下個月再買。",
                        "P": {"freq": 0.5}})
        for s in out:
            s["save"] = self.saving(s["P"])
        kept = sorted([s for s in out if s["save"] >= 50], key=lambda s: -s["save"])
        return kept, len(out) - len(kept)

    def backtest(self):
        """站在過去某天，只用當時以前 45 天的資料預測月底，和實際結果比對。"""
        rows, df, first = [], self.df, self.df["date"].min()
        for p in pd.period_range(first, self.as_of, freq="M"):
            m_start, m_end = p.start_time, p.end_time.normalize()
            if m_end > self.as_of:
                continue
            for day in (10, 20):
                cut = m_start + pd.Timedelta(days=day - 1)
                start = max(cut - pd.Timedelta(days=44), first)
                if (cut - start).days + 1 < 21:
                    continue
                base = df.loc[(df["date"] >= m_start) & (df["date"] <= cut), "amount"].sum()
                final = self.simulate(self.fit(start, cut), base, (m_end - cut).days, first=cut + pd.Timedelta(days=1))[:, -1]
                actual = df.loc[(df["date"] >= m_start) & (df["date"] <= m_end), "amount"].sum()
                lo, mid, hi = np.percentile(final, [5, 50, 95])
                rows.append({"站在哪天預測": cut.strftime("%m/%d"), "預測中位數": mid, "90% 下限": lo,
                             "90% 上限": hi, "實際月底": float(actual),
                             "結果": "命中" if lo <= actual <= hi else ("低估" if actual > hi else "高估")})
        return pd.DataFrame(rows)

    def backtest_daily(self, horizon=7, n=4000):
        """擴大回測：每天都站一次，只用當時以前 45 天的資料，預測兩件事：
        「月底」＝這個月最後的總支出（只用已經結束的月份）；「7 天」＝接下來 7 天花多少。
        pit 是「模擬結果裡有幾成 ≤ 實際值」：模型準的話，pit 應該平均分布在 0～1。"""
        rows, df, first = [], self.df, self.df["date"].min()
        spent = lambda a, b: float(df.loc[(df["date"] > a) & (df["date"] <= b), "amount"].sum())
        for cut in pd.date_range(first + pd.Timedelta(days=20), self.as_of):
            m = self.fit(max(cut - pd.Timedelta(days=44), first), cut)
            m_end = cut + pd.offsets.MonthEnd(0)
            if cut < m_end <= self.as_of:
                base = spent(cut.replace(day=1) - pd.Timedelta(days=1), cut)
                f = self.simulate(m, base, (m_end - cut).days, n=n, first=cut + pd.Timedelta(days=1))[:, -1]
                rows.append(("月底", cut, f, spent(cut.replace(day=1) - pd.Timedelta(days=1), m_end)))
            if cut + pd.Timedelta(days=horizon) <= self.as_of:
                f = self.simulate(m, 0.0, horizon, n=n, first=cut + pd.Timedelta(days=1))[:, -1]
                rows.append((f"{horizon} 天", cut, f, spent(cut, cut + pd.Timedelta(days=horizon))))
        out = [{"kind": k, "cut": c, "p5": float(np.percentile(f, 5)), "p50": float(np.median(f)),
                "p95": float(np.percentile(f, 95)), "actual": a, "pit": float((f <= a).mean())}
               for k, c, f, a in rows]
        return pd.DataFrame(out, columns=["kind", "cut", "p5", "p50", "p95", "actual", "pit"])


def coverage(pit, level):
    """「說 level 的區間」實際命中幾成：pit 落在中間 level 那段就算命中。"""
    pit = np.asarray(pit, float)
    return float(((pit >= (1 - level) / 2) & (pit <= (1 + level) / 2)).mean()) if len(pit) else float("nan")
