import html
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import requests
import streamlit as st
import streamlit.components.v1 as components

# -----------------------------
# Portfolio setup
# -----------------------------
COMPANIES = [
    {
        "name": "Siemens Healthineers",
        # Symbol is tried first. If Marketaux does not find it, the app falls back to keyword search.
        "symbols": ["SHL.DE"],
        "company_search": '("Siemens Healthineers" | "Siemens Healthineers AG" | "Varian" | "Varian Medical Systems")',
        "sector_search": '("medical imaging" | "radiotherapy" | "diagnostics" | "healthcare equipment" | "hospital spending" | "medical devices") +(market | demand | outlook | regulation | spending | hospitals | earnings | guidance | revenue | margins)',
        "note": "Direct: Siemens Healthineers / Varian. Sector: imaging, diagnostics, radiotherapy, hospital equipment spending.",
    },
    {
        "name": "ANTA Sports",
        "symbols": ["2020.HK"],
        "company_search": '("ANTA Sports" | "Anta Sports Products" | "FILA China" | "Amer Sports")',
        "sector_search": '("China consumer" | "China retail sales" | "sportswear" | "athletic apparel" | "Chinese consumer demand" | "Hong Kong stocks") +(market | demand | outlook | earnings | retail | consumption | luxury | apparel | margins)',
        "note": "Direct: ANTA, FILA China, Amer Sports. Sector: China consumer demand, retail, sportswear.",
    },
    {
        "name": "Tomra",
        "symbols": ["TOM.OL"],
        "company_search": '("Tomra" | "Tomra Systems" | "Tomra Systems ASA")',
        "sector_search": '("deposit return" | "reverse vending" | "recycling regulation" | "bottle recycling" | "waste sorting" | "circular economy") +(market | regulation | law | Europe | demand | recycling | plastic | packaging)',
        "note": "Direct: Tomra. Sector: deposit return schemes, reverse vending, waste sorting, recycling regulation.",
    },
    {
        "name": "Verbund",
        "symbols": ["VER.VI"],
        "company_search": '("Verbund" | "Verbund AG" | "Austrian utility")',
        "sector_search": '("Austrian electricity" | "European power prices" | "hydropower" | "electricity prices" | "energy regulation" | "renewable power") +(market | demand | regulation | Europe | Austria | power | energy | prices | grids)',
        "note": "Direct: Verbund. Sector: electricity prices, hydropower, European energy regulation.",
    },
]

# Bigger default list because Reuters/Bloomberg/FT often return few/no free results for smaller European/Asian names.
# These are still finance/news sources, but you can remove any source in the sidebar.
DEFAULT_TRUSTED_DOMAINS = [
    "reuters.com",
    "bloomberg.com",
    "ft.com",
    "wsj.com",
    "barrons.com",
    "cnbc.com",
    "marketwatch.com",
    "morningstar.com",
    "investing.com",
    "finance.yahoo.com",
    "businessinsider.com",
    "marketscreener.com",
    "seekingalpha.com",
    "nasdaq.com",
    "rttnews.com",
    "proactiveinvestors.com",
    "sharecast.com",
    "bbc.com",
]

PUBLISHER_NAMES = {
    "reuters.com": "Reuters",
    "bloomberg.com": "Bloomberg",
    "ft.com": "Financial Times",
    "wsj.com": "Wall Street Journal",
    "barrons.com": "Barron's",
    "cnbc.com": "CNBC",
    "marketwatch.com": "MarketWatch",
    "morningstar.com": "Morningstar",
    "investing.com": "Investing.com",
    "finance.yahoo.com": "Yahoo Finance",
    "businessinsider.com": "Business Insider",
    "marketscreener.com": "MarketScreener",
    "seekingalpha.com": "Seeking Alpha",
    "nasdaq.com": "Nasdaq",
    "rttnews.com": "RTTNews",
    "proactiveinvestors.com": "Proactive Investors",
    "sharecast.com": "Sharecast",
    "bbc.com": "BBC",
}

EXCLUDE_WORDS = [
    "job", "jobs", "career", "careers", "hiring", "coupon", "discount", "promo",
    "advertisement", "sponsored", "press release distribution", "lawsuit alert",
]

# -----------------------------
# Page setup
# -----------------------------
st.set_page_config(page_title="Portfolio News Dashboard", page_icon="📰", layout="wide")

st.markdown(
    """
    <style>
    .main .block-container {padding-top: 1.5rem; padding-bottom: 2rem; max-width: 1550px;}
    .small-muted {color: #9ca3af; font-size: 0.9rem;}
    </style>
    """,
    unsafe_allow_html=True,
)

# -----------------------------
# Helpers
# -----------------------------
def get_api_key() -> str:
    try:
        key = st.secrets["MARKETAUX_API_KEY"]
    except Exception:
        key = os.environ.get("MARKETAUX_API_KEY", "")
    return str(key).strip()


def clean_text(value: str) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def short_summary(article: dict, max_chars: int = 560) -> str:
    description = clean_text(article.get("description", ""))
    snippet = clean_text(article.get("snippet", ""))
    text = description or snippet

    if description and snippet and snippet.lower() not in description.lower() and len(description) < 250:
        text = f"{description} {snippet}"

    text = clean_text(text)
    if not text:
        return "No short summary was provided by the API for this article."
    if len(text) > max_chars:
        text = text[: max_chars - 1].rsplit(" ", 1)[0] + "…"
    return text


def domain_from_url(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower()
        return host.replace("www.", "")
    except Exception:
        return ""


def publisher_name(source: str, url: str = "") -> str:
    source = clean_text(source).lower().replace("www.", "") or domain_from_url(url)
    for domain, name in PUBLISHER_NAMES.items():
        if source == domain or source.endswith("." + domain) or domain in source:
            return name
    if not source:
        return "Source"
    parts = source.split(".")
    return parts[-2].replace("-", " ").title() if len(parts) >= 2 else source.title()


def format_date(date_value: str) -> str:
    if not date_value:
        return ""
    try:
        dt = datetime.fromisoformat(str(date_value).replace("Z", "+00:00"))
        return dt.strftime("%d %b %Y")
    except Exception:
        return str(date_value)[:10]


def contains_excluded_word(article: dict) -> bool:
    haystack = " ".join([
        clean_text(article.get("title", "")),
        clean_text(article.get("description", "")),
        clean_text(article.get("snippet", "")),
    ]).lower()
    return any(re.search(rf"\b{re.escape(word.lower())}\b", haystack) for word in EXCLUDE_WORDS)


def deduplicate_articles(articles: list[dict]) -> list[dict]:
    seen = set()
    unique = []
    for article in articles:
        url = clean_text(article.get("url", "")).lower()
        title = clean_text(article.get("title", "")).lower()
        key = url or title
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(article)
    return unique


def marketaux_get(api_key: str, params: dict) -> tuple[list[dict], dict]:
    response = requests.get("https://api.marketaux.com/v1/news/all", params=params, timeout=25)
    if response.status_code != 200:
        raise RuntimeError(f"Marketaux error {response.status_code}: {response.text[:700]}")
    payload = response.json()
    return payload.get("data", []) or [], payload.get("meta", {}) or {}


@st.cache_data(ttl=60 * 60, show_spinner=False)
def fetch_marketaux_news(
    api_key: str,
    search_query: str,
    trusted_domains: tuple[str, ...],
    days_back: int,
    limit: int,
    symbols: tuple[str, ...] = (),
    mode: str = "search",
) -> tuple[list[dict], dict]:
    """Fetch recent finance news. For company news, try ticker/symbol search first, then keyword fallback."""
    published_after = (datetime.now(timezone.utc) - timedelta(days=days_back)).strftime("%Y-%m-%d")

    base_params = {
        "api_token": api_key,
        "language": "en",
        "published_after": published_after,
        "domains": ",".join(trusted_domains),
        "group_similar": "true",
        "limit": limit,
        "page": 1,
    }

    meta_debug = {"used_method": "search", "found": None, "returned": None}
    articles = []

    # 1) For direct company news, try Marketaux entity/symbol matching first.
    if mode == "company" and symbols:
        symbol_params = dict(base_params)
        symbol_params.update(
            {
                "symbols": ",".join(symbols),
                "must_have_entities": "true",
                "filter_entities": "true",
                "sort": "entity_match_score",
                "sort_order": "desc",
            }
        )
        articles, meta = marketaux_get(api_key, symbol_params)
        meta_debug = {"used_method": "symbols", "found": meta.get("found"), "returned": meta.get("returned")}

    # 2) Fallback to keyword search if symbol search returns nothing.
    if not articles:
        search_params = dict(base_params)
        search_params.update({"search": search_query, "sort": "published_at"})
        articles, meta = marketaux_get(api_key, search_params)
        meta_debug = {"used_method": "keyword search", "found": meta.get("found"), "returned": meta.get("returned")}

    articles = [a for a in articles if not contains_excluded_word(a)]
    articles = deduplicate_articles(articles)
    articles = sorted(articles, key=lambda a: a.get("published_at", ""), reverse=True)
    return articles[:limit], meta_debug


def render_news_table(articles: list[dict], height_per_row: int = 132) -> None:
    if not articles:
        st.info("No recent trusted-source articles found for this section. Try increasing days back or selecting more trusted domains.")
        return

    rows = []
    for article in articles:
        url = clean_text(article.get("url", ""))
        title = clean_text(article.get("title", "Untitled article"))
        summary = short_summary(article)
        date = format_date(article.get("published_at", ""))
        source = clean_text(article.get("source", "")) or domain_from_url(url)
        publisher = publisher_name(source, url)

        safe_url = html.escape(url, quote=True)
        title_html = html.escape(title)
        summary_html = html.escape(summary)
        date_html = html.escape(date)
        publisher_html = html.escape(publisher)

        if url:
            title_cell = f'<a href="{safe_url}" target="_blank" rel="noopener noreferrer">{title_html}</a>'
            publisher_cell = f'<a href="{safe_url}" target="_blank" rel="noopener noreferrer">{publisher_html}</a>'
        else:
            title_cell = title_html
            publisher_cell = publisher_html

        rows.append(
            f"<tr>"
            f"<td class='title'>{title_cell}</td>"
            f"<td class='summary'>{summary_html}</td>"
            f"<td class='spacer'></td>"
            f"<td class='date'>{date_html}</td>"
            f"<td class='publisher'>{publisher_cell}</td>"
            f"</tr>"
        )

    table_html = "".join(
        [
            "<!doctype html><html><head><meta charset='utf-8'>",
            "<style>",
            "html, body { margin:0; padding:0; background:#0e1117; color:#fafafa; font-family: Arial, sans-serif; }",
            ".wrap { padding: 0; }",
            "table.news-table { width:100%; border-collapse: collapse; table-layout: fixed; font-size:15px; }",
            "th { text-align:left; background:#1f2937; color:#f9fafb; border-bottom:1px solid #374151; padding:10px 12px; font-weight:700; }",
            "td { border-bottom:1px solid #374151; vertical-align:top; padding:12px; line-height:1.45; word-wrap:break-word; overflow-wrap:anywhere; }",
            "td.title { width:25%; font-weight:650; }",
            "td.summary { width:48%; }",
            "td.spacer { width:3%; background:#111827; }",
            "td.date { width:11%; white-space:nowrap; color:#d1d5db; }",
            "td.publisher { width:13%; font-weight:650; }",
            "a { color:#60a5fa; text-decoration:none; } a:hover { text-decoration:underline; }",
            "</style></head><body><div class='wrap'>",
            "<table class='news-table'><thead><tr>",
            "<th>Title of Article</th><th>Short Summary</th><th></th><th>Date</th><th>Publisher</th>",
            "</tr></thead><tbody>",
            *rows,
            "</tbody></table></div></body></html>",
        ]
    )

    components.html(table_html, height=70 + height_per_row * len(articles), scrolling=False)

# -----------------------------
# App UI
# -----------------------------
st.title("📰 Portfolio News Dashboard")
st.markdown(
    "This dashboard shows recent, trusted-source news for each portfolio company. "
    "Each company tab is split into **Company News** and **Sector News / Events Affecting the Company**."
)

api_key = get_api_key()
if not api_key:
    st.error('No Marketaux API key found. Add it in Streamlit secrets as `MARKETAUX_API_KEY = "your_key_here"`.')
    st.stop()

with st.sidebar:
    st.header("Settings")
    days_back = st.slider("Only show articles from the last X days", 1, 30, 30, 1)
    articles_per_section = st.slider(
        "Articles per section",
        3,
        5,
        3,
        1,
        help="On the Marketaux free plan, 3 is usually the realistic maximum per request.",
    )
    selected_domains = st.multiselect(
        "Trusted source domains",
        options=DEFAULT_TRUSTED_DOMAINS,
        default=DEFAULT_TRUSTED_DOMAINS,
    )
    show_debug = st.checkbox("Show API debug info", value=False)
    st.caption("Tip: if a section is empty, allow more trusted domains or increase the days-back filter.")
    if st.button("Refresh now"):
        st.cache_data.clear()
        st.rerun()

if not selected_domains:
    st.warning("Select at least one trusted domain in the sidebar.")
    st.stop()

tabs = st.tabs([company["name"] for company in COMPANIES])

for tab, company in zip(tabs, COMPANIES):
    with tab:
        st.subheader(company["name"])
        st.caption(company["note"])

        col1, col2 = st.columns([1, 1])
        with col1:
            st.markdown(f"**Company search:** `{company['company_search']}`")
        with col2:
            st.markdown(f"**Sector search:** `{company['sector_search']}`")

        st.markdown("### Company News")
        st.markdown('<div class="small-muted">Direct articles about the company itself.</div>', unsafe_allow_html=True)
        with st.spinner(f"Loading company news for {company['name']}..."):
            try:
                company_articles, company_meta = fetch_marketaux_news(
                    api_key=api_key,
                    search_query=company["company_search"],
                    trusted_domains=tuple(selected_domains),
                    days_back=days_back,
                    limit=articles_per_section,
                    symbols=tuple(company.get("symbols", [])),
                    mode="company",
                )
                if show_debug:
                    st.caption(f"Company-news API method: {company_meta}")
                render_news_table(company_articles)
            except Exception as exc:
                st.error(f"Could not load company news: {exc}")

        st.markdown("### Sector News / Events Affecting the Company")
        st.markdown(
            '<div class="small-muted">Broader sector events that may influence the company, even if the article does not mention the company directly.</div>',
            unsafe_allow_html=True,
        )
        with st.spinner(f"Loading sector news for {company['name']}..."):
            try:
                sector_articles, sector_meta = fetch_marketaux_news(
                    api_key=api_key,
                    search_query=company["sector_search"],
                    trusted_domains=tuple(selected_domains),
                    days_back=days_back,
                    limit=articles_per_section,
                    mode="sector",
                )
                if show_debug:
                    st.caption(f"Sector-news API method: {sector_meta}")
                render_news_table(sector_articles)
            except Exception as exc:
                st.error(f"Could not load sector news: {exc}")

st.markdown("---")
st.caption("Personal research dashboard only, not investment advice. Always read the original linked source before making decisions.")
