"""百度校园招聘适配器（纯 HTTP，不用浏览器）

实测（2026-12-27）：
  POST https://talent.baidu.com/httservice/getPostListNew
  form: recruitType=INTERN&pageSize=20&keyWord=&curPage=1&projectType=
  → {"status":"ok","data":{"total":"451","list":[{name, postId, jobId, postType,
      publishDate, workPlace, projectType, serviceCondition, workContent, ...}]}}

说明：
  - 实习生招聘列表共 451 条，pageSize 最大 20（30 会报 Illegal argument）
  - 列表接口直接返回工作职责/任职要求，不用再点详情
  - 详情页：https://talent.baidu.com/jobs/detail/INTERN/{postId}
  - 校招官网的筛选方向由 run_all.py 统一做（只留数据方向）
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from datetime import date, datetime

from .bytedance import Job

BASE = "https://talent.baidu.com"
API = f"{BASE}/httservice/getPostListNew"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _post(page: int, page_size: int = 20) -> dict:
    body = urllib.parse.urlencode(
        {"recruitType": "INTERN", "pageSize": str(page_size), "keyWord": "", "curPage": str(page), "projectType": ""}
    ).encode()
    req = urllib.request.Request(
        API,
        data=body,
        headers={
            "User-Agent": UA,
            "Referer": f"{BASE}/jobs/list?recruitType=INTERN",
            "Origin": BASE,
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json, text/plain, */*",
        },
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=30) as resp:
        return json.loads(resp.read())


def _days(ymd: str) -> int:
    try:
        return (date.today() - datetime.strptime(ymd[:10], "%Y-%m-%d").date()).days
    except Exception:  # noqa: BLE001
        return -1


def to_job(item: dict) -> Job:
    post_id = str(item.get("postId") or item.get("jobId") or "")
    title = str(item.get("name") or "").strip()
    place = str(item.get("workPlace") or "").strip()
    pub = str(item.get("publishDate") or "")[:10]
    return Job(
        company="百度",
        title=title,
        city=place,
        batch=str(item.get("projectType") or "日常实习项目"),
        work_type="实习",
        job_id=post_id,
        publish_time=pub,
        published_days=_days(pub),
        url=f"{BASE}/jobs/detail/INTERN/{post_id}" if post_id else f"{BASE}/jobs/list?recruitType=INTERN",
        category=str(item.get("postType") or ""),
        description=str(item.get("workContent") or "")[:4000],
        requirement=str(item.get("serviceCondition") or "")[:4000],
        raw={"postType": item.get("postType"), "projectType": item.get("projectType")},
    )


def scan(*, page_size: int = 20, max_pages: int = 100, verbose: bool = True) -> list[Job]:
    """翻完百度「实习生招聘」全部职位（当前 451 条，约 23 页）。"""
    out: list[Job] = []
    seen: set[str] = set()
    page = 1
    total = 0
    while page <= max_pages:
        payload = _post(page, page_size)
        if payload.get("status") != "ok":
            if verbose:
                print(f"      百度第 {page} 页失败：{payload.get('message') or payload}")
            break
        data = payload.get("data") or {}
        items = data.get("list") or []
        if page == 1:
            total = int(data.get("total") or 0)
        if not items:
            break
        for item in items:
            job = to_job(item)
            if job.job_id and job.title and job.job_id not in seen:
                seen.add(job.job_id)
                out.append(job)
        if verbose and (page == 1 or page % 5 == 0 or len(out) >= total):
            print(f"      百度第 {page} 页 → 累计 {len(out)}/{total}")
        if total and len(out) >= total:
            break
        page += 1
        time.sleep(0.2)
    return out
