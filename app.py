import streamlit as st
import anthropic
import requests
import json
import time
from pathlib import Path
from datetime import datetime, timedelta
from config import DIRECT_TOKEN, ANTHROPIC_TOKEN, CLIENT_LOGIN

with open(Path(__file__).parent / "system_prompt.md", "r", encoding="utf-8") as f:
    SYSTEM_PROMPT = f.read()

DIRECT_API_URL = "https://api.direct.yandex.com/json/v5/"
HEADERS = {
    "Authorization": f"Bearer {DIRECT_TOKEN}",
    "Client-Login": CLIENT_LOGIN,
    "Accept-Language": "ru",
    "Content-Type": "application/json",
}

GOALS = {
    "Уникальная регистрация": 332807191,
    "Был на вебинаре": 564846811,
    "Оплата — курсы": 560866801,
}

def fetch_report(payload):
    headers = {**HEADERS, "skipReportHeader": "true", "skipReportSummary": "true", "returnMoneyInMicros": "false"}
    for _ in range(10):
        r = requests.post(DIRECT_API_URL + "reports", headers=headers, json=payload)
        if r.status_code == 200:
            lines = r.text.strip().split("\n")
            if len(lines) < 2:
                return []
            headers_row = lines[0].split("\t")
            rows = []
            for line in lines[1:]:
                values = line.split("\t")
                rows.append(dict(zip(headers_row, values)))
            return rows
        elif r.status_code in (201, 202):
            time.sleep(5)
        else:
            raise RuntimeError(f"API error {r.status_code}: {r.text[:500]}")
    return []

def get_stats(date_from, date_to):
    payload = {
        "params": {
            "SelectionCriteria": {"DateFrom": date_from, "DateTo": date_to},
            "FieldNames": ["CampaignName", "Cost"],
            "ReportName": f"Camp_{date_from}_{date_to}",
            "ReportType": "CAMPAIGN_PERFORMANCE_REPORT",
            "DateRangeType": "CUSTOM_DATE",
            "Format": "TSV",
            "IncludeVAT": "YES",
            "IncludeDiscount": "NO",
        }
    }
    return fetch_report(payload)

def get_goal_stats(date_from, date_to, goal_id, goal_slug):
    payload = {
        "params": {
            "SelectionCriteria": {"DateFrom": date_from, "DateTo": date_to},
            "Goals": [goal_id],
            "FieldNames": ["CampaignName", "Conversions", "ConversionRate", "CostPerConversion"],
            "ReportName": f"Goal_{goal_slug}_{date_from}_{date_to}",
            "ReportType": "CAMPAIGN_PERFORMANCE_REPORT",
            "DateRangeType": "CUSTOM_DATE",
            "Format": "TSV",
            "IncludeVAT": "YES",
            "IncludeDiscount": "NO",
        }
    }
    return fetch_report(payload)


def get_placement_stats(date_from, date_to):
    payload = {
        "params": {
            "SelectionCriteria": {"DateFrom": date_from, "DateTo": date_to},
            "FieldNames": ["Placement", "Cost"],
            "ReportName": f"Placements_{date_from}_{date_to}",
            "ReportType": "AD_PERFORMANCE_REPORT",
            "DateRangeType": "CUSTOM_DATE",
            "Format": "TSV",
            "IncludeVAT": "YES",
            "IncludeDiscount": "NO",
        }
    }
    return fetch_report(payload)

def get_placement_goal_stats(date_from, date_to, goal_id):
    payload = {
        "params": {
            "SelectionCriteria": {"DateFrom": date_from, "DateTo": date_to},
            "Goals": [goal_id],
            "FieldNames": ["Placement", "Conversions"],
            "ReportName": f"PlacGoal_{goal_id}_{date_from}_{date_to}",
            "ReportType": "AD_PERFORMANCE_REPORT",
            "DateRangeType": "CUSTOM_DATE",
            "Format": "TSV",
            "IncludeVAT": "YES",
            "IncludeDiscount": "NO",
        }
    }
    return fetch_report(payload)

def build_placements_table(raw):
    placements = {}
    for row in raw.get("placements", []):
        name = row.get("Placement", "")
        if not name or name == "--":
            continue
        if name not in placements:
            placements[name] = {"Площадка": name, "Затраты": 0.0}
        placements[name]["Затраты"] = round(placements[name]["Затраты"] + _float(row.get("Cost")), 2)
    goal_config = {
        "Уникальная регистрация": ("Регистрация", 332807191),
        "Был на вебинаре": ("Вебинар", 564846811),
        "Оплата — курсы": ("Оплата", 560866801),
    }
    for goal_name, (short, goal_id) in goal_config.items():
        for row in raw.get("goals", {}).get(goal_name, []):
            name = row.get("Placement", "")
            if not name or name == "--":
                continue
            if name not in placements:
                placements[name] = {"Площадка": name, "Затраты": 0.0}
            conv_key = next((k for k in row if k.startswith(f"Conversions_{goal_id}")), None)
            conv = _int(row.get(conv_key)) if conv_key else 0
            placements[name][f"Конв_{short}"] = placements[name].get(f"Конв_{short}", 0) + conv
    rows = list(placements.values())
    for row in rows:
        cost = row["Затраты"]
        for short in ("Регистрация", "Вебинар", "Оплата"):
            conv = row.get(f"Конв_{short}", 0)
            row[f"CPL_{short}"] = round(cost / conv, 2) if conv > 0 else None
    rows.sort(key=lambda x: x["Затраты"], reverse=True)
    total_cost = sum(r["Затраты"] for r in rows)
    totals = {"Площадка": "ИТОГО", "Затраты": round(total_cost, 2)}
    for short in ("Регистрация", "Вебинар", "Оплата"):
        total_conv = sum(r.get(f"Конв_{short}", 0) for r in rows)
        totals[f"Конв_{short}"] = total_conv
        totals[f"CPL_{short}"] = round(total_cost / total_conv, 2) if total_conv else None
    rows.append(totals)
    return rows

def _int(v):
    try: return int(v or 0)
    except: return 0

def _float(v):
    try: return round(float(v or 0), 2)
    except: return 0.0

def build_summary(data):
    goal_short = {
        "Уникальная регистрация": "Регистрация",
        "Был на вебинаре": "Вебинар",
        "Оплата — курсы": "Оплата",
    }
    camps = {}
    for row in data.get("campaigns", []):
        name = row.get("CampaignName", "")
        camps[name] = {
            "Кампания": name,
            "Затраты": _float(row.get("Cost")),
        }
    for goal_name, short in goal_short.items():
        goal_id = GOALS.get(goal_name)
        for row in data.get("goals", {}).get(goal_name, []):
            name = row.get("CampaignName", "")
            if name not in camps:
                camps[name] = {"Кампания": name, "Затраты": 0.0}
            conv_key = next((k for k in row if k.startswith(f"Conversions_{goal_id}")), None)
            conv = _int(row.get(conv_key)) if conv_key else 0
            cost = camps[name]["Затраты"]
            camps[name][f"Конв_{short}"] = conv
            camps[name][f"CPL_{short}"] = round(cost / conv, 2) if conv > 0 else None
    rows = list(camps.values())
    total_cost = sum(r["Затраты"] for r in rows)
    totals = {
        "Кампания": "ИТОГО",
        "Затраты": round(total_cost, 2),
    }
    for short in goal_short.values():
        total_conv = sum(r.get(f"Конв_{short}") or 0 for r in rows)
        totals[f"Конв_{short}"] = total_conv
        totals[f"CPL_{short}"] = round(total_cost / total_conv, 2) if total_conv else None
    rows.append(totals)
    return rows

def build_product_summary(rows):
    products = {}
    for row in rows:
        if row.get("Кампания") == "ИТОГО":
            continue
        product = row["Кампания"].split("(")[0].strip()
        if product not in products:
            products[product] = {"Продукт": product, "Затраты": 0.0,
                                 "Конв_Регистрация": 0, "Конв_Вебинар": 0, "Конв_Оплата": 0}
        products[product]["Затраты"] = round(products[product]["Затраты"] + (row.get("Затраты") or 0), 2)
        for goal in ("Регистрация", "Вебинар", "Оплата"):
            products[product][f"Конв_{goal}"] += row.get(f"Конв_{goal}") or 0
    result = []
    for p in products.values():
        cost = p["Затраты"]
        for goal in ("Регистрация", "Вебинар", "Оплата"):
            conv = p[f"Конв_{goal}"]
            p[f"CPL_{goal}"] = round(cost / conv, 2) if conv > 0 else None
        result.append(p)
    result.sort(key=lambda x: x["Затраты"], reverse=True)
    total_cost = sum(r["Затраты"] for r in result)
    totals = {"Продукт": "ИТОГО", "Затраты": round(total_cost, 2)}
    for goal in ("Регистрация", "Вебинар", "Оплата"):
        total_conv = sum(r[f"Конв_{goal}"] for r in result)
        totals[f"Конв_{goal}"] = total_conv
        totals[f"CPL_{goal}"] = round(total_cost / total_conv, 2) if total_conv else None
    result.append(totals)
    return result

def build_context(data, compare=None, placements=None):
    ctx = {
        "period": data["period"],
        "by_campaign": data.get("summary", []),
        "by_product": data.get("product_summary", []),
    }
    if compare and compare.get("p1") and compare.get("p2"):
        ctx["compare"] = {
            compare["p1"]["period"]: compare["p1"].get("product_summary", []),
            compare["p2"]["period"]: compare["p2"].get("product_summary", []),
        }
    if placements:
        ctx["placements"] = placements
    return ctx

def load_period_data(date_from_str, date_to_str):
    stats = get_stats(date_from_str, date_to_str)
    data = {"period": f"{date_from_str} — {date_to_str}", "campaigns": stats}
    goal_data = {}
    for goal_name, goal_id in GOALS.items():
        try:
            goal_data[goal_name] = get_goal_stats(date_from_str, date_to_str, goal_id, str(goal_id))
        except RuntimeError:
            goal_data[goal_name] = []
    data["goals"] = goal_data
    data["summary"] = build_summary(data)
    data["product_summary"] = build_product_summary(data["summary"])
    return data

def ask_claude(messages, context_data=None):
    client = anthropic.Anthropic(api_key=ANTHROPIC_TOKEN)
    system = SYSTEM_PROMPT
    if context_data:
        system += f"\n\n## Данные из кабинета\n{json.dumps(context_data, ensure_ascii=False, indent=2)}"
    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2048,
        system=system,
        messages=messages,
    )
    return response.content[0].text

st.set_page_config(page_title="Direct Analyst", layout="wide")
st.title("Direct Analyst")

with st.sidebar:
    st.header("Период")
    date_from = st.date_input("С", datetime.today() - timedelta(days=7), key="p1_from")
    date_to = st.date_input("По", datetime.today() - timedelta(days=1), key="p1_to")
    date_from_str = date_from.strftime("%Y-%m-%d")
    date_to_str = date_to.strftime("%Y-%m-%d")
    load_btn = st.button("Загрузить данные", type="primary")
    placements_btn = st.button("Площадки")

    st.divider()
    st.header("Сравнение")
    cmp_from1 = st.date_input("Период 1 — с", datetime.today() - timedelta(days=14), key="cmp_from1")
    cmp_to1 = st.date_input("Период 1 — по", datetime.today() - timedelta(days=8), key="cmp_to1")
    cmp_from2 = st.date_input("Период 2 — с", datetime.today() - timedelta(days=7), key="cmp_from2")
    cmp_to2 = st.date_input("Период 2 — по", datetime.today() - timedelta(days=1), key="cmp_to2")
    compare_btn = st.button("Сравнить периоды")

if "data" not in st.session_state:
    st.session_state.data = {}
if "messages" not in st.session_state:
    st.session_state.messages = []
if "data_loaded" not in st.session_state:
    st.session_state.data_loaded = False
if "compare" not in st.session_state:
    st.session_state.compare = {}
if "compare_loaded" not in st.session_state:
    st.session_state.compare_loaded = False
if "placements" not in st.session_state:
    st.session_state.placements = []
if "placements_loaded" not in st.session_state:
    st.session_state.placements_loaded = False

if load_btn:
    with st.spinner("Загружаю данные из Директа..."):
        st.session_state.data = load_period_data(date_from_str, date_to_str)
        st.session_state.data_loaded = True
        st.session_state.messages = []
        st.session_state.compare_loaded = False
    with st.spinner("Анализирую..."):
        prompt = f"Выяви аномалии в данных за период {date_from_str} — {date_to_str}. Только текст, без таблиц."
        st.session_state.messages.append({"role": "user", "content": prompt})
        answer = ask_claude(st.session_state.messages, build_context(st.session_state.data, st.session_state.compare if st.session_state.compare_loaded else None, st.session_state.placements if st.session_state.placements_loaded else None))
        st.session_state.messages.append({"role": "assistant", "content": answer})

if compare_btn:
    cmp_from1_str = cmp_from1.strftime("%Y-%m-%d")
    cmp_to1_str = cmp_to1.strftime("%Y-%m-%d")
    cmp_from2_str = cmp_from2.strftime("%Y-%m-%d")
    cmp_to2_str = cmp_to2.strftime("%Y-%m-%d")
    with st.spinner("Загружаю данные для сравнения..."):
        st.session_state.compare = {
            "p1": load_period_data(cmp_from1_str, cmp_to1_str),
            "p2": load_period_data(cmp_from2_str, cmp_to2_str),
        }
        st.session_state.compare_loaded = True
    with st.spinner("Анализирую сравнение..."):
        cmp_prompt = f"Сравни два периода по продуктам: {cmp_from1_str}–{cmp_to1_str} vs {cmp_from2_str}–{cmp_to2_str}. Динамика затрат и конверсий по каждому продукту. Только текст, без таблиц."
        st.session_state.messages.append({"role": "user", "content": cmp_prompt})
        cmp_answer = ask_claude(st.session_state.messages, build_context(st.session_state.data, st.session_state.compare, st.session_state.placements if st.session_state.placements_loaded else None))
        st.session_state.messages.append({"role": "assistant", "content": cmp_answer})

if placements_btn:
    with st.spinner("Загружаю площадки..."):
        try:
            raw = {"placements": get_placement_stats(date_from_str, date_to_str), "goals": {}}
            for goal_name, goal_id in GOALS.items():
                raw["goals"][goal_name] = get_placement_goal_stats(date_from_str, date_to_str, goal_id)
            st.session_state.placements = build_placements_table(raw)
            st.session_state.placements_loaded = True
        except Exception as e:
            st.error(f"Ошибка загрузки площадок: {e}")

if st.session_state.data_loaded:
    # 1. Итого по периоду
    st.subheader("Итого по периоду")
    totals = next((r for r in st.session_state.data.get("summary", []) if r.get("Кампания") == "ИТОГО"), {})
    if totals:
        c1, c2, c3, c4, c5, c6, c7 = st.columns(7)
        c1.metric("Затраты", f"{totals.get('Затраты', 0):,.0f} ₽".replace(",", " "))
        c2.metric("Рег.", totals.get("Конв_Регистрация", 0))
        c3.metric("CPL Рег.", f"{totals['CPL_Регистрация']:,.0f} ₽".replace(",", " ") if totals.get("CPL_Регистрация") else "—")
        c4.metric("Вебинар", totals.get("Конв_Вебинар", 0))
        c5.metric("CPL Веб.", f"{totals['CPL_Вебинар']:,.0f} ₽".replace(",", " ") if totals.get("CPL_Вебинар") else "—")
        c6.metric("Оплата", totals.get("Конв_Оплата", 0))
        c7.metric("CPL Опл.", f"{totals['CPL_Оплата']:,.0f} ₽".replace(",", " ") if totals.get("CPL_Оплата") else "—")

    # 2. По продуктам
    st.subheader("По продуктам")
    product_rows = st.session_state.data.get("product_summary", [])
    if product_rows:
        st.dataframe(product_rows, use_container_width=True, hide_index=True)

    # 3. По кампаниям
    st.subheader("По кампаниям")
    campaign_rows = st.session_state.data.get("summary", [])
    if campaign_rows:
        st.dataframe(campaign_rows, use_container_width=True, hide_index=True)

    # 4. Площадки
    if st.session_state.placements_loaded:
        st.subheader("Площадки")
        st.dataframe(st.session_state.placements, use_container_width=True, hide_index=True)

    # 5. Аномалии
    st.subheader("Аномалии")
    for msg in st.session_state.messages:
        if msg["role"] == "assistant":
            st.markdown(msg["content"])
        elif msg["role"] == "user" and len(st.session_state.messages) > 2:
            with st.chat_message("user"):
                st.write(msg["content"])

    # Сравнение периодов
    if st.session_state.compare_loaded:
        c = st.session_state.compare
        st.divider()
        st.subheader("Сравнение периодов — по продуктам")
        col1, col2 = st.columns(2)
        with col1:
            st.caption(c["p1"]["period"])
            st.dataframe(c["p1"].get("product_summary", []), use_container_width=True, hide_index=True)
        with col2:
            st.caption(c["p2"]["period"])
            st.dataframe(c["p2"].get("product_summary", []), use_container_width=True, hide_index=True)

    # 5. Чат
    st.divider()
    user_input = st.chat_input("Задай вопрос по данным...")
    if user_input:
        st.session_state.messages.append({"role": "user", "content": user_input})
        with st.spinner("Думаю..."):
            try:
                answer = ask_claude(st.session_state.messages, build_context(st.session_state.data, st.session_state.compare if st.session_state.compare_loaded else None, st.session_state.placements if st.session_state.placements_loaded else None))
                st.session_state.messages.append({"role": "assistant", "content": answer})
            except Exception as e:
                st.error(f"Ошибка: {e}")
        st.rerun()
else:
    st.info("Выбери период и нажми «Загрузить данные»")
