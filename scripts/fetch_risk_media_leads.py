#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tavily 新闻风险线索 POC；线索不是正式风险案例。"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import re
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests
import yaml


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_QUERY_FILE = ROOT / "config" / "risk_media_queries.yml"
MAX_QUERIES_PER_RUN = 12
MAX_RESULTS_PER_QUERY = 10
TRACKING_PARAMS = {"spm", "from", "source", "ref", "ref_src"}

DERIVATIVE_TERMS = (
    "商品期货", "外汇期货", "股指期货", "期货", "商品期权", "外汇期权",
    "场外期权", "期权", "外汇远期", "远期外汇", "远期结售汇", "远期",
    "利率掉期", "货币掉期", "掉期", "利率互换", "货币互换", "互换",
    "衍生金融工具", "衍生品", "套期保值", "套保",
)
RISK_TERMS = (
    "重大亏损", "重大损失", "亏损", "损失", "爆仓", "强制平仓", "强平",
    "保证金不足", "未经授权", "超授权", "投机", "违规", "处罚", "问询函",
    "监管问询", "内控缺陷", "追责", "整改", "流动性风险",
)
HYPOTHETICAL_TERMS = (
    "若", "如果", "可能", "或将", "一旦", "不排除", "不能排除",
    "风险提示", "风险因素", "假设", "预计",
)
ACTUAL_EVENT_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"(?:实际|累计|合计|确认|发生|产生|造成|导致|形成|录得|出现).{0,24}(?:亏损|损失|爆仓|强制平仓)",
        r"(?:亏损|损失).{0,12}(?:金额|合计|达到|达|为|约|人民币|\d)",
        r"(?:收到|下发|出具|发布).{0,20}(?:问询函|监管问询|关注函)",
        r"(?:受到|遭到|被处以|给予).{0,20}(?:处罚|处分|通报批评|责令整改)",
        r"(?:行政处罚|立案调查|纪律处分|通报批评|责令整改)",
        r"(?:被|遭|发生).{0,12}(?:强制平仓|爆仓)",
        r"(?:未经授权|超授权).{0,20}(?:开展|交易|操作)",
    )
)


def bounded_limits(query_limit: int, max_results: int) -> tuple[int, int]:
    return (
        min(MAX_QUERIES_PER_RUN, max(1, query_limit)),
        min(MAX_RESULTS_PER_QUERY, max(1, max_results)),
    )


def build_search_payload(
    query: str,
    *,
    max_results: int,
    time_range: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    exact_dates = start_date is not None or end_date is not None
    if exact_dates and (not start_date or not end_date):
        raise ValueError("start_date and end_date must be provided together")
    if exact_dates and time_range:
        raise ValueError("time_range cannot be combined with exact dates")
    if not exact_dates and not time_range:
        raise ValueError("provide time_range or an exact date range")
    if exact_dates:
        try:
            start = dt.date.fromisoformat(start_date or "")
            end = dt.date.fromisoformat(end_date or "")
        except ValueError as exc:
            raise ValueError("exact dates must use valid YYYY-MM-DD values") from exc
        if start.isoformat() != start_date or end.isoformat() != end_date:
            raise ValueError("exact dates must use canonical YYYY-MM-DD values")
        if end < start:
            raise ValueError("end_date must not precede start_date")

    payload = {
        "query": query,
        "topic": "news",
        "search_depth": "basic",
        "max_results": max_results,
        "include_answer": False,
        "include_raw_content": False,
        "include_images": False,
        "include_usage": True,
    }
    if exact_dates:
        payload["start_date"] = start_date
        payload["end_date"] = end_date
    else:
        payload["time_range"] = time_range
    return payload


def search_tavily(
    api_key: str,
    query: str,
    *,
    max_results: int,
    time_range: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    session: Any = None,
) -> dict[str, Any]:
    if not api_key:
        raise RuntimeError("缺少环境变量 TAVILY_API_KEY")
    client = session or requests.Session()
    response = client.post(
        "https://api.tavily.com/search",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=build_search_payload(
            query,
            max_results=max_results,
            time_range=time_range,
            start_date=start_date,
            end_date=end_date,
        ),
        timeout=45,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("Tavily 返回了非对象响应")
    return payload


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    if parts.scheme.lower() != "https" or not parts.netloc:
        raise ValueError("媒体线索 URL 必须是 HTTPS")
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_")
        and key.lower() not in TRACKING_PARAMS
    ]
    return urlunsplit(("https", parts.netloc.lower(), parts.path, urlencode(query), ""))


def _unique_matches(text: str, terms: tuple[str, ...]) -> list[str]:
    return [term for term in terms if term in text]


def _is_hypothetical(text: str) -> bool:
    return any(term in text for term in HYPOTHETICAL_TERMS)


def _is_actual_event(text: str) -> bool:
    return any(pattern.search(text) for pattern in ACTUAL_EVENT_PATTERNS)


def article_snippet(snippet: str) -> str:
    """Exclude sidebar/recommendation text from both issuer and fact matching."""
    return re.split(r"推荐阅读[：:]?|相关推荐[：:]?|相关资讯[：:]", snippet, maxsplit=1)[0]


def relevant_contexts(title: str, snippet: str) -> list[str]:
    """仅保留同一局部语境中的已发生衍生品风险，避免跨段拼词。"""
    contexts: list[str] = []
    title = title.strip()
    segments = [title] + [
        segment.strip()
        for segment in re.split(r"[。！？；\n]+", article_snippet(snippet))
        if segment.strip()
    ]
    for index, segment in enumerate(segments):
        if not _unique_matches(segment, DERIVATIVE_TERMS):
            continue
        if not _unique_matches(segment, RISK_TERMS):
            continue
        if _is_hypothetical(segment):
            continue
        if index == 0 or _is_actual_event(segment):
            contexts.append(segment)
    return contexts


def _lead_key(url: str) -> str:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:32]
    return f"tavily:{digest}"


def prepare_leads(
    results: Iterable[dict[str, Any]],
    query_key: str,
) -> list[dict[str, Any]]:
    leads: list[dict[str, Any]] = []
    for result in results:
        title = str(result.get("title") or "").strip()
        snippet = str(result.get("content") or "").strip()
        contexts = relevant_contexts(title, snippet)
        matched_text = "\n".join(contexts)
        derivative = _unique_matches(matched_text, DERIVATIVE_TERMS)
        risk = _unique_matches(matched_text, RISK_TERMS)
        if not title or not contexts:
            continue
        try:
            url = normalize_url(str(result.get("url") or ""))
        except ValueError:
            continue
        leads.append({
            "lead_key": _lead_key(url),
            "provider": "TAVILY",
            "url": url,
            "source_domain": urlsplit(url).netloc,
            "title": title,
            "snippet": snippet[:1000] or None,
            "published_at": result.get("published_date"),
            "code": None,
            "company_name": None,
            "query_keys": [query_key],
            "matched_derivative_terms": derivative,
            "matched_risk_terms": risk,
            "provider_score": result.get("score"),
            "status": "new",
            "need_review": True,
            "official_corroborated": False,
            "raw_metadata": {"matched_contexts": contexts[:3]},
        })
    return leads


def merge_leads(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    order: list[str] = []
    merged: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = row["lead_key"]
        if key not in merged:
            order.append(key)
            merged[key] = dict(row)
            continue
        current = merged[key]
        query_keys = list(dict.fromkeys(current["query_keys"] + row["query_keys"]))
        derivative = list(dict.fromkeys(
            current["matched_derivative_terms"] + row["matched_derivative_terms"]
        ))
        risk = list(dict.fromkeys(
            current["matched_risk_terms"] + row["matched_risk_terms"]
        ))
        current_score = float(current.get("provider_score") or 0)
        new_score = float(row.get("provider_score") or 0)
        if new_score > current_score:
            merged[key] = dict(row)
            current = merged[key]
        current["query_keys"] = query_keys
        current["matched_derivative_terms"] = derivative
        current["matched_risk_terms"] = risk
    return [merged[key] for key in order]


def issuer_resolver(companies: Iterable[dict[str, Any]]):
    try:
        from scripts.risk_quality import explicit_stock_codes, company_name_present
    except ModuleNotFoundError:
        from risk_quality import explicit_stock_codes, company_name_present
    candidates: list[tuple[str, str]] = []
    names_by_code: dict[str, str] = {}
    for company in companies:
        code = str(company.get("code") or "").strip()
        if code:
            names_by_code[code] = str(company.get("name") or company.get("full_name") or company.get("company_name") or "").strip()
        for field in ("full_name", "name", "company_name"):
            name = str(company.get(field) or "").strip()
            if code and len(name) >= 3:
                candidates.append((name, code))
    candidates.sort(key=lambda item: len(item[0]), reverse=True)

    def identify(text: str, *, headline: bool = False):
        codes = explicit_stock_codes(text)
        named = [(name, code) for name, code in candidates if name in text and
                 (company_name_present(name, text) or (headline and len(name) == 3
                  and re.match(r"^(?:\[.*?\]\s*)?" + re.escape(name), text)))]
        # Ignore nested shorter aliases, but never guess between multiple issuers.
        distinct = {code for name, code in named if not any(name != other and name in other for other, _ in named)}
        signals = codes | distinct
        code = next(iter(signals)) if len(signals) == 1 else None
        return bool(signals), code if names_by_code.get(code) else None

    return identify, names_by_code


def match_companies(
    rows: Iterable[dict[str, Any]], companies: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    identify, names_by_code = issuer_resolver(companies)
    out: list[dict[str, Any]] = []
    for row in rows:
        clean = dict(row)
        headline_signal, matched_code = identify(str(clean.get("title") or ""), headline=True)
        if not headline_signal:
            _, matched_code = identify(article_snippet(str(clean.get("snippet") or "")))
        clean.update(code=matched_code, company_name=names_by_code.get(matched_code),
                     status="matched" if matched_code else "new")
        out.append(clean)
    return out


def persist_leads(rows: list[dict[str, Any]], sb_request_func: Any) -> int:
    """Use the database merge policy so discovery never resets review-owned fields."""
    if not rows:
        return 0
    response = sb_request_func(
        "POST",
        "rpc/upsert_risk_media_leads",
        json_body={"p_rows": rows},
    )
    value = response.json()
    return int(value or 0)


def load_queries(path: Path = DEFAULT_QUERY_FILE) -> list[dict[str, str]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    queries = data.get("queries") or []
    if not isinstance(queries, list):
        raise ValueError("risk media queries must be a list")
    out: list[dict[str, str]] = []
    for item in queries:
        key = str(item.get("key") or "").strip()
        query = str(item.get("query") or "").strip()
        if key and query:
            out.append({"key": key, "query": query})
    if not out:
        raise ValueError("risk media query list is empty")
    return out


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="采集 Tavily 衍生品风险新闻线索")
    parser.add_argument("--query-file", type=Path, default=DEFAULT_QUERY_FILE)
    parser.add_argument("--query-limit", type=int, default=1)
    parser.add_argument("--max-results", type=int, default=3)
    parser.add_argument("--time-range", choices=("day", "week", "month"), default="day")
    parser.add_argument("--write", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    try:
        from scripts.common import env, log, sb_request, sb_select, snapshot_csv
    except ModuleNotFoundError:
        from common import env, log, sb_request, sb_select, snapshot_csv

    query_limit, max_results = bounded_limits(args.query_limit, args.max_results)
    queries = load_queries(args.query_file)[:query_limit]
    api_key = env("TAVILY_API_KEY", required=True)
    rows: list[dict[str, Any]] = []
    credits_used = 0
    for index, item in enumerate(queries, start=1):
        log(f"Tavily news {index}/{len(queries)}: {item['key']}")
        response = search_tavily(
            api_key or "",
            item["query"],
            max_results=max_results,
            time_range=args.time_range,
        )
        credits_used += int((response.get("usage") or {}).get("credits") or 1)
        rows.extend(prepare_leads(response.get("results") or [], item["key"]))
        if credits_used > query_limit:
            raise RuntimeError("Tavily 单次搜索消耗超过免费预算假设，已停止后续查询")

    leads = merge_leads(rows)
    log(f"Tavily 使用 {credits_used} credits；双词门槛线索 {len(leads)} 条")
    snapshot_csv("risk_media_leads", leads)
    if not args.write:
        log("dry-run：未写入 Supabase")
        return

    companies = sb_select(
        "companies",
        {"select": "code,name,full_name"},
        paginate=True,
    )
    leads = match_companies(leads, companies)
    count = persist_leads(leads, sb_request)
    log(f"已幂等写入 risk_media_leads：{count} 条")


if __name__ == "__main__":
    main()
