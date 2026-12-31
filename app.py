import html
import json
import os
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import streamlit as st

DATA_FILE = Path(__file__).with_name("fridge.json")
MODEL = "gemini-3.5-flash-lite"

def today():
    # 固定用台灣時間，避免部署到國外主機時差一天
    return datetime.now(timezone(timedelta(hours=8))).date()


def load_items():
    if DATA_FILE.exists():
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    return []


def save_items(items):
    DATA_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def days_left(item):
    return (date.fromisoformat(item["expiry"]) - today()).days


def status(days):
    if days < 0:
        return "🔴", f"已過期 {-days} 天"
    if days == 0:
        return "🟡", "今天到期"
    if days <= 3:
        return "🟡", f"剩 {days} 天"
    return "🟢", f"剩 {days} 天"

def fridge_html(items):
    colors = {"🔴": "#ffd6d6", "🟡": "#fff1b8", "🟢": "#d8f5d0"}
    tags = ""
    for item in sorted(items, key=lambda x: x["expiry"]):
        icon, label = status(days_left(item))
        tags += (
            f'<div style="background:{colors[icon]};color:#222;border-radius:10px;'
            f'padding:8px 12px;text-align:center">'
            f'<b>{html.escape(item["name"])}</b> × {item["qty"]}<br>'
            f'<small>{label}</small></div>'
        )
    if not tags:
        tags = '<div style="color:#667">冰箱是空的，快放點東西吧！</div>'

    handle = '<div style="width:8px;height:40px;background:#8aa4b8;border-radius:4px"></div>'
    return (
        '<div style="max-width:380px;margin:0 auto 24px;border:5px solid #8aa4b8;'
        'border-radius:24px;overflow:hidden;background:#eef7fc">'
        '<div style="display:flex;justify-content:space-between;align-items:center;'
        'padding:14px 20px;background:#cfe3f0;border-bottom:5px solid #8aa4b8;color:#345">'
        f'<span style="font-size:24px;font-weight:bold">我的冰箱 ❄️</span>{handle}</div>'        '<div style="display:flex;flex-wrap:wrap;gap:10px;justify-content:center;'
        f'align-content:flex-start;min-height:220px;padding:20px">{tags}</div>'
        '</div>'
    )

def call_ai(prompt):
    from google import genai

    try:
        key = st.secrets["GEMINI_API_KEY"]
    except (KeyError, FileNotFoundError):
        key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("還沒設定 GEMINI_API_KEY")
    client = genai.Client(api_key=key)
    return client.interactions.create(model=MODEL, input=prompt).output_text


def to_date(text):
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def parse_items(sentence):
    now = today()
    prompt = f"""今天是 {now.isoformat()}（星期{"一二三四五六日"[now.weekday()]}）。
把下面的句子整理成食材清單，只回傳 JSON 陣列，不要其他文字。
每個元素格式：{{"name": "名稱", "qty": 整數, "added": "YYYY-MM-DD", "expiry": "YYYY-MM-DD 或 null"}}
沒說放入日期就用今天；沒說到期日就填 null，不可以自己猜。
句子：{sentence}"""
    text = call_ai(prompt)
    rows = json.loads(text[text.index("["): text.rindex("]") + 1])
    return [{
        "name": str(r.get("name") or ""),
        "qty": int(r.get("qty") or 1),
        "added": to_date(r.get("added")) or now,
        "expiry": to_date(r.get("expiry")),
    } for r in rows]


def ask_ai(names):
    prompt = (
        f"我有這些快到期的食材：{'、'.join(names)}。"
        "請用繁體中文推薦 2 道簡單料理，附簡短步驟。不要判斷食物是否還能吃。"
    )
    try:
        return call_ai(prompt)
    except Exception as e:
        return f"AI 呼叫失敗：{e}"

st.markdown("""
<style>
.block-container { max-width: 900px; padding-top: 3rem; }
h1, h3 { text-align: left; color: #2f5f7a; }
[data-testid="stForm"] {
    background: white;
    border: 2px solid #cfe3f0;
    box-shadow: 0 6px 18px rgba(59, 126, 161, 0.12);
}
.stButton button, [data-testid="stFormSubmitButton"] button {
    width: 100%;
    background: #3b7ea1;
    color: white;
    border: none;
}
.stButton button:hover, [data-testid="stFormSubmitButton"] button:hover {
    background: #2f6684;
    color: white;
}
</style>
""", unsafe_allow_html=True)

st.title("電子冰箱")
st.caption("剩餘天數由 Python 計算；AI提供的建議僅供參考。")
fridge_box = st.empty()

st.subheader("添加食材")

left_col, right_col = st.columns(2, gap="large")

with left_col:
    st.caption("用一句話讓 AI 幫你新增")
    sentence = st.text_area("一句話新增", placeholder="例如：買了兩瓶鮮奶，下週五到期，還有一盒雞蛋放到 1/15",
                            height=200, label_visibility="collapsed")
    if st.button("加入冰箱") and sentence.strip():
        try:
            with st.spinner("AI 整理中…"):
                st.session_state.pending = parse_items(sentence)
            st.session_state.version = st.session_state.get("version", 0) + 1
        except Exception as e:
            st.error(f"AI 整理失敗：{e}")

with right_col:
    st.caption("手動新增")
    with st.form("add", clear_on_submit=True):
        name = st.text_input("食材名稱", placeholder="例如：鮮奶")
        qty = st.number_input("數量", min_value=1, value=1)
        added = st.date_input("放入日期", value=today())
        expiry = st.date_input("到期日", value=None)
        if st.form_submit_button("加入冰箱"):
            if name.strip() and expiry:
                items = load_items()
                items.append({
                    "id": uuid.uuid4().hex,
                    "name": name.strip(),
                    "qty": int(qty),
                    "added": added.isoformat(),
                    "expiry": expiry.isoformat(),
                })
                save_items(items)
            else:
                st.warning("請填寫食材名稱和到期日。")

# AI 整理結果放在兩欄下方，表格才有足夠寬度
if st.session_state.get("pending"):
    st.write("請檢查並修改，確認後才會存進冰箱：")
    rows = st.data_editor(
        st.session_state.pending,
        key=f"editor{st.session_state.version}",
        column_config={
            "name": st.column_config.TextColumn("食材", required=True),
            "qty": st.column_config.NumberColumn("數量", min_value=1, step=1, required=True),
            "added": st.column_config.DateColumn("放入日", required=True),
            "expiry": st.column_config.DateColumn("到期日", required=True),
        },
    )
    if st.button("確認加入"):
        if all(r["name"] and r["expiry"] for r in rows):
            items = load_items()
            for r in rows:
                items.append({
                    "id": uuid.uuid4().hex,
                    "name": r["name"],
                    "qty": int(r["qty"]),
                    "added": str(r["added"])[:10],
                    "expiry": str(r["expiry"])[:10],
                })
            save_items(items)
            del st.session_state.pending
            st.rerun()
        else:
            st.warning("還有食材沒填名稱或到期日。")

st.subheader("冰箱庫存")
st.caption("🔴 已過期　🟡 今天到期或 3 天內到期　🟢 超過 3 天到期")
items = sorted(load_items(), key=lambda x: x["expiry"])
if not items:
    st.info("冰箱還是空的，先加入一樣食材吧。")

for item in items:
    icon, label = status(days_left(item))
    new = "（今天放入）" if item["added"] == today().isoformat() else f"（{item['added']} 放入）"
    left, right = st.columns([5, 1])
    left.text(f"{icon} {item['name']} × {item['qty']}｜{label}{new}")
    if right.button("移除", key=item["id"]):
        save_items([x for x in load_items() if x["id"] != item["id"]])
        st.rerun()

st.subheader("想吃點什麼？")
st.caption("趕快用 AI 把快過期的食材變成好料理叭！🍳")
if st.button("生成食譜"):
    urgent = [x["name"] for x in items if 0 <= days_left(x) <= 3]
    if urgent:
        with st.spinner("AI 思考中…"):
            st.write(ask_ai(urgent))
    else:
        st.info("目前沒有 3 天內到期的食材。")

fridge_box.markdown(fridge_html(load_items()), unsafe_allow_html=True)