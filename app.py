from pathlib import Path
import altair as alt
import pandas as pd
import streamlit as st

st.set_page_config(page_title="CRM Conversion Dashboard", layout="wide")
HERE = Path(__file__).parent

@st.cache_data
def load():
    v = pd.read_csv(HERE / "visits.csv")
    s = pd.read_csv(HERE / "cp_segments.csv")
    v = v.merge(s[["CP ID", "Segment"]], left_on="cp_id", right_on="CP ID", how="left")
    v["month"] = v["visit_date_band"].str[:7]
    return v, s

visits, segments = load()
st.title("CRM Conversion Dashboard")
st.caption("Channel Partners, Delhi NCR. Visits June to November 2026 (fictional sample). "
           "Dates are 10-day bands, so days to close is approximate.")

st.sidebar.header("Filters")
f = visits
for label, col in [("Locality", "locality"), ("RM", "rm"), ("CP segment", "Segment"), ("Visit month", "month")]:
    picked = st.sidebar.multiselect(label, sorted(visits[col].dropna().unique()))
    if picked:
        f = f[f[col].isin(picked)]
if f.empty:
    st.warning("No visits match these filters.")
    st.stop()

def pct(a, b):
    return a / b if b else 0

def summarise(key):
    g = f.groupby(key).agg(Scheduled=("visit_id", "count"), Done=("done", "sum"), NoShow=("no_show", "sum"),
                           Revisits=("revisit_flag", "sum"), Bookings=("booked", "sum"),
                           Registered=("registered", "sum"), Forfeited=("forfeited", "sum")).reset_index()
    g["Conversion %"] = [100 * pct(b, d) for b, d in zip(g.Bookings, g.Done)]
    g["No-show %"] = [100 * pct(n, s) for n, s in zip(g.NoShow, g.Scheduled)]
    g["Forfeit %"] = [100 * pct(x, b) for x, b in zip(g.Forfeited, g.Bookings)]
    return g.drop(columns="NoShow")

def table(df):
    cols = {c: st.column_config.NumberColumn(format="%.1f%%") for c in ["Conversion %", "No-show %", "Forfeit %"]}
    st.dataframe(df, hide_index=True, width="stretch", column_config=cols)

def bar(df, y, x, title, order="-x", fmt=",.0f"):
    base = alt.Chart(df, title=title).encode(
        y=alt.Y(f"{y}:N", sort=order, title=None, axis=alt.Axis(labelLimit=220)),
        x=alt.X(f"{x}:Q", title=None), tooltip=list(df.columns))
    chart = base.mark_bar() + base.mark_text(align="left", dx=4, color="gray").encode(text=alt.Text(f"{x}:Q", format=fmt))
    st.altair_chart(chart.properties(height=max(220, 32 * len(df))), width="stretch")

n, done, book = len(f), f.done.sum(), f.booked.sum()
kpis = [("Scheduled", f"{n:,}"), ("Visits done", f"{done:,}"), ("No-show", f"{pct(f.no_show.sum(), n):.1%}"),
        ("Bookings", f"{book:,}"), ("Done to booked", f"{pct(book, done):.1%}"),
        ("Registered", f"{f.registered.sum():,}"), ("Forfeited", f"{pct(f.forfeited.sum(), book):.1%}")]
for col, (label, value) in zip(st.columns(len(kpis)), kpis):
    col.metric(label, value)

t1, t2, t3, t4 = st.tabs(["Funnel", "Channel Partners", "Locality and RM", "Feedback and token"])

with t1:
    stages = ["Scheduled", "Done", "Revisit", "Offer", "Booked", "Registered"]
    counts = [n, done, f.revisit_flag.sum(), f.offer_flag.sum(), book, f.registered.sum()]
    fun = pd.DataFrame({"Stage": stages, "Count": counts})
    bar(fun, "Stage", "Count", "Visit to registration funnel", order=stages)
    fun["% of previous"] = [None] + [f"{pct(counts[i], counts[i-1]):.1%}" for i in range(1, 6)]
    fun["Lost"] = [None] + [int(counts[i-1] - counts[i]) for i in range(1, 6)]
    st.dataframe(fun, hide_index=True, width="stretch")
    st.write(f"Forfeited: **{f.forfeited.sum()}** | Agreement pending: **{f.pending.sum()}**")
    st.caption("A revisit is not compulsory: some bookings happen without one.")

with t2:
    cp = summarise("cp_id").rename(columns={"cp_id": "CP ID"}).merge(segments, on="CP ID", how="left")
    seg = summarise("Segment")
    a, b = st.columns(2)
    with a:
        bar(seg, "Segment", "Bookings", "Bookings by segment")
    with b:
        bar(seg, "Segment", "Scheduled", "Scheduled visits by segment")
    table(seg)
    st.subheader("Top 10 CPs by bookings")
    table(cp.sort_values(["Bookings", "Registered", "Conversion %"], ascending=False).head(10)
            [["CP ID", "Segment", "Done", "Bookings", "Registered", "Forfeited", "Conversion %"]])
    st.subheader("All CPs and recommended actions")
    table(cp.sort_values(["Segment", "Bookings"], ascending=[True, False]))
    st.download_button("Download CP list (CSV)", cp.to_csv(index=False), "cp_list.csv", "text/csv")
    st.caption("Segments, median days and last visit are based on all data. Counts follow the filters.")

with t3:
    for key, name in [("locality", "Locality"), ("rm", "RM")]:
        g = summarise(key).rename(columns={key: name})
        a, b = st.columns(2)
        with a:
            bar(g, name, "Conversion %", f"Conversion % by {name}", fmt=".1f")
        with b:
            bar(g, name, "No-show %", f"No-show % by {name}", fmt=".1f")
        table(g)

with t4:
    d = f[f.done == 1]
    fb = d.assign(feedback=d.feedback.fillna("(blank)")).groupby("feedback").agg(
        Visits=("visit_id", "count"), Bookings=("booked", "sum")).reset_index()
    fb["Conversion %"] = 100 * fb.Bookings / fb.Visits
    st.subheader("Feedback on completed visits")
    if len(fb):
        bar(fb, "feedback", "Visits", "Visits by feedback")
        table(fb)
    st.subheader("Token size and forfeiture")
    tk = f[f.booked == 1]
    if len(tk):
        tk = tk.groupby("token").agg(Bookings=("visit_id", "count"), Registered=("registered", "sum"),
                                                   Forfeited=("forfeited", "sum"), Pending=("pending", "sum")).reset_index()
        tk["Forfeit %"] = 100 * tk.Forfeited / tk.Bookings
        tk["Token"] = tk.token.map(lambda x: f"Rs {int(x):,}")
        table(tk[["Token", "Bookings", "Registered", "Forfeited", "Pending", "Forfeit %"]])
        st.caption("Small sample: read with caution.")
    else:
        st.info("No bookings in this selection.")
