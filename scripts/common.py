#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
common.py —— 全项目公共工具
============================
职责：.env 加载 / Supabase PostgREST 封装 / 重试退避 / 运行快照。
所有脚本共享同一套写库行为：幂等 upsert、分页 select、指数退避。

设计约定（沿用 build_companies v4 标准）：
- 自动加载仓库根目录 .env（本地）；Actions 里直接读环境变量。
- 任何网络调用失败都指数退避重试，最终失败抛异常让上层决定。
- 运行时可在 output/ 落 CSV/JSON 快照备查（snapshot_*）。
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "output"


def llm_model() -> str:
    return os.getenv("LLM_MODEL") or "MiniMax-M4"


def retryable(rows, capacity, *, periodic=False):
    """One recovery attempt; keep the receipt in note across metadata refreshes."""
    def eligible(note):
        if periodic:
            # One migration retry for legacy interrupted workers, never for explicit failures.
            return note.startswith(("抽取处理中", "抽取失败:")) or note == "自动补提: 处理中；再次中断需人工复核"
        return not note.startswith("自动补提:")
    return [row for row in rows if eligible(row.get("note") or "")][:max(0, capacity)]


def recover_queue(table, params, queued, capacity):
    """Only scheduled serial queues can pick up old failures, never explicit IDs."""
    if capacity <= 0 or os.getenv("GITHUB_EVENT_NAME") != "schedule":
        return queued
    periodic = table == "periodic_reports"
    key = "report_id" if periodic else "ann_id"
    failed = sb_select(table, {**params, "status":"eq.failed", "order":key+".asc",
                              "select":params["select"] + ("" if periodic else ",note"),
                              "updated_at":"lt." + (dt.datetime.now(dt.timezone.utc) -
                                                   dt.timedelta(hours=6)).isoformat(),
                              "limit":"1000"})
    retries = retryable(failed, min(capacity, 4 if periodic else 16), periodic=periodic)
    if failed:
        print(f"::warning::{table} 超过6小时失败 {len(failed)} 条，本轮补提 {len(retries)} 条")
    return queued + [dict(row, auto_retry=True) for row in retries]


def retry_note(row, note):
    return ("自动补提: " if row.get("auto_retry") else "") + note


CN_TZ = ZoneInfo("Asia/Shanghai")

load_dotenv(ROOT / ".env")  # 本地开发自动加载；CI 中无 .env 也不报错

RETRY_BACKOFF = [2, 8, 30, 90]  # 秒


def log(msg: str) -> None:
    ts = dt.datetime.now(CN_TZ).strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def warn(msg: str) -> None:
    print(f"[WARN] {msg}", file=sys.stderr, flush=True)


def beijing_now() -> dt.datetime:
    return dt.datetime.now(CN_TZ)


def beijing_today() -> dt.date:
    return beijing_now().date()


def env(name: str, default: str | None = None, required: bool = False) -> str | None:
    val = os.getenv(name, default)
    if required and not val:
        raise RuntimeError(f"缺少环境变量 {name}（本地填 .env，Actions 填 repo Secrets）")
    return val


def validate_report_ids(
    report_ids: list[str] | None,
    max_count: int = 10,
) -> list[str]:
    """验证可进入 PostgREST in.(...) 的巨潮数字报告 ID。"""
    if not report_ids:
        return []
    if len(report_ids) > max_count:
        raise ValueError(f"单次最多显式处理 {max_count} 个 report_id")
    validated: list[str] = []
    for value in report_ids:
        report_id = str(value or "").strip()
        if not re.fullmatch(r"\d{6,20}", report_id):
            raise ValueError("report_id 必须是单个 6—20 位数字，不允许逗号或过滤表达式")
        if report_id not in validated:
            validated.append(report_id)
    return validated


# ----------------------------- Supabase PostgREST -----------------------------
def _sb_base() -> tuple[str, dict]:
    url = env("SUPABASE_URL", required=True).rstrip("/")
    key = env("SUPABASE_SERVICE_ROLE_KEY", required=True)
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    return f"{url}/rest/v1", headers


def sb_request(method: str, path: str, *, params: dict | None = None,
               json_body: Any = None, extra_headers: dict | None = None) -> requests.Response:
    """对 PostgREST 的请求，带指数退避。4xx（除 429）视为逻辑错误立即抛出。"""
    base, headers = _sb_base()
    if extra_headers:
        headers = {**headers, **extra_headers}
    last_err = None
    for i, backoff in enumerate([0] + RETRY_BACKOFF):
        if backoff:
            warn(f"Supabase 请求重试第 {i} 次，先休眠 {backoff}s ...")
            time.sleep(backoff)
        try:
            r = requests.request(method, f"{base}/{path.lstrip('/')}",
                                 params=params, json=json_body,
                                 headers=headers, timeout=60)
            if r.status_code in (200, 201, 204, 206):
                return r
            if 400 <= r.status_code < 500 and r.status_code != 429:
                raise RuntimeError(f"PostgREST {r.status_code}: {r.text[:400]}")
            last_err = f"HTTP {r.status_code}: {r.text[:200]}"
        except requests.RequestException as e:
            last_err = repr(e)
    raise RuntimeError(f"Supabase 请求最终失败: {method} {path} | {last_err}")


def sb_upsert(table: str, rows: list[dict], on_conflict: str,
              *, resolution: str = "merge-duplicates", chunk: int = 300) -> int:
    """幂等批量 upsert。
    resolution=merge-duplicates：冲突时用 payload 中出现的列覆盖（未出现的列不动）。
    resolution=ignore-duplicates：冲突时跳过（只插新行，用于审计补捞）。
    """
    if not rows:
        return 0
    total = 0
    for i in range(0, len(rows), chunk):
        batch = rows[i:i + chunk]
        sb_request("POST", table,
                   params={"on_conflict": on_conflict},
                   json_body=batch,
                   extra_headers={"Prefer": f"resolution={resolution},return=minimal"})
        total += len(batch)
    return total


def sb_insert(table: str, rows: list[dict], *, chunk: int = 300) -> int:
    if not rows:
        return 0
    total = 0
    for i in range(0, len(rows), chunk):
        sb_request("POST", table, json_body=rows[i:i + chunk],
                   extra_headers={"Prefer": "return=minimal"})
        total += len(rows[i:i + chunk])
    return total


def sb_select(table: str, params: dict, *, paginate: bool = False,
              page_size: int = 1000) -> list[dict]:
    """select。paginate=True 时用 limit/offset 翻完全部结果。"""
    if not paginate:
        r = sb_request("GET", table, params=params)
        return r.json()
    out: list[dict] = []
    offset = 0
    while True:
        p = {**params, "limit": page_size, "offset": offset}
        rows = sb_request("GET", table, params=p).json()
        out.extend(rows)
        if len(rows) < page_size:
            return out
        offset += page_size


def sb_update(table: str, filters: dict, patch: dict) -> None:
    sb_request("PATCH", table, params=filters, json_body=patch,
               extra_headers={"Prefer": "return=minimal"})


def sb_delete(table: str, filters: dict) -> None:
    sb_request("DELETE", table, params=filters,
               extra_headers={"Prefer": "return=minimal"})


# ----------------------------- 运行快照 -----------------------------
def snapshot_csv(name: str, rows: list[dict]) -> Path | None:
    """把本次运行结果落 output/ 备查。rows 为空则不落盘。"""
    if not rows:
        return None
    OUTPUT_DIR.mkdir(exist_ok=True)
    ts = beijing_now().strftime("%Y%m%d_%H%M%S")
    path = OUTPUT_DIR / f"{name}_{ts}.csv"
    keys: list[str] = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: (json.dumps(v, ensure_ascii=False)
                            if isinstance(v, (list, dict)) else v)
                        for k, v in r.items()})
    log(f"快照已落盘: {path.relative_to(ROOT)}（{len(rows)} 行）")
    return path


def snapshot_json(name: str, payload: Any) -> Path:
    """把结构化运行证据落为 UTF-8 JSON，供候选页与模型结果复核。"""
    OUTPUT_DIR.mkdir(exist_ok=True)
    ts = beijing_now().strftime("%Y%m%d_%H%M%S")
    path = OUTPUT_DIR / f"{name}_{ts}.json"
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, default=str)
    log(f"快照已落盘: {path.relative_to(ROOT)}")
    return path
