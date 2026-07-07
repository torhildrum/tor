import streamlit as st
from data import build_dataset
from model import regime_model, allocation

st.title("📊 Macro Treasury Engine (Python 3.14 Safe)")

data = build_dataset()
result = regime_model(data)
alloc = allocation(result["prob"])

st.subheader("Regime")

prob = result["prob"]

if prob < 0.25:
    st.success("🟢 Risk-on")
elif prob < 0.5:
    st.info("🟡 Neutral")
elif prob < 0.75:
    st.warning("🟠 Slowdown")
else:
    st.error("🔴 Recession")

st.metric("Recession Probability", f"{prob:.2%}")

st.subheader("Allocation")

st.write({
    "Short duration": f"{alloc['short']:.0%}",
    "Mid duration": f"{alloc['mid']:.0%}",
    "Long duration": f"{alloc['long']:.0%}",
})