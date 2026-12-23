"""滴滴 Moka 招聘官网适配器（读 DOM，只抓实习岗）

官网入口：https://app.mokahr.com/apply/didiglobal/6222#/
全量实习列表：https://app.mokahr.com/apply/didiglobal/6222#/jobs?page=N&pageSize=50
  - 共 233 个在招实习生职位（2026-12 实测），5 页
  - 列表接口 /api/outer/ats-apply/website/jobs/module 返回密文，不能解析；
    页面是 SSR/CSR 混合，用 Playwright 等 "发布于" 出现后再读卡片 DOM 是稳定的
  - 列表页只有：职位名 / 发布日期 / 职能 / 学历 / 城市，没有 JD 正文
  - 卡片 a[href^="#/job/"] 的 innerText 里带 "发布于 YYYY-MM-DD"

注意：
  - 不要从主入口（#/）去抓：主入口只有分类入口，没有职位卡片；
  - 直接访问 #/jobs?page=1&pageSize=50 就是全部 233 个职位，不需要按 15+ 个分类翻；
  - 必须 wait_for_selector("text=发布于", timeout=30000)，否则 SPA 还没渲染完会拿到 0 条。
"""

from __future__ import annotations

import re
import time
from datetime import date, datetime

BASE = "https://app.mokahr.com/apply/didiglobal/6222"
LIST_URL = BASE + "/#/jobs?page={page}&pageSize={size}"
JOB_URL = BASE + "/#/job/{job_id}"

# 在页面里执行：只取真正的职位卡片（排除右下角「最新职位」侧栏）。
# 侧栏也是 a[href^="#/job/"]，但它的 innerText 里没有「发布于」。
CARD_JS = r"""
() => {
  const out = [];
  const seen = new Set();
  for (const a of document.querySelectorAll('a[href^="#/job/"]')) {
    const text = (a.innerText || '').trim();
    if (!text.includes('发布于')) continue;       // 排除侧栏
    const href = a.getAttribute('href') || '';
    const m = href.match(/\/job\/([^/?]+)/);
    if (!m) continue;
    const jid = m[1];
    if (seen.has(jid)) continue;
    seen.add(jid);

    const titleEl = a.querySelector('[class*="title-"]');
    const dateEl = a.querySelector('[class*="published-at-"]');
    const lines = text.split('\n').map(s => s.trim()).filter(Boolean);
    const dateLine = lines.find(s => s.startsWith('发布于')) || '';
    let title = titleEl ? (titleEl.innerText || '').trim() : '';
    if (!title) {
      const idx = lines.findIndex(s => s.startsWith('发布于'));
      title = lines.slice(0, idx < 0 ? lines.length : idx)
                   .filter(s => s !== '急')
                   .join(' ')
                   .trim();
    }

    // innerText 形如：
    // 职位名 \n 发布于 2026-12-10 \n 实习 \n 实习 \n | \n 运营 \n 运营 \n | \n 本科 \n 本科 \n | \n 北京市 \n 北京市
    // 按 | 切成 4 段：第 2 段=职能、第 3 段=学历、第 4 段=城市（每段文字会重复一份，取第一条即可）
    const parts = text.split('|').map(s => s.trim()).filter(Boolean);
    const first = (s) => (s || '').split('\n').map(x => x.trim()).filter(Boolean)[0] || '';
    // 有的卡片缺少职能/城市（比如只显示「实习 | 硕士」），所以把 | 后面的各段都交给下面按词性判断
    out.push({
      job_id: jid,
      href,
      title: title,
      date_text: dateEl ? (dateEl.innerText || '').trim() : dateLine,
      fields: parts.slice(1).map(first).filter(Boolean),
      text: text,
    });
  }
  return out;
}
"""


def _parse_date(text: str) -> str:
    m = re.search(r"(\d{4}-\d{2}-\d{2})", text or "")
    return m.group(1) if m else ""


def _days_since(ymd: str) -> int:
    try:
        d = datetime.strptime(ymd, "%Y-%m-%d").date()
        return (date.today() - d).days
    except Exception:
        return -1


_DEGREES = {"本科", "硕士", "博士", "大专", "MBA", "不限"}
_CITY_HINTS = (
    "北京", "上海", "深圳", "广州", "杭州", "南京", "武汉", "成都", "重庆",
    "西安", "天津", "苏州", "合肥", "长沙", "厦门", "宁波", "青岛", "郑州",
    "济南", "无锡", "佛山", "珠海", "东莞", "香港", "新加坡", "远程",
)


def _is_city(text: str) -> bool:
    # 注意：职能名「市场销售」也含「市」字，不能只用 in text；用「以市结尾 / 带 · / 命中城市名」
    return bool(text) and ("·" in text or text.endswith("市") or any(c in text for c in _CITY_HINTS))


def _classify(fields: list[str]) -> tuple[str, str, str]:
    """从 | 分隔出的字段里识别 职能/学历/城市；缺失的项留空。"""
    category = degree = city = ""
    for f in fields or []:
        f = str(f or "").strip()
        if not f:
            continue
        if f in _DEGREES or f.startswith(("本科", "硕士", "博士", "大专")):
            degree = degree or f
        elif _is_city(f):
            city = city or f
        elif not category:
            category = f
    return category, degree, city


def _to_job(card: dict) -> dict:
    pub = _parse_date(card.get("date_text", ""))
    jid = str(card.get("job_id") or "")
    category, _degree, city = _classify(card.get("fields") or [])
    return {
        "company": "滴滴",
        "title": str(card.get("title") or "").strip(),
        "city": city,
        # Moka 列表没有「批次」字段；这里把职能分类放进 batch，看板上更有用
        "batch": category or "实习生",
        "work_type": "实习",
        "job_id": jid,
        "publish_time": pub,
        "published_days": _days_since(pub),
        "url": JOB_URL.format(job_id=jid) if jid else LIST_URL.format(page=1, size=50),
        "category": category,
        "description": "",     # 列表页没有 JD（详情页可读，但本适配器不逐条补，省时间）
        "requirement": "",
    }


def scan(page, *, max_pages: int = 10, page_size: int = 50, verbose: bool = True) -> list[dict]:
    """翻完滴滴全部实习岗位（默认 233 条 / 5 页），返回统一 dict 列表。

    page 参数：调用方已经打开的页面（复用第 1 页）；后续页会临时新建 tab。
    """
    ctx = page.context
    jobs: list[dict] = []
    seen: set[str] = set()
    total_pages: int | None = None

    for page_no in range(1, max_pages + 1):
        pg = page if page_no == 1 else ctx.new_page()
        try:
            pg.goto(
                LIST_URL.format(page=page_no, size=page_size),
                wait_until="domcontentloaded",
                timeout=60000,
            )
            # 关键：等卡片渲染出「发布于」，否则拿到 0 条
            pg.wait_for_selector("text=发布于", timeout=30000)
            pg.wait_for_timeout(2000)  # 等同一页其余卡片渲染完

            # 分页总数（只有第 1 页需要）
            if total_pages is None:
                try:
                    nums = pg.evaluate(
                        "() => [...document.querySelectorAll('button[data-page]')]"
                        ".map(b => parseInt(b.getAttribute('data-page'), 10))"
                        ".filter(n => Number.isFinite(n))"
                    )
                    if nums:
                        total_pages = max(nums)
                except Exception:
                    total_pages = None

            cards = pg.evaluate(CARD_JS)
        finally:
            if pg is not page:
                try:
                    pg.close()
                except Exception:
                    pass

        if not cards:
            break

        new = 0
        for card in cards:
            jid = str(card.get("job_id") or "")
            if not jid or jid in seen:
                continue
            seen.add(jid)
            job = _to_job(card)
            if job["title"]:
                jobs.append(job)
                new += 1

        if verbose:
            print(
                f"      [滴滴] 第 {page_no} 页：卡片 {len(cards)}，新增 {new}，累计 {len(jobs)}"
                f"（总页数 {total_pages or '?'}）"
            )

        if total_pages and page_no >= total_pages:
            break
        if len(cards) < page_size and total_pages is None:
            break
        time.sleep(0.8)

    return jobs
