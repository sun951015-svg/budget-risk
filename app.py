"""月底會不會破產？— Streamlit 網頁（分析全部由 model.py 的 Python 程式執行）"""

import base64
import html
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import importer
import model
from model import Ledger

HERE = Path(__file__).parent
PINK, PINKD, RED, MINT, COIN, INK = "#ff7aa2", "#e0507e", "#ff4d5e", "#22b884", "#ffc23d", "#1d2340"
DEMO_START = "2026-10-01"
PRESETS = {"照舊": (500, 0, 100), "小省一點": (220, 30, 100), "省錢模式": (160, 70, 60), "極限省錢": (120, 100, 0)}
CTRL = {  # key: (標籤, 預設, 滑桿最小, 滑桿最大, 步距)
    "budget": ("每月預算（元）", 15000, 5000, 30000, 500),
    "cap": ("正餐單價上限（元，500 以上＝不設限）", 500, 50, 500, 10),
    "skip": ("少買點心、飲料、宵夜（%）", 0, 0, 100, 10),
    "freq": ("非必要大額支出發生率（%，100＝跟平常一樣）", 100, 0, 200, 10),
}

st.set_page_config(page_title="月底會不會破產？", page_icon="🐷", layout="wide")
money = lambda x: f"${x:,.0f}"
esc = lambda s: html.escape(str(s))
md = lambda s: str(s).replace("$", "\\$")          # Streamlit 的文字會把 $...$ 當成數學式
pct = lambda p: ">99%" if p > .995 else "<1%" if p < .005 else f"{p:.0%}"


# ---------------- 狀態 ----------------
def init():
    ss = st.session_state
    ss.setdefault("src", "demo")
    for k, (_, v, *_r) in CTRL.items():
        ss.setdefault(k + "_n", v)
        ss.setdefault(k + "_s", v)


def sync(src, dst, key):
    v = st.session_state[src]
    if dst.endswith("_s"):
        _, _, lo, hi, _ = CTRL[key]
        v = min(max(v, lo), hi)
    st.session_state[dst] = v


def apply_preset(name):
    cap, skip, freq = PRESETS[name]
    for k, v in (("cap", cap), ("skip", skip), ("freq", freq)):
        st.session_state[k + "_n"] = st.session_state[k + "_s"] = v
    for k in list(st.session_state):
        if k.startswith("st_"):
            st.session_state[k] = False


def load_upload():
    f = st.session_state.get("up")
    if f is None:
        return
    try:
        r = importer.from_file(f.name, f.getvalue())
    except Exception as e:  # noqa: BLE001
        r = {"error": f"讀取失敗：{e}"}
    use_import(r)


def load_paste():
    t = st.session_state.get("paste", "").strip()
    if t:
        use_import(importer.from_text(t))


def use_import(r):
    ss = st.session_state
    if "error" in r:
        ss["import_msg"] = ("err", r["error"]); return
    if len(r["df"]) < 14:
        ss["import_msg"] = ("err", f"有效資料只有 {len(r['df'])} 筆，至少需要 14 筆。"); return
    ss["user_df"], ss["src"], ss["import_msg"] = r["df"], "user", ("ok", r["report"])


def back_to_demo():
    st.session_state["src"] = "demo"
    st.session_state.pop("import_msg", None)


init()
ss = st.session_state


@st.cache_data(show_spinner=False)
def demo_df():
    return pd.read_csv(HERE / "data.csv", dtype={"type": str}).fillna("")


@st.cache_data(show_spinner="分析你的記帳資料中…")
def analyse(df, start):
    model.rng = np.random.default_rng(7)
    L = Ledger(df, start)
    out = L.backtest(), L.strategies(), L.stats(), L.backtest_daily()
    model.rng = np.random.default_rng(7)
    try:                                                                  # 對照組：λ 當成確定的值
        old = Ledger(df, start, param_unc=False).backtest_daily()
    except Exception as e:                                                # 對照組失敗不影響主要結果
        old = f"{type(e).__name__}: {e}"
    model.rng = np.random.default_rng(7)
    try:                                                                  # 對照組：平日、週末分開算
        wp = Ledger(df, start, weekpart=True).backtest_daily()
    except Exception as e:
        wp = f"{type(e).__name__}: {e}"
    return *out, old, wp


df, start = (demo_df(), DEMO_START) if ss["src"] == "demo" else (ss["user_df"], None)
L = Ledger(df, start)
bt, (strats, hidden), stats, btd, btd_old, btd_wp = analyse(df, start)
has_old = isinstance(btd_old, pd.DataFrame)          # 對照組有沒有算成功

# ---------------- 組合情境 ----------------
budget = max(1, ss["budget_n"])
P = {"cap": {}, "skip": {}, "commute": 1, "freq": max(0, ss["freq_n"]) / 100, "catMul": {}, "noteCut": {}}
if ss["cap_n"] < 500:
    P["cap"] = {k: max(0, ss["cap_n"]) for k in model.MAIN}
sk = min(100, max(0, ss["skip_n"])) / 100
P["skip"] = {"點心": sk, "宵夜": sk}
chosen = [s for s in strats if ss.get("st_" + s["id"])]
SP = {"cap": {}, "skip": {}, "commute": 1, "freq": 1, "catMul": {}, "noteCut": {}}
for s in chosen:
    for tgt in (P, SP):
        for k, v in s["P"].get("cap", {}).items():
            tgt["cap"][k] = min(tgt["cap"].get(k, np.inf), v)
        for k, v in s["P"].get("skip", {}).items():
            tgt["skip"][k] = max(tgt["skip"].get(k, 0), v)
        tgt["commute"] = min(tgt["commute"], s["P"].get("commute", 1))
        tgt["freq"] *= s["P"].get("freq", 1)
        for k, v in s["P"].get("catMul", {}).items():
            tgt["catMul"][k] = min(tgt["catMul"].get(k, 1), v)
        for k, v in s["P"].get("noteCut", {}).items():
            tgt["noteCut"][k] = max(tgt["noteCut"].get(k, 0), v)
is_base = ss["cap_n"] >= 500 and ss["skip_n"] == 0 and ss["freq_n"] == 100 and not chosen

model.rng = np.random.default_rng(2026)           # 固定亂數種子：同樣的設定得到同樣的結果
res = L.run(budget, P)
model.rng = np.random.default_rng(2026)
base_prob = res["prob"] if is_base else L.run(budget)["prob"]
p, mo, day = res["prob"], L.as_of.month, L.as_of.day
mood = next(m for m in [(.2, "happy", "存得住！"), (.5, "ok", "應該還行～"), (.8, "worry", "有點危險…"), (2, "broke", "我要破產了！")] if p < m[0])

# ---------------- 樣式 ----------------
st.html(f"""<style>
@import url('https://fonts.googleapis.com/css2?family=Fredoka:wght@500;600;700&family=Noto+Sans+TC:wght@400;500;700;900&display=swap');
html,body,[class*="css"],.stMarkdown,.stApp{{font-family:"Noto Sans TC",sans-serif}}
.block-container{{max-width:1240px;padding-top:3.5rem}}
h2{{font-weight:900!important}}
.num{{font-family:Fredoka,"Noto Sans TC",sans-serif;font-variant-numeric:tabular-nums}}
.band{{background:#ffe1ea;border-radius:24px;padding:26px 28px;color:{INK};container:band/inline-size}}  /* 版面跟著粉紅區的寬度變，不是視窗寬度 */
.hd{{display:grid;grid-template-columns:minmax(0,1fr) 280px;gap:20px;align-items:center}}
@container band (max-width:700px){{.hd{{grid-template-columns:minmax(0,1fr)}}.pigbox{{grid-row:1}}.pig{{max-width:190px}}}}
.kick{{font-size:14px;color:#646a85;margin:0 0 8px}}
.band h1{{font-size:clamp(30px,6.5cqi,50px);line-height:1.1;margin:0 0 10px;font-weight:900;color:{INK};padding:0}}
.band h1 b{{color:{RED}}}.band h1 b.ok{{color:{MINT}}}
.band h1 .nw{{display:inline-block;max-width:100%}}
.figs{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-top:18px;container-type:inline-size}}
.figs div{{background:#fff;border-radius:16px;padding:12px 14px}}
.figs .num{{display:block;font-size:clamp(18px,5.4cqi,34px);font-weight:700;line-height:1.1;white-space:nowrap}}  /* 跟著卡片區的寬度縮放，左邊目錄打開時也放得下 */
.figs small{{color:#646a85;font-size:13px}}
@container band (max-width:700px){{.figs{{grid-template-columns:repeat(2,minmax(0,1fr))}}.figs .num{{font-size:clamp(20px,9cqi,30px)}}}}
.bubble{{background:#fff;color:{INK}}}.bubble::after{{border-top-color:#fff}}
{(HERE / "pig.css").read_text(encoding="utf-8")}
.lead{{color:#646a85;max-width:70ch}}
.prob{{font-size:clamp(56px,8vw,96px);font-weight:700;line-height:1;color:{RED}}}.prob.ok{{color:{MINT}}}
.cmp{{background:#f6f4fb;border-radius:14px;padding:12px 14px;margin:10px 0;color:{INK}}}
.sumbar{{display:flex;flex-wrap:wrap;gap:10px 28px;background:#ffe1ea;border-radius:16px;padding:14px 18px;color:{INK}}}
.sumbar .num{{font-size:30px;font-weight:700}}.sumbar small{{display:block;color:#646a85}}
.save{{color:{PINKD};font-weight:700;font-family:Fredoka,"Noto Sans TC",sans-serif}}
.best{{background:{PINK};color:#fff;font-size:12px;border-radius:8px;padding:1px 8px}}
.cal{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:24px}}
.grid{{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:4px}}
.grid b{{font-size:12px;color:#646a85;text-align:center;font-weight:500}}
.grid i{{aspect-ratio:1;border-radius:8px;font-style:normal;font-size:11px;padding:3px 5px;display:flex;color:{INK}}}
.grid i.big::after{{content:"";width:9px;height:9px;border-radius:50%;background:{COIN};border:1.5px solid #e0a21c;margin-left:auto}}
.rows div{{display:grid;grid-template-columns:96px 44px minmax(0,1fr) 76px;gap:8px;align-items:center;font-size:14px;color:#646a85;margin-bottom:4px}}
.rows i{{display:block;height:12px;border-radius:6px;background:{PINK}}}.rows .num,.meals .num{{text-align:right;color:{INK}}}
.meals div{{display:grid;grid-template-columns:44px minmax(0,1fr) 120px;gap:8px;align-items:center;margin-bottom:10px}}
.meals i{{display:block;height:22px;border-radius:11px;background:{COIN}}}
.steps{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}}
@media(max-width:900px){{.steps{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}
.steps div,.biz div{{background:#f6f4fb;border-radius:16px;padding:16px;color:{INK}}}
.steps i{{display:grid;place-items:center;width:34px;height:34px;border-radius:50%;background:{PINK};color:#fff;font-style:normal;font-weight:700;margin-bottom:8px}}
.steps b,.biz b{{display:block;margin-bottom:4px}}.steps span,.biz p{{color:#646a85;font-size:14px;margin:0}}
.biz{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}}
@media(max-width:840px){{.biz{{grid-template-columns:minmax(0,1fr)}}}}
.tag{{padding:2px 10px;border-radius:10px;font-weight:700;font-size:13px}}
.hit{{background:#d5f3e8;color:{MINT}}}.miss{{background:#ffe0e3;color:{RED}}}
table.bt{{border-collapse:collapse;width:100%}}table.bt td,table.bt th{{padding:9px 10px 9px 0;border-bottom:1px solid #e6e4ef;text-align:left}}
table.bt .r{{text-align:right}}
.solve{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}}
@media(max-width:840px){{.solve{{grid-template-columns:minmax(0,1fr)}}}}
.solve div{{background:#f6f4fb;border-radius:16px;padding:16px 18px;color:{INK}}}
.solve b{{display:block;margin-bottom:6px}}.solve .num{{display:block;font-size:clamp(34px,4vw,46px);font-weight:700;line-height:1.1;color:{PINKD}}}
.solve p{{color:#646a85;font-size:14px;margin:6px 0 0}}.solve .no{{color:{RED};font-size:22px}}
.solve.three{{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:840px){{.solve.three{{grid-template-columns:minmax(0,1fr)}}}}
</style>""")

# ---------------- 左邊的目錄 ----------------
TOC = [("trend", "這個月的走勢"), ("sim", "拉拉看：模擬器"), ("solve", "反推：每天能花多少"),
       ("var", "下個月預算（VaR／TVaR）"), ("tips", "專屬省錢策略"), ("calendar", "消費月曆"),
       ("category", "分類與每餐"), ("method", "電腦怎麼算"), ("backtest", "回測：準不準"),
       ("biz", "商業模式"), ("upload", "換成你的資料")]
with st.sidebar:
    st.markdown("### 目錄")
    st.markdown("\n".join(f"- [{label}](#{a})" for a, label in TOC))
# 手機上目錄會蓋住整頁：點了連結之後自動收起來
st.html("""<script>
document.addEventListener("click", e => {
  const a = e.target.closest('[data-testid="stSidebar"] a[href^="#"]');
  if (a && window.innerWidth < 768)
    setTimeout(() => document.querySelector('[data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] button')?.click(), 300);
});
</script>""", unsafe_allow_javascript=True)

# ---------------- 頁首：標題＋小豬 ----------------
# 小豬是 SVG 圖：表情與動畫的 CSS 寫在圖裡面，用 <img> 顯示
svg = (HERE / "pig.svg").read_text(encoding="utf-8").replace(
    '<svg class="pig m-ok"', f'<svg xmlns="http://www.w3.org/2000/svg" class="pig m-{mood[1]}"', 1)
svg = svg.replace("<defs>", f"<style>{(HERE / 'pig.css').read_text(encoding='utf-8')}</style><defs>", 1)
pig = f'<img class="pig" alt="存錢筒小豬：{mood[2]}" src="data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()}">'
# 標題分成三段，只在段與段之間換行，避免「機率／是 >99%」這種斷法
lead = (f"<span class='nw'>{'照現在的習慣，' if is_base else '這樣調整之後，'}</span><span class='nw'>{mo} 月</span>"
        f"<span class='nw'>超支的機率是 <b class='{'ok' if p < .3 else ''}'>{pct(p)}</b></span>")
src_note = "以你上傳的記帳資料計算" if ss["src"] == "user" else "以一位台大學生的真實記帳資料為例"
st.html(f"""<div class="band"><div class="hd"><div>
<p class="kick">大學生超支風險模擬器 · {src_note} · Python（numpy、pandas）＋ Streamlit</p>
<h1>{lead}</h1>
<p class="kick" style="font-size:15px">把記帳變成精算問題：用「頻率 × 金額」模型，模擬一萬種本月剩下日子的可能，算出超過預算的機率。</p>
<div class="figs">
<div><span class="num">{money(L.base)}</span><small>{mo}/1–{mo}/{day} 已花</small></div>
<div><span class="num">{L.D} 天</span><small>本月剩餘天數</small></div>
<div><span class="num">{money(res['p50'])}</span><small>預測月底總支出</small></div>
<div><span class="num">{money(max(res['allow'], 0))}</span><small>之後每天最多能花</small></div>
</div></div>
<div class="pigbox"><div class="bubble">{mood[2]}</div>{pig}</div></div></div>""")

# ---------------- 走勢圖 ----------------
last = L.month_end.day
act = L.actual_cum()
if L.base > budget:
    fan_title = "本月已經超過預算"
elif res["over_day"]:
    fan_title = f"照這樣下去，預計 {mo}/{res['over_day']} 左右花完預算"
else:
    fan_title = "照這樣下去，月底前大概不會花完預算"
st.subheader(fan_title, anchor="trend")
fig = go.Figure()
xs_act = list(range(1, day + 1))
if res["band"] is not None:
    xs = list(range(day, last + 1))
    lo, md_, hi = ([L.base] + list(b) for b in res["band"])
    fig.add_trace(go.Scatter(x=xs + xs[::-1], y=hi + lo[::-1], fill="toself", fillcolor="rgba(255,122,162,.28)",
                             line=dict(width=0), hoverinfo="skip", name="90% 範圍"))
    fig.add_trace(go.Scatter(x=xs, y=md_, mode="lines", line=dict(color=PINKD, width=2.5, dash="dash"), name="中位數",
                             hovertemplate=f"{mo}/%{{x}}：$%{{y:,.0f}}<extra>中位數</extra>"))
    fig.add_annotation(x=last, y=md_[-1], text=f"月底約 {money(res['p50'])}", showarrow=False, yshift=14,
                       xanchor="right", font=dict(color=PINKD, size=13))
fig.add_trace(go.Scatter(x=xs_act, y=act.to_numpy(), mode="lines", line=dict(color=INK, width=3.5), name="已花",
                         hovertemplate=f"{mo}/%{{x}}：$%{{y:,.0f}}<extra>已花</extra>"))
fig.add_trace(go.Scatter(x=[day], y=[L.base], mode="markers+text", marker=dict(color=INK, size=11),
                         text=[f"已花 {money(L.base)}"], textposition="top left", showlegend=False, hoverinfo="skip"))
fig.add_hline(y=budget, line=dict(color=RED, width=2.5, dash="dash"),
              annotation_text=f"預算 {money(budget)}", annotation_position="top left", annotation_font_color=RED)
if res["over_day"] and L.base <= budget:
    fig.add_trace(go.Scatter(x=[res["over_day"]], y=[budget], mode="markers+text", marker=dict(color=RED, size=13),
                             text=[f"{mo}/{res['over_day']} 爆預算"], textposition="bottom center",
                             textfont=dict(color=RED, size=13), showlegend=False, hoverinfo="skip"))
fig.update_layout(height=330, margin=dict(l=10, r=10, t=10, b=10), showlegend=False, plot_bgcolor="rgba(0,0,0,0)",
                  paper_bgcolor="rgba(0,0,0,0)", xaxis=dict(range=[1, last], tickvals=[1, 5, 10, 15, 20, 25, 30][: last // 5 + 1],
                  ticktext=[f"{mo}/{d}" for d in [1, 5, 10, 15, 20, 25, 30]][: last // 5 + 1], showgrid=False),
                  yaxis=dict(tickprefix="$", tickformat=",.0f", gridcolor="rgba(0,0,0,.08)", rangemode="tozero"))
st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
st.caption("實線是已經花掉的錢；粉紅色區域是模擬出來 90% 會落在的範圍，虛線是中位數；紅色虛線是預算。")

# ---------------- 模擬器 ----------------
st.divider()
st.header("拉拉看：怎麼做才不會超支？", anchor="sim")
st.markdown('<p class="lead">先點一個情境，再用滑桿或直接輸入數字微調。每改一次，Python 就重新跑 10,000 次模擬。</p>', unsafe_allow_html=True)
left, right = st.columns([1, 1.6], gap="large")
with left:
    cols = st.columns(len(PRESETS))
    for c, name in zip(cols, PRESETS):
        c.button(name, on_click=apply_preset, args=(name,), width="stretch")
    for k, (label, _v, lo, hi, step) in CTRL.items():
        st.markdown(f"**{label}**")
        a, b = st.columns([3, 1.3])
        a.slider(label, lo, hi, step=step, key=k + "_s", label_visibility="collapsed",
                 on_change=sync, args=(k + "_s", k + "_n", k))
        b.number_input(label, step=step, key=k + "_n", label_visibility="collapsed",
                       on_change=sync, args=(k + "_n", k + "_s", k))
    st.caption("正餐指早、午、晚餐（宵夜不算）。非必要大額指單筆 $500 以上、不含學費、房租、醫療的支出。")
with right:
    st.html(f'<div style="display:flex;gap:14px;align-items:baseline;flex-wrap:wrap"><span class="prob num {"ok" if p < .3 else ""}">{pct(p)}</span>'
            f'<b>超過 {money(budget)} 預算的機率</b></div>')
    msg = (f"剩下 {L.D} 天，每天最多只能花 {money(res['allow'])}；過去平均每天花 {money(stats['daily'] + stats['lam'] * stats['sev'])}。"
           if res["allow"] > 0 else "預算已經用完了。")
    if not is_base:
        msg += f" 照舊的話超支機率是 {pct(base_prob)}，這樣調整後是 {pct(p)}。"
    st.html(f'<div class="cmp">{esc(msg)}</div>')
    f = res["final"]
    lo_, hi_ = min(np.percentile(f, .2), budget) - 400, max(np.percentile(f, 99.8), budget) + 400
    counts, edges = np.histogram(f, bins=40, range=(lo_, hi_))
    mids = (edges[:-1] + edges[1:]) / 2
    h = go.Figure(go.Bar(x=mids, y=counts, width=(edges[1] - edges[0]) * .85,
                         marker_color=[RED if m > budget else MINT for m in mids],
                         hovertemplate="約 $%{x:,.0f}：%{y} 次<extra></extra>"))
    h.add_vline(x=budget, line=dict(color=INK, width=2, dash="dash"), annotation_text=f"預算 {money(budget)}")
    h.update_layout(height=260, margin=dict(l=0, r=0, t=24, b=0), plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                    xaxis=dict(tickprefix="$", tickformat=",.0f"), yaxis=dict(visible=False), bargap=0)
    st.plotly_chart(h, width="stretch", config={"displayModeBar": False})
    st.caption(f"一萬次模擬的月底總額分布（紅色＝超支）。中位數 {money(res['p50'])}；90% 的情況落在 {money(res['p5'])} 到 {money(res['p95'])} 之間。".replace("$", "\\$"))

# ---------------- 反推：每天最多能花多少 ----------------
st.divider()
st.header("反推：每天最多能花多少，才不會超支？", anchor="solve")
st.html(f'<p class="lead">反過來問：想把超支機率壓到幾 %，剩下的 {L.D} 天，三餐、交通、點心這些日常開銷每天要控制在多少以內？'
        f'預算用上面設定的 {money(budget)}；單筆 $500 以上的大額支出照樣會隨機發生。</p>')
st.slider("目標：超支機率降到（%）以下", 5, 95, 50, step=5, key="target", disabled=L.D <= 0)
tgt = ss["target"] / 100


def solve_card(title, r, note):
    if r["status"] == "none":
        body = f'<span class="num">不用省</span><p>照現在的習慣，超支機率已經在 {pct(r["prob"])}，低於目標。</p>'
    elif r["status"] == "impossible":
        body = (f'<span class="num no">做不到</span><p>就算日常開銷一毛都不花，超支機率還有 {pct(r["prob"])}：'
                f'要先處理大額支出，或調高預算。</p>')
    else:
        if r["cap"] < r["now"] / 4:      # 低到幾乎不吃不喝，要老實說
            note = "這幾乎是不吃不喝，實際上很難做到：重點應該放在大額支出。" + note
        body = (f'<span class="num">每天 {money(r["cap"])} 以內</span>'
                f'<p>你現在平均每天 {money(r["now"])}，平均每天要少花約 {money(r["cut"])}。{note}</p>')
    return f"<div><b>{esc(title)}</b>{body}</div>"


if L.D <= 0:
    st.info("這個月已經是最後一天，沒有剩下的天數可以調整了。")
else:
    model.rng = np.random.default_rng(2026)
    s_keep = L.solve_cap(budget, tgt)
    model.rng = np.random.default_rng(2026)
    s_stop = L.solve_cap(budget, tgt, freq=0)
    st.html('<div class="solve">'
            + solve_card("照現在的大額消費習慣", s_keep, "")
            + solve_card("如果這個月先不買非必要的大東西", s_stop, "學費、房租、醫療這類必要開銷照算。")
            + "</div>")
if L.D > 0 and s_keep["status"] != "none":
    st.caption("算法：用同一批一萬次模擬，試不同的「每天上限」（超過上限的那天就只花到上限），"
               "用二分搜尋找出機率剛好降到目標以下的最高上限。左右兩張卡片差越多，代表大額支出是超支的主因。".replace("$", "\\$"))

# ---------------- 下個月預算：VaR／TVaR ----------------
st.divider()
model.rng = np.random.default_rng(2026)
nm_first, nm = L.next_month()
nm_mo, nm_days = nm_first.month, nm_first.days_in_month
st.header(f"預算該設多少？用精算的 VaR 和 TVaR 看 {nm_mo} 月", anchor="var")
st.html(f'<p class="lead">前面問的是「這個月會不會超支」；這裡換個問法：照你現在的習慣，{nm_mo} 月整個月（{nm_days} 天）預算要設多少才夠安全？'
        f'電腦模擬一萬個 {nm_mo} 月，再用保險公司算準備金的兩個指標來看。</p>')
lvl = st.radio("安全程度", [80, 90, 95, 99], index=1, horizontal=True, key="var_lvl", format_func=lambda a: f"{a}%")
v_, t_ = model.var_tvar(nm, lvl / 100)
full = L.df[(L.df["date"] >= L.train_from) & (L.df["date"] <= L.month_start - pd.Timedelta(days=1))]
full = full.groupby(full["date"].dt.to_period("M"))["amount"].sum()
full = full[[p.start_time >= L.train_from for p in full.index]]          # 只算完整的月份
past = "、".join(f"{p.month} 月 {money(a)}" for p, a in full.tail(3).items())
st.html('<div class="solve three">'
        f'<div><b>平均一個月會花</b><span class="num">{money(nm.mean())}</span>'
        f'<p>一萬次模擬的平均。{("實際上 " + past + "。") if past else ""}</p></div>'
        f'<div><b>VaR {lvl}%：預算至少要設</b><span class="num">{money(v_)}</span>'
        f'<p>{lvl}% 的月份，花費不會超過這個數字。</p></div>'
        f'<div><b>TVaR {lvl}%：真的超支時平均花多少</b><span class="num">{money(t_)}</span>'
        f'<p>最糟的 {100 - lvl}% 月份平均會花到這麼多，比 VaR 再多 {money(t_ - v_)}。</p></div></div>')
p_nm = float((nm > budget).mean())
st.html('<div class="cmp">' + esc(
    f"你現在的預算 {money(budget)}，{nm_mo} 月超支的機率約 {pct(p_nm)}。"
    + (f"要有 {lvl}% 的把握不超支，預算要提高到約 {money(np.ceil(v_ / 100) * 100)}，或用下面的省錢策略把花費降下來。"
       if budget < v_ else f"預算已經高於 VaR {lvl}%，有 {lvl}% 以上的把握不會超支。")) + "</div>")
va, vb = st.columns([1.6, 1], gap="large")
with va:
    lo_, hi_ = np.percentile(nm, .2), np.percentile(nm, 99.8)
    lo_, hi_ = min(lo_, budget) - 400, max(hi_, t_) + 400
    counts, edges = np.histogram(nm, bins=40, range=(lo_, hi_))
    mids = (edges[:-1] + edges[1:]) / 2
    g = go.Figure(go.Bar(x=mids, y=counts, width=(edges[1] - edges[0]) * .85,
                         marker_color=[RED if m >= v_ else PINK for m in mids],
                         hovertemplate="約 $%{x:,.0f}：%{y} 次<extra></extra>"))
    g.add_vline(x=v_, line=dict(color=INK, width=2), annotation_text=f"VaR {money(v_)}", annotation_position="top left")
    g.add_vline(x=t_, line=dict(color=RED, width=2, dash="dash"), annotation_text=f"TVaR {money(t_)}", annotation_position="top right")
    g.add_vline(x=budget, line=dict(color="#9aa0b8", width=2, dash="dot"), annotation_text=f"預算 {money(budget)}",
                annotation_position="bottom right")
    g.update_layout(height=260, margin=dict(l=0, r=0, t=24, b=0), plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                    xaxis=dict(tickprefix="$", tickformat=",.0f"), yaxis=dict(visible=False), bargap=0)
    st.plotly_chart(g, width="stretch", config={"displayModeBar": False})
    st.caption(f"一萬個模擬的 {nm_mo} 月總支出（紅色＝最糟的 {100 - lvl}%）。".replace("$", "\\$"))
with vb:
    rows_ = "".join(f"<tr><td>{a}%</td><td class='r'>{money(model.var_tvar(nm, a / 100)[0])}</td>"
                    f"<td class='r'>{money(model.var_tvar(nm, a / 100)[1])}</td></tr>" for a in (80, 90, 95, 99))
    st.html(f'<table class="bt"><tr><th>安全程度</th><th class="r">VaR（預算）</th><th class="r">TVaR</th></tr>{rows_}</table>')
with st.expander("VaR、TVaR 是什麼？保險公司怎麼用？"):
    st.markdown("**VaR（風險值）**：把一萬個模擬月份從小排到大，第 90% 那個月的花費就是 VaR 90%。意思是「九成的月份不會超過這個數字」。")
    st.latex(r"\mathrm{VaR}_\alpha(X)=\inf\{x:\ P(X\le x)\ge\alpha\}")
    st.markdown("**TVaR（尾端風險值）**：只看超過 VaR 的那一成月份，把它們平均起來。VaR 只說門檻在哪，"
                "TVaR 還告訴你「真的超過時有多慘」，所以 TVaR 一定大於等於 VaR。")
    st.latex(r"\mathrm{TVaR}_\alpha(X)=E\left[X\mid X\ge \mathrm{VaR}_\alpha(X)\right]")
    st.markdown("**保險公司的用法**：保險公司要準備多少資本，才能撐過很糟的一年？歐盟的 Solvency II 用一年期 99.5% 的 VaR；"
                "瑞士的 SST 用 99% 的 TVaR（也叫 expected shortfall）。這裡把同樣的想法用在一個月的生活費上。")
    st.markdown(md(f"**限制**：只用 {L.train_from.month} 月以來的資料。學費、房租這類一年只有幾次的大額支出，"
                   "如果這段期間沒有出現，就不會被算進去；開學那個月實際需要的預算會比這裡高。"))

# ---------------- 省錢策略 ----------------
st.divider()
st.header("專屬省錢策略：勾勾看，哪些做得到？", anchor="tips")
st.markdown('<p class="lead">這些策略依你的消費習慣自動產生：目標金額用你自己的平均來定，省不到錢的項目不列出來，有備註的話還會找出你最常去的店。勾選後，上面的機率、走勢圖和小豬會一起變。</p>', unsafe_allow_html=True)
save_all = L.saving(SP) if chosen else 0
st.html(f'<div class="sumbar"><div><span class="num">{len(chosen)} 項</span><small>已勾選的策略</small></div>'
        f'<div><span class="num">{money(save_all)}</span><small>每月約可省下</small></div>'
        f'<div><span class="num">{pct(base_prob)} → {pct(p)}</span><small>超支機率（照舊 → 現在）</small></div></div>')
if strats:
    cols = st.columns(3)
    for i, s in enumerate(strats):
        with cols[i % 3].container(border=True):
            st.checkbox(md(("**最有效** · " if i == 0 else "") + s["t"]), key="st_" + s["id"])
            st.caption(md(s["d"]))
            st.markdown(f'<span class="save">每月約省 {money(s["save"])}</span>'.replace("$", "\\$"), unsafe_allow_html=True)
    left_ = [s for s in strats if not ss.get("st_" + s["id"])]
    if left_:
        st.markdown(md(f"最划算的下一步：勾選 **「{left_[0]['t']}」**，每月約可再省 {money(left_[0]['save'])}。"))
    else:
        st.markdown("全部都勾了。" + ("機率還是很高，問題出在已經花掉的錢太多：可以考慮調高預算，或下個月一開始就照這些策略做。" if p > .5 else "這個月應該守得住！"))
else:
    st.info("你的資料裡找不到每月能省超過 $50 的項目，花錢已經很節制了！".replace("$", "\\$"))
if hidden:
    st.caption(f"另有 {hidden} 個項目每月省不到 \\$50，沒有列出來。")

# ---------------- 消費月曆 ----------------
st.divider()
w = L.df[L.df["date"] >= L.train_from]
daily = w.groupby("date")["amount"].sum().reindex(pd.date_range(L.train_from, L.as_of), fill_value=0)
bigday = set(w.loc[w["amount"] >= model.BIG, "date"])
peak = daily.idxmax()
st.header(f"最會花的一天：{peak.month}/{peak.day}，花了 {money(daily.max())}".replace("$", "\\$"), anchor="calendar")
st.html('<p class="lead">每一格是一天，顏色越深花越多；有金幣的那天有單筆 $500 以上的大額支出。</p>')
capv = max(np.percentile(daily, 95), 1)
months_html = []
for (y, m_), g in daily.groupby([daily.index.year, daily.index.month]):
    lead_blank = (g.index[0].weekday() + 1) % 7
    cells = "".join(f'<i class="{"big" if d in bigday else ""}" title="{m_}/{d.day} {money(v)}" '
                    f'style="background:color-mix(in srgb,{PINK} {min(1, v / capv) * 100:.0f}%,#f6f4fb)">{d.day}</i>'
                    for d, v in g.items())
    months_html.append(f'<div><h4 style="margin:0 0 8px">{y} 年 {m_} 月</h4><div class="grid">'
                       + "".join(f"<b>{c}</b>" for c in "日一二三四五六") + "<span></span>" * lead_blank + cells + "</div></div>")
st.html('<div class="cal">' + "".join(months_html[-6:]) + "</div>")

# ---------------- 錢花去哪 ----------------
st.divider()
w2 = w.assign(month=w["date"].dt.strftime("%Y-%m"))
by = w2.pivot_table(index="category", columns="month", values="amount", aggfunc="sum", fill_value=0)
by = by.loc[by.sum(axis=1).sort_values(ascending=False).index]
top = by.index[0]
st.header(f"{top}占了 {by.loc[top].sum() / by.values.sum():.0%} 的支出", anchor="category")
st.caption(md(f"{w2['month'].min()[5:].lstrip('0')} 月起共 {len(w2)} 筆、{money(w2['amount'].sum())}。"
              + (f"* {mo} 月只到 {day} 日。" if L.as_of < L.month_end else "")))
c1, c2 = st.columns([1.4, 1], gap="large")
mx = by.values.max()
months = list(by.columns)[-4:]
with c1:
    st.subheader("各分類每月支出")
    rows = []
    for cat_, r in by.head(8).iterrows():
        for i, m_ in enumerate(months):
            lab = f"{int(m_[5:])} 月" + ("*" if m_ == L.as_of.strftime('%Y-%m') and L.as_of < L.month_end else "")
            rows.append(f'<div><b style="color:{INK}">{esc(cat_) if i == 0 else ""}</b><span>{lab}</span>'
                        f'<i style="width:{r[m_] / mx * 100:.1f}%"></i><span class="num">{money(r[m_])}</span></div>')
    st.html('<div class="rows">' + "".join(rows) + "</div>")
with c2:
    st.subheader("每一餐平均花多少")
    meals = w[w["type"].isin(model.MAIN)].groupby("type")["amount"].agg(["mean", "count"]).reindex(model.MAIN).dropna()
    if len(meals):
        mm = meals["mean"].max()
        st.html('<div class="meals">' + "".join(
            f'<div><b>{t}</b><i style="width:{r["mean"] / mm * 100:.0f}%"></i><span class="num">{money(r["mean"])} · {int(r["count"])} 次</span></div>'
            for t, r in meals.iterrows()) + "</div>")
        top_meal = meals["mean"].idxmax()
        st.caption(md(f"{top_meal}平均 {money(meals['mean'].max())}，是最貴的一餐，所以控制{top_meal}的單價最有效。"))
    else:
        st.caption("沒有可辨識的正餐紀錄。")

# ---------------- 模型說明＋回測 ----------------
st.divider()
st.header("電腦怎麼算出「超支機率」？", anchor="method")
st.markdown('<p class="lead">不用懂數學也能看懂：電腦把「這個月剩下的日子」用過去的花錢習慣重演一萬次，再數一數有幾次超過預算。</p>', unsafe_allow_html=True)
lam_txt = (f"依過去的頻率決定今天有沒有單筆 $500 以上的開銷：大約每 {1 / stats['lam']:.1f} 天一次，平均一次 {money(stats['sev'])}。"
           "這個頻率是估出來的、本身也不確定，所以每次重演前會先抽一個頻率。"
           if stats["lam"] else "過去沒有大額支出，這一步跳過。")
steps = [("先算已經花掉的錢", f"{mo} 月 1 日到 {day} 日，已經花了 {money(L.base)}。這部分不會變。"),
         ("剩下的每一天，抽一天來重演", f"從過去的日子裡隨機抽一天，照那天的花法（三餐、交通、點心）再花一次。過去平均每天 {money(stats['daily'])}。"),
         ("每天再看會不會有大筆開銷", lam_txt),
         ("加總，重複一萬次", f"剩下 {L.D} 天都這樣做完，就得到一個「可能的月底總額」。重複 10,000 次，數一數有幾次超過預算，就是超支機率。")]
st.html('<div class="steps">' + "".join(f"<div><i>{i + 1}</i><b>{esc(t)}</b><span>{esc(d)}</span></div>" for i, (t, d) in enumerate(steps)) + "</div>")
with st.expander("給想看公式的人：集體風險模型（frequency–severity）"):
    st.latex(r"\text{月底總支出}=\text{已花}+\sum_{\text{剩餘每天}}\text{日常支出}+\sum_{k=1}^{N}\text{大額支出}_k,\quad N\sim\text{Poisson}(\lambda\times\text{剩餘天數})")
    st.caption("這是保險公司估計理賠總額的標準做法：把「多常發生」（頻率，Poisson 分配）和「一次多少錢」（金額）分開估計，再用蒙地卡羅模擬加總。")
    st.latex(r"\lambda\sim\text{Gamma}\left(n+\tfrac12,\ T\right),\qquad N\mid\lambda\sim\text{Poisson}(\lambda\times\text{剩餘天數})")
    st.caption("參數不確定性：λ 是從過去 T 天裡出現 n 次大額估出來的，不是確定的值。所以每次模擬先從 Gamma 分配（Poisson 的共軛分配，"
               "Jeffreys 先驗）抽一個 λ，再抽次數。資料越少，λ 越不確定，預測區間就越寬。這和保險的信賴度理論是同一個想法。")

# ---- 平日、週末要不要分開算：用資料檢驗 ----
wps = L.weekpart_stats()
if wps["days_we"] and wps["days_wd"]:
    with st.expander("平日、週末要分開算嗎？我們檢查過"):
        gap = abs(wps["small_we"] - wps["small_wd"]) / max(wps["small_wd"], 1)
        every = lambda d, k: f"{d} 天 {k} 筆（約每 {d / k:.1f} 天一筆）" if k else f"{d} 天 0 筆"
        st.html('<table class="bt"><tr><th></th><th class="r">平日</th><th class="r">週末</th></tr>'
                f'<tr><td>日常小額，平均每天</td><td class="r num">{money(wps["small_wd"])}</td><td class="r num">{money(wps["small_we"])}</td></tr>'
                f'<tr><td>$500 以上的大額</td><td class="r">{every(wps["days_wd"], wps["big_wd"])}</td>'
                f'<td class="r">{every(wps["days_we"], wps["big_we"])}</td></tr></table>')
        txt = [f"日常支出平日 {money(wps['small_wd'])}、週末 {money(wps['small_we'])}，"
               + ("差不到一成，幾乎一樣。" if gap < .1 else f"差了 {gap:.0%}。")]
        if wps["big_we"] + wps["big_wd"]:
            txt.append(f"大額總共只有 {wps['big_we'] + wps['big_wd']} 筆；就算平日週末其實一樣，單純碰巧出現這種落差的機率也有 {wps['p']:.0%}，"
                       + ("所以不能說週末真的比較會花大錢。" if wps["p"] >= .05 else "這個機率很低，週末可能真的比較常有大額。"))
        c_gain = None
        if isinstance(btd_wp, pd.DataFrame) and len(btd_wp) and len(btd):
            rows = []
            for k in sorted(btd["kind"].unique(), key=lambda k: k != "月底"):
                a, b = btd[btd["kind"] == k], btd_wp[btd_wp["kind"] == k]
                for lv in (.9, .95):
                    rows.append((f"「{k}」說 {lv:.0%} 實際命中", f"{model.coverage(a['pit'], lv):.0%}", f"{model.coverage(b['pit'], lv):.0%}"))
                rows.append((f"「{k}」預測中位數平均誤差", money((a["p50"] - a["actual"]).abs().mean()),
                             money((b["p50"] - b["actual"]).abs().mean())))
            c_gain = np.mean([abs(model.coverage(btd_wp.loc[btd_wp["kind"] == k, "pit"], .9) - .9)
                              - abs(model.coverage(btd.loc[btd["kind"] == k, "pit"], .9) - .9) for k in btd["kind"].unique()])
            st.html('<table class="bt"><tr><th>擴大回測</th><th class="r">合併算（現在）</th><th class="r">平日週末分開</th></tr>'
                    + "".join(f'<tr><td>{esc(a)}</td><td class="r num">{b}</td><td class="r num">{c}</td></tr>' for a, b, c in rows) + "</table>")
            txt.append("擴大回測裡，分開算" + ("沒有明顯變準：有的變好一點、有的變差一點。" if c_gain > -.03 else "讓命中率更接近說的機率。"))
        same = gap < .1 and wps["p"] >= .05 and (c_gain is None or c_gain > -.03)
        txt.append("所以這個模型把平日和週末合併計算：分開算的話，週末只能從很少的幾天裡抽，反而更不穩定。資料多了以後可以再檢查一次。"
                   if same else "資料顯示平日和週末可能有差別，之後可以考慮分開計算（程式裡已經有這個開關：model.WEEKPART）。")
        st.html('<div class="cmp">' + esc("".join(txt)) + "</div>")

st.subheader("回測：模型過去準不準？", anchor="backtest")
st.caption("假裝站在過去某一天，只用那天以前的資料預測月底，再和實際結果比對。實際值落在 90% 預測區間內就算命中。")
if len(bt):
    hits = (bt["結果"] == "命中").sum()
    st.markdown(f"**{len(bt)} 次回測，命中 {hits} 次。**")
    st.html('<table class="bt"><tr><th>站在哪天預測</th><th class="r">預測中位數</th><th class="r">90% 預測區間</th><th class="r">實際月底</th><th>結果</th></tr>'
            + "".join(f'<tr><td>{r["站在哪天預測"]}</td><td class="r num">{money(r["預測中位數"])}</td>'
                      f'<td class="r num">{money(r["90% 下限"])} – {money(r["90% 上限"])}</td><td class="r num">{money(r["實際月底"])}</td>'
                      f'<td><span class="tag {"hit" if r["結果"] == "命中" else "miss"}">{r["結果"]}</span></td></tr>' for _, r in bt.iterrows())
            + "</table>")
else:
    st.caption("資料還不到一個完整月份，無法回測。")

# 擴大回測：每天都預測一次，畫校準圖
if len(btd):
    st.markdown("**擴大回測：每天都預測一次**")
    st.caption("上面只有 4 次，樣本太少。這裡每天都站一次，只用當時以前 45 天的資料，預測「這個月月底」和「接下來 7 天」各會花多少，"
               "再看「說 X% 的區間」實際命中幾成。模型準的話，點會落在虛線上。")
    LV = [.5, .8, .9, .95]
    kinds = [k for k in ("月底", "7 天") if (btd["kind"] == k).any()]
    ca, cb = st.columns(2, gap="large")
    with ca:
        cal = go.Figure(go.Scatter(x=[40, 100], y=[40, 100], mode="lines", line=dict(color="#9aa0b8", dash="dash"),
                                   hoverinfo="skip", showlegend=False))
        for k, col in zip(kinds, (PINKD, MINT)):
            g = btd[btd["kind"] == k]
            if has_old:
                g0 = btd_old[btd_old["kind"] == k]
                cal.add_trace(go.Scatter(x=[l * 100 for l in LV], y=[model.coverage(g0["pit"], l) * 100 for l in LV],
                                         mode="lines+markers", name=f"{k}・λ 固定（舊）", line=dict(color=col, width=1.5, dash="dot"),
                                         marker=dict(size=5), opacity=.55,
                                         hovertemplate="舊：說 %{x:.0f}%，實際命中 %{y:.0f}%<extra></extra>"))
            cal.add_trace(go.Scatter(x=[l * 100 for l in LV], y=[model.coverage(g["pit"], l) * 100 for l in LV],
                                     mode="lines+markers", name=f"{k}（{len(g)} 次）", line=dict(color=col, width=3),
                                     hovertemplate="說 %{x:.0f}%，實際命中 %{y:.0f}%<extra></extra>"))
        cal.update_layout(height=300, margin=dict(l=0, r=0, t=10, b=0), plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                          xaxis=dict(title="說的區間（%）", range=[40, 100], ticksuffix="%"),
                          yaxis=dict(title="實際命中（%）", range=[40, 100], ticksuffix="%"),
                          legend=dict(orientation="h", y=1.08, x=0))
        st.plotly_chart(cal, width="stretch", config={"displayModeBar": False})
    with cb:
        g = btd[btd["kind"] == "月底"]
        if len(g):
            ts = go.Figure()
            for _, grp in g.groupby(g["cut"].dt.to_period("M")):
                ts.add_trace(go.Scatter(x=list(grp["cut"]) + list(grp["cut"])[::-1], y=list(grp["p95"]) + list(grp["p5"])[::-1],
                                        fill="toself", fillcolor="rgba(255,122,162,.22)", line=dict(width=0),
                                        hoverinfo="skip", showlegend=False))
                ts.add_trace(go.Scatter(x=grp["cut"], y=grp["p50"], mode="lines", line=dict(color=PINKD, width=2, dash="dot"),
                                        hovertemplate="%{x|%m/%d} 預測中位數 $%{y:,.0f}<extra></extra>", showlegend=False))
                ts.add_trace(go.Scatter(x=grp["cut"], y=grp["actual"], mode="lines", line=dict(color=INK, width=3),
                                        hovertemplate="實際月底 $%{y:,.0f}<extra></extra>", showlegend=False))
            ts.update_layout(height=300, margin=dict(l=0, r=0, t=10, b=0), plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                             xaxis=dict(tickformat="%m/%d"), yaxis=dict(tickprefix="$", tickformat=",.0f"))
            st.plotly_chart(ts, width="stretch", config={"displayModeBar": False})
            st.caption("每天預測的月底總額：粉紅色是 90% 區間，點線是中位數，黑線是實際的月底總額。越接近月底，區間越窄。")
    # 結論文字：依資料自動產生
    parts = []
    for k in kinds:
        g = btd[btd["kind"] == k]
        hi_, lo_ = (g["pit"] > .95).mean(), (g["pit"] < .05).mean()
        side = (f"沒命中時多半是實際花得比預測多（{hi_:.0%} 高於區間、{lo_:.0%} 低於）" if hi_ > lo_ + .02 else
                f"沒命中時多半是實際花得比預測少（{lo_:.0%} 低於區間、{hi_:.0%} 高於）" if lo_ > hi_ + .02 else
                f"高估和低估差不多（{lo_:.0%} 低於、{hi_:.0%} 高於區間）")
        parts.append(f"「{k}」說 90% 的區間，實際命中 {model.coverage(g['pit'], .9):.0%}（{len(g)} 次），{side}")
    c90 = np.mean([model.coverage(btd.loc[btd['kind'] == k, 'pit'], .9) for k in kinds])
    verdict = ("命中比說的少，代表區間偏窄、模型有點太有信心：真正的不確定性比模擬出來的大一些。" if c90 < .86 else
               "命中比說的多，代表區間偏寬、模型比較保守。" if c90 > .94 else "命中率和說的差不多，模型的區間大致可信。")
    if has_old:
        c90_old = np.mean([model.coverage(btd_old.loc[btd_old['kind'] == k, 'pit'], .9) for k in kinds])
        verdict += (f"對照：如果把大額發生率 λ 當成確定的值（點線），說 90% 只命中 {c90_old:.0%}；"
                    f"加入參數不確定性（Poisson–Gamma）後是 {c90:.0%}。")
    n_months = btd.loc[btd["kind"] == "月底", "cut"].dt.to_period("M").nunique()
    st.html('<div class="cmp">' + esc("；".join(parts) + "。" + verdict
            + f"注意：連續幾天的預測會互相重疊，而且月底只有 {n_months} 個月可以對答案，所以實際的樣本比次數看起來少，這個結果只能當參考。")
            + "</div>")
    if not has_old:
        st.caption(f"（λ 固定的對照組這次沒有算出來：{btd_old}）")
with st.expander("看 Python 程式碼"):
    t1, t2, t3 = st.tabs(["model.py（模型）", "importer.py（智慧匯入）", "app.py（網頁）"])
    t1.code((HERE / "model.py").read_text(encoding="utf-8"), language="python")
    t2.code((HERE / "importer.py").read_text(encoding="utf-8"), language="python")
    t3.code((HERE / "app.py").read_text(encoding="utf-8"), language="python")

# ---------------- 商業模式 ----------------
st.divider()
st.header("商業模式：超支預警，做成數位帳戶的功能", anchor="biz")
st.markdown('<p class="lead">大學生常見的問題不是「花太多」，而是「月底才發現花太多」。這個模型在月中就能算出超支機率，還能告訴你怎麼調整。</p>', unsafe_allow_html=True)
st.html('<div class="biz">'
        '<div><b>給學生：免費的月中預警</b><p>超支機率超過門檻時推播提醒，並給出「晚餐控制在 $180 以內，機率會降到幾 %」這種具體建議。</p></div>'
        '<div><b>給銀行：吸引年輕客戶</b><p>學生數位帳戶本來就有完整的消費紀錄，把模型做成內建功能，提高開戶數與使用頻率。</p></div>'
        '<div><b>延伸：分期與保險定價</b><p>大額支出的頻率與金額，是設計小額分期和學生保險定價需要的基礎資料。</p></div></div>')

# ---------------- 上傳自己的資料 ----------------
st.divider()
st.header("換成你自己的記帳資料", anchor="upload")
st.markdown('<p class="lead">上傳記帳 App 匯出的檔案、Excel，或直接從試算表複製貼上，整頁都會用你的資料重算。資料只在這次瀏覽中使用，不會被儲存。</p>', unsafe_allow_html=True)
u1, u2 = st.columns(2, gap="large")
with u1:
    st.file_uploader("選擇檔案（CSV、Excel）", type=["csv", "tsv", "txt", "xlsx"], key="up", on_change=load_upload)
    if ss["src"] == "user":
        st.button("換回範例資料", on_click=back_to_demo)
with u2:
    st.text_area("或直接貼上（從 Excel、Google 試算表複製整個範圍）", key="paste", height=120,
                 placeholder="例如：\n2026/12/1  午餐 自助餐  $120\n115/12/02 22:40  鹽酥雞  1,200")
    st.button("分析貼上的資料", on_click=load_paste)
msg = ss.get("import_msg")
if msg and msg[0] == "err":
    st.error(msg[1])
elif msg and ss["src"] == "user":
    R, sk_ = msg[1], msg[1]["skip"]
    lines = [f"日期：{R['date']}　金額：{R['amount']}　分類：{R['category']}　備註：{R['note']}"]
    if len(R["sheets"]) > 1:
        lines.append(f"讀了 {len(R['sheets'])} 個工作表：{'、'.join(R['sheets'])}")
    lines.append(f"辨識出 {R['meals']} 筆正餐（早、午、晚餐）")
    if R["filled"]:
        lines.append(f"{R['filled']} 列沒寫日期，沿用上面最近一列的日期")
    if R["netted"]:
        lines.append(f"{R['netted']} 筆退款（負數）已從原本那筆支出扣掉，例如押金退回")
    if sk_["summary"]:
        lines.append(f"{sk_['summary']} 列是合計、本金這類統計列，不算進去")
    why = [f"{sk_['date']} 列日期看不懂" if sk_["date"] else "", f"{sk_['amount']} 列沒有金額" if sk_["amount"] else "",
           f"{sk_['income']} 列是收入" if sk_["income"] else "", f"{sk_['refund']} 筆退款找不到對應的支出" if sk_["refund"] else ""]
    if any(why):
        lines.append("略過：" + "、".join(x for x in why if x))
    st.success(md(f"讀到 {len(L.df)} 筆支出，整頁已改用你的資料。\n\n" + "\n".join("- " + x for x in lines)))
    st.dataframe(L.df.head(5)[["date", "amount", "category", "type"]].rename(
        columns={"date": "日期", "amount": "金額", "category": "分類", "type": "判斷為"}), hide_index=True)
with st.expander("網頁會自動幫你處理這些"):
    st.markdown(md("""
- **欄位順序、標題名稱不拘**：認得「日期、消費時間、金額、支出、分類、備註、項目」等名稱；沒有標題列也會依內容判斷。
- **日期寫法**：2026-12-01、2026/12/1、2026年12月1日、民國 115/12/01、12/1/2026 都可以，後面帶時間也沒關係。
- **金額寫法**：$1,200、NT$120、120元、-30（記帳 App 常把支出記成負數）都會自動整理。
- **一個月一張工作表也可以**：Excel 的每張工作表都會讀，合計、本金這類統計列自動跳過。
- **同一天只寫一次日期也可以**：日期空白的列沿用上面最近一列的日期。
- **退款會自動扣回**：負數會從之前同分類、金額夠大的那筆支出扣掉；有「收支」欄位的話，收入自動跳過。
- **沒有分類也可以**：依備註判斷，例如「麥當勞」歸餐食、「Uber」歸通勤。
- **判斷哪一餐**：備註寫早餐、午餐、晚餐、宵夜就照寫的算；沒寫但有時間的話依時間判斷。
- **必要開銷不會被當成可以省的錢**：學費、房租、醫療這類大額照常計算，但不會出現在「大筆購物少一半」裡。
- **中文編碼**：UTF-8 和 Big5 都讀得懂。"""))

st.divider()
_demo = demo_df()
_d0, _d1 = pd.to_datetime(_demo["date"].min()), pd.to_datetime(_demo["date"].max())
st.caption(f"範例資料：一位台大工管系學生 {_d0.year}/{_d0.month}/{_d0.day}–{_d1.month}/{_d1.day} 的記帳紀錄，共 {len(_demo)} 筆，只公開日期、金額、分類。"
           "資料清理：分類填錯的 4 筆改正（3 筆餐費改回「餐食」、1 筆 YouBike 改回「通勤」）；9 月紀錄不完整，模型與比較從 10 月起算；醫療相關支出併入「其他」。"
           "模擬為統計估計，不構成理財建議。")
