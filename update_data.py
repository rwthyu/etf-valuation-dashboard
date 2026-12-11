"""Daily valuation data fetcher for the Global Index Temperature Dashboard."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import akshare as ak
import pandas as pd
import requests
import yfinance as yf

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config" / "indices.json"
DATA_DIR = BASE_DIR / "data"
OUTPUT_JSON = DATA_DIR / "dashboard_data.json"
OUTPUT_JS = DATA_DIR / "dashboard_data.js"
PREV_TEMPS_PATH = DATA_DIR / "prev_temps.json"
BOND_CACHE_PATH = DATA_DIR / "bond_cache.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("etf_dashboard")


def calc_percentile(series: list[float], current: float | None) -> float | None:
    """Compute percentile rank (0-100) of current within historical series."""
    if current is None or not series:
        return None
    valid = [x for x in series if x is not None and x > 0]
    if len(valid) < 10:
        return None
    count_le = sum(1 for x in valid if x <= current)
    return round((count_le / len(valid)) * 100.0, 2)


def select_window(
    records: list[tuple[datetime, float]],
    preferred_years: int = 15,
    fallback_years: int = 10,
) -> tuple[list[tuple[datetime, float]], str, float]:
    """Select 15y history if available, else 10y, else all available."""
    if not records:
        return [], "无历史", 0.0
    records = sorted(records, key=lambda x: x[0])
    latest_dt = records[-1][0]
    earliest_dt = records[0][0]
    total_years = (latest_dt - earliest_dt).days / 365.25

    if total_years >= preferred_years - 0.5:
        cutoff = latest_dt - timedelta(days=int(preferred_years * 365.25))
        sliced = [r for r in records if r[0] >= cutoff]
        return sliced, f"近{preferred_years}年", total_years
    if total_years >= fallback_years - 0.5:
        cutoff = latest_dt - timedelta(days=int(fallback_years * 365.25))
        sliced = [r for r in records if r[0] >= cutoff]
        return sliced, f"近{fallback_years}年", total_years
    return records, f"上市以来({total_years:.1f}年)", total_years


def confidence_from_years(years: float) -> str:
    """Map history span in years to confidence label."""
    if years >= 14.5:
        return "高"
    if years >= 9.5:
        return "中高"
    if years >= 5.0:
        return "中"
    return "低"


def fetch_danjuan_snapshot() -> dict[str, dict[str, Any]]:
    """Fetch current valuation snapshot from Danjuan."""
    url = "https://danjuanfunds.com/djapi/index_eva/dj"
    resp = requests.get(url, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    items = resp.json().get("data", {}).get("items", [])
    return {item["index_code"]: item for item in items if "index_code" in item}


def fetch_danjuan_history(code: str, metric: str) -> list[tuple[datetime, float]]:
    """Fetch full PE or PB history series from Danjuan for a given index_code."""
    url = f"https://danjuanfunds.com/djapi/index_eva/{metric}_history/{code}?day=all"
    resp = requests.get(url, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    key = f"index_eva_{metric}_growths"
    rows = resp.json().get("data", {}).get(key, [])
    out: list[tuple[datetime, float]] = []
    for row in rows:
        val = row.get(metric)
        ts = row.get("ts")
        if val is not None and ts is not None and val > 0:
            dt = datetime.fromtimestamp(ts / 1000.0)
            out.append((dt, float(val)))
    return out


def fetch_csindex_latest(symbol: str) -> dict[str, Any] | None:
    """Fetch latest PE and dividend yield from CSIndex via AKShare."""
    try:
        df = ak.index_value_csindex(symbol=symbol)
        if df is None or df.empty:
            return None
        df = df.sort_values("日期")
        latest = df.iloc[-1]
        pe = pd.to_numeric(latest.get("市盈率1"), errors="coerce")
        div_y = pd.to_numeric(latest.get("股息率1"), errors="coerce")
        return {
            "pe": None if pd.isna(pe) else float(pe),
            "div_yield": None if pd.isna(div_y) else float(div_y),
            "val_date": str(latest.get("日期")),
        }
    except Exception as exc:
        logger.warning("CSIndex %s fetch failed: %s", symbol, exc)
        return None


def fetch_yfinance_price_history(ticker: str, years: int = 15) -> dict[str, Any] | None:
    """Fetch long-term closing price history from yfinance for commodities/ETFs."""
    try:
        hist = yf.Ticker(ticker).history(period=f"{years}y")
        if hist is None or hist.empty or "Close" not in hist:
            return None
        closes = hist["Close"].dropna()
        if closes.empty:
            return None
        records = [(idx.to_pydatetime().replace(tzinfo=None), float(val)) for idx, val in closes.items() if val > 0]
        if not records:
            return None
        latest_price = records[-1][1]
        latest_date = records[-1][0].strftime("%Y-%m-%d")
        return {
            "price": latest_price,
            "val_date": latest_date,
            "records": records,
        }
    except Exception as exc:
        logger.warning("yfinance price history %s fetch failed: %s", ticker, exc)
        return None


def fetch_yfinance_snapshot(ticker: str) -> dict[str, Any] | None:
    """Fetch fallback PE/PB/Dividend Yield from yfinance."""
    try:
        info = yf.Ticker(ticker).info
        pe = info.get("trailingPE")
        pb = info.get("priceToBook")
        div_y = info.get("dividendYield")
        roe = (pb / pe * 100.0) if (pe and pb and pe > 0) else None
        return {
            "pe": float(pe) if pe else None,
            "pb": float(pb) if pb else None,
            "div_yield": float(div_y) if div_y else None,
            "roe": roe,
        }
    except Exception as exc:
        logger.warning("yfinance %s fetch failed: %s", ticker, exc)
        return None


def fetch_bond_yields(preferred_years: int = 15) -> dict[str, Any]:
    """Fetch China & US 10Y Treasury yields and historical percentiles."""
    start_str = (datetime.now() - timedelta(days=int(preferred_years * 365.25))).strftime("%Y%m%d")
    try:
        df = ak.bond_zh_us_yield_em(start_date=start_str)
        if df is not None and not df.empty:
            df["日期"] = pd.to_datetime(df["日期"])
            df = df.sort_values("日期")
            cn_series = [
                (row["日期"].to_pydatetime(), float(row["中国国债收益率10年"]))
                for _, row in df.dropna(subset=["中国国债收益率10年"]).iterrows()
            ]
            us_series = [
                (row["日期"].to_pydatetime(), float(row["美国国债收益率10年"]))
                for _, row in df.dropna(subset=["美国国债收益率10年"]).iterrows()
            ]
            cn_latest = cn_series[-1][1] if cn_series else None
            us_latest = us_series[-1][1] if us_series else None
            result = {
                "cn10y": cn_latest,
                "cn10y_pct": calc_percentile([v for _, v in cn_series], cn_latest),
                "us10y": us_latest,
                "us10y_pct": calc_percentile([v for _, v in us_series], us_latest),
                "cn_history": [(d.strftime("%Y-%m-%d"), v) for d, v in cn_series],
                "as_of": df["日期"].iloc[-1].strftime("%Y-%m-%d"),
            }
            BOND_CACHE_PATH.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
            return result
    except Exception as exc:
        logger.warning("AKShare bond_zh_us_yield_em failed: %s", exc)

    if BOND_CACHE_PATH.exists():
        logger.info("Using cached bond yields from %s", BOND_CACHE_PATH.name)
        return json.loads(BOND_CACHE_PATH.read_text(encoding="utf-8"))
    return {"cn10y": None, "cn10y_pct": None, "us10y": None, "us10y_pct": None, "cn_history": []}


def fetch_buffett_index() -> tuple[float | None, float | None]:
    """Try fetching Buffett index (Total Market Cap / GDP) from AKShare."""
    try:
        df = ak.stock_buffett_index_lg()
        if df is not None and not df.empty:
            latest = df.iloc[-1]
            mkt = float(latest["总市值"])
            gdp = float(latest["GDP"])
            val = mkt / gdp * 100.0 if gdp > 0 else None
            hist = (df["总市值"] / df["GDP"] * 100.0).dropna().tolist()
            return val, calc_percentile(hist, val)
    except Exception:
        logger.info("Buffett index skipped (legulegu unreachable in current network); continuing...")
    return None, None


def determine_market_status(all_a_temp: float | None, erp_temp: float | None) -> str:
    """Classify overall market temperature state."""
    vals = [v for v in (all_a_temp, erp_temp) if v is not None]
    if not vals:
        return "数据待更新"
    avg = sum(vals) / len(vals)
    if avg < 15:
        return "极度低估 积极配置"
    if avg < 30:
        return "明显低估 分批买入"
    if avg < 45:
        return "正常偏低 适度分批"
    if avg < 60:
        return "合理区间 均衡持有"
    if avg < 75:
        return "正常偏高 谨慎控制"
    return "高估过热 注意止盈"


def load_prev_temps() -> dict[str, Any]:
    if PREV_TEMPS_PATH.exists():
        try:
            return json.loads(PREV_TEMPS_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"last_date": None, "prev_date": None, "temps": {}, "prev_temps": {}}


def save_prev_temps(state: dict[str, Any]) -> None:
    PREV_TEMPS_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    pref_years = int(config.get("window_years_preferred", 15))
    fall_years = int(config.get("window_years_fallback", 10))

    logger.info("Fetching Danjuan snapshot...")
    dj_snapshot = fetch_danjuan_snapshot()

    logger.info("Fetching China & US 10Y Treasury yields...")
    bond_data = fetch_bond_yields(pref_years)

    logger.info("Fetching Buffett index...")
    buffett_val, buffett_pct = fetch_buffett_index()

    prev_state = load_prev_temps()
    today_str = datetime.now().strftime("%Y.%m.%d")
    if prev_state.get("last_date") and prev_state["last_date"] != today_str:
        prev_state["prev_date"] = prev_state["last_date"]
        prev_state["prev_temps"] = prev_state.get("temps", {})
    prev_temps_map = prev_state.get("prev_temps", {})

    results: list[dict[str, Any]] = []
    new_temps_map: dict[str, float] = {}
    all_a_pe_history: list[tuple[datetime, float]] = []

    indices_cfg = config.get("indices", [])
    total_cnt = len(indices_cfg)
    for pos, item in enumerate(indices_cfg, start=1):
        logger.info("[%d/%d] Updating %s...", pos, total_cnt, item["name"])
        idx_id = item["id"]
        dj_code = item.get("danjuan_code")
        cs_code = item.get("csindex_code")
        yf_etf = item.get("yf_etf")

        pe = pb = pe_pct = pb_pct = div_yield = roe = temp = None
        price = price_pct = None
        price_unit = item.get("price_unit")
        val_date = None
        data_source = "—"
        window_label = "—"
        history_years = 0.0

        if item.get("price_mode") and item.get("yf_symbol"):
            yf_hist = fetch_yfinance_price_history(item["yf_symbol"], pref_years)
            if yf_hist:
                price = yf_hist["price"]
                val_date = yf_hist["val_date"]
                win_recs, window_label, history_years = select_window(yf_hist["records"], pref_years, fall_years)
                price_pct = calc_percentile([v for _, v in win_recs], price)
                if price_pct is not None:
                    temp = round(price_pct, 1)
                data_source = f"yfinance({item['yf_symbol']})"

        if not item.get("price_mode") and dj_code and dj_code in dj_snapshot:
            snap = dj_snapshot[dj_code]
            pe = float(snap["pe"]) if snap.get("pe") else None
            pb = float(snap["pb"]) if snap.get("pb") else None
            div_yield = float(snap["yeild"]) * 100.0 if snap.get("yeild") is not None else None
            roe = float(snap["roe"]) * 100.0 if snap.get("roe") is not None else None
            if (roe is None or roe == 0) and pe and pb and pe > 0:
                roe = pb / pe * 100.0
            ts = snap.get("ts")
            val_date = datetime.fromtimestamp(ts / 1000.0).strftime("%Y-%m-%d") if ts else None
            data_source = "蛋卷指数估值"

            try:
                pe_hist_raw = fetch_danjuan_history(dj_code, "pe")
                pb_hist_raw = fetch_danjuan_history(dj_code, "pb")
                if idx_id == "hsqa":
                    all_a_pe_history = pe_hist_raw
                pe_win, win_label_pe, yrs_pe = select_window(pe_hist_raw, pref_years, fall_years)
                pb_win, win_label_pb, yrs_pb = select_window(pb_hist_raw, pref_years, fall_years)
                pe_pct = calc_percentile([v for _, v in pe_win], pe)
                pb_pct = calc_percentile([v for _, v in pb_win], pb)
                window_label = win_label_pe if yrs_pe >= yrs_pb else win_label_pb
                history_years = max(yrs_pe, yrs_pb)
            except Exception as exc:
                logger.warning("History fetch failed for %s (%s): %s", item["name"], dj_code, exc)

            if pe_pct is None and snap.get("pe_percentile") is not None:
                pe_pct = round(float(snap["pe_percentile"]) * 100.0, 2)
            if pb_pct is None and snap.get("pb_percentile") is not None:
                pb_pct = round(float(snap["pb_percentile"]) * 100.0, 2)

        if not item.get("price_mode") and pe is None and cs_code:
            cs = fetch_csindex_latest(cs_code)
            if cs:
                pe = cs["pe"]
                div_yield = cs["div_yield"]
                val_date = cs["val_date"]
                data_source = "中证指数(CSIndex)"

        if not item.get("price_mode") and pe is None and yf_etf:
            yfd = fetch_yfinance_snapshot(yf_etf)
            if yfd:
                pe = yfd["pe"]
                pb = yfd["pb"]
                div_yield = yfd["div_yield"]
                roe = yfd["roe"]
                data_source = f"yfinance({yf_etf})"

        w_pe = float(item.get("pe_weight", 0.5))
        w_pb = float(item.get("pb_weight", 0.5))
        if pe_pct is not None and pb_pct is not None:
            temp = round(pe_pct * w_pe + pb_pct * w_pb, 1)
        elif pe_pct is not None:
            temp = round(pe_pct, 1)
        elif pb_pct is not None:
            temp = round(pb_pct, 1)

        trend = "flat"
        if temp is not None:
            new_temps_map[idx_id] = temp
            prev_val = prev_temps_map.get(idx_id)
            if prev_val is not None:
                if temp - prev_val > 0.05:
                    trend = "up"
                elif prev_val - temp > 0.05:
                    trend = "down"

        results.append(
            {
                "id": idx_id,
                "name": item["name"],
                "category": item["category"],
                "subgroup": item.get("subgroup"),
                "temp": temp,
                "trend": trend,
                "pe": round(pe, 2) if pe else None,
                "pe_pct": pe_pct,
                "price": round(price, 2) if price is not None else None,
                "price_unit": price_unit,
                "price_pct": price_pct,
                "pb": round(pb, 2) if pb else None,
                "pb_pct": pb_pct,
                "div_yield": round(div_yield, 2) if div_yield is not None else None,
                "roe": round(roe, 2) if roe is not None else None,
                "etf_in": item.get("etf_in", "—"),
                "fund_out": item.get("fund_out", "—"),
                "size": item.get("size", "—"),
                "style": item.get("style", "—"),
                "confidence": confidence_from_years(history_years) if history_years > 0 else "低",
                "history_years": round(history_years, 1),
                "window_label": window_label,
                "data_source": data_source,
                "val_date": val_date,
            }
        )

    # Compute macro indicators (All-A Temp, ERP Temp, Graham Index)
    all_a_row = next((r for r in results if r["id"] == "hsqa"), None)
    all_a_temp = all_a_row["temp"] if all_a_row else None
    all_a_pe = all_a_row["pe"] if all_a_row else None
    cn10y = bond_data.get("cn10y")

    graham_index = None
    graham_pct = None
    erp_temp = None

    if all_a_pe and cn10y and cn10y > 0:
        graham_index = round((1.0 / all_a_pe) / (cn10y / 100.0), 2)
        current_erp = (1.0 / all_a_pe) * 100.0 - cn10y

        # Build historical Graham & ERP series by matching weekly PE with nearest CN10Y yield
        cn_hist_map = {d: v for d, v in bond_data.get("cn_history", [])}
        if cn_hist_map and all_a_pe_history:
            cn_dates = sorted(cn_hist_map.keys())
            graham_hist: list[float] = []
            erp_hist: list[float] = []
            for dt, pe_val in all_a_pe_history:
                if pe_val <= 0:
                    continue
                d_str = dt.strftime("%Y-%m-%d")
                y_val = cn_hist_map.get(d_str)
                if y_val is None:
                    # Find closest prior date
                    prior = [cd for cd in cn_dates if cd <= d_str]
                    if prior:
                        y_val = cn_hist_map[prior[-1]]
                if y_val and y_val > 0:
                    graham_hist.append((1.0 / pe_val) / (y_val / 100.0))
                    erp_hist.append((1.0 / pe_val) * 100.0 - y_val)

            if len(graham_hist) >= 10:
                raw_graham_pct = calc_percentile(graham_hist, graham_index)
                if raw_graham_pct is not None:
                    # Higher Graham index means stocks are cheaper -> lower temperature/percentile
                    graham_pct = round(100.0 - raw_graham_pct, 2)
                erp_pct = calc_percentile(erp_hist, current_erp)
                if erp_pct is not None:
                    # Higher ERP means stocks are cheaper -> lower temperature
                    erp_temp = round(100.0 - erp_pct, 1)

    prev_state["last_date"] = today_str
    prev_state["temps"] = new_temps_map
    save_prev_temps(prev_state)

    payload = {
        "title": config.get("title", "全球指数估值总表"),
        "as_of_date": today_str,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "categories": config.get("categories", []),
        "macro": {
            "all_a_temp": all_a_temp,
            "erp_temp": erp_temp,
            "market_status": determine_market_status(all_a_temp, erp_temp),
            "graham_index": graham_index,
            "graham_pct": graham_pct,
            "buffett_index": round(buffett_val, 1) if buffett_val is not None else None,
            "buffett_pct": buffett_pct,
            "cn10y": round(cn10y, 2) if cn10y is not None else None,
            "cn10y_pct": bond_data.get("cn10y_pct"),
            "us10y": round(bond_data["us10y"], 2) if bond_data.get("us10y") is not None else None,
            "us10y_pct": bond_data.get("us10y_pct"),
        },
        "indices": results,
    }

    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    OUTPUT_JS.write_text(
        "window.DASHBOARD_DATA = " + json.dumps(payload, ensure_ascii=False) + ";\n",
        encoding="utf-8",
    )
    logger.info("Done! Wrote %d indices to %s and %s", len(results), OUTPUT_JSON.name, OUTPUT_JS.name)


if __name__ == "__main__":
    main()
