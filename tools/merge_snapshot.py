# -*- coding: utf-8 -*-
"""把本次抓取结果与上一版快照合并，避免某家公司抓取失败时把它整个从看板抹掉。

规则（按公司）：
  · 本次有结果，且数量没有异常骤降  → 用本次结果
  · 本次 0 条（抓取异常/超时）      → 沿用上一版该公司的岗位
  · 本次数量 < 上一版 30%（旧数量 ≥20）→ 视为抓取不完整，沿用上一版该公司的岗位

用法：
    python tools/merge_snapshot.py --new data/exports/jobs-xxx.csv \
        --old data/latest/jobs.csv --out data/latest/jobs.csv
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

FIELDS = ["score", "company", "title", "city", "batch", "work_type", "direction",
          "publish_time", "published_days", "job_id", "url", "reasons", "description", "requirement"]


def read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return [dict(r) for r in csv.DictReader(fh)]


def merge(new_rows: list[dict], old_rows: list[dict]) -> tuple[list[dict], list[str]]:
    new_by_co = Counter(r.get("company", "") for r in new_rows)
    old_by_co = Counter(r.get("company", "") for r in old_rows)
    notes: list[str] = []
    out: list[dict] = []
    carry_companies: set[str] = set()

    all_companies = sorted(set(new_by_co) | set(old_by_co))
    for co in all_companies:
        n_new, n_old = new_by_co.get(co, 0), old_by_co.get(co, 0)
        if n_new == 0 and n_old > 0:
            carry_companies.add(co)
            notes.append(f"[沿用上一版] {co}：本次抓到 0 条（上次 {n_old} 条）→ 保留上次的岗位")
        elif n_old >= 20 and n_new < n_old * 0.3:
            carry_companies.add(co)
            notes.append(f"[沿用上一版] {co}：本次仅 {n_new} 条，上次 {n_old} 条（骤降）→ 保留上次的岗位")
        elif n_new > 0 and n_old > 0 and n_new < n_old:
            notes.append(f"[更新] {co}：{n_old} → {n_new} 条")
        elif n_new > 0 and n_old > 0 and n_new > n_old:
            notes.append(f"[更新] {co}：{n_old} → {n_new} 条")

    for r in new_rows:
        if r.get("company", "") not in carry_companies:
            out.append(r)
    for r in old_rows:
        if r.get("company", "") in carry_companies:
            out.append(r)
    return out, notes


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--new", required=True, help="本次抓取导出的 CSV")
    ap.add_argument("--old", default="data/latest/jobs.csv", help="上一版快照")
    ap.add_argument("--out", default="data/latest/jobs.csv", help="合并后输出")
    args = ap.parse_args()

    new_path, old_path, out_path = Path(args.new), Path(args.old), Path(args.out)
    new_rows = read(new_path)
    old_rows = read(old_path) if old_path.exists() and old_path.resolve() != new_path.resolve() else []
    if not new_rows:
        print("本次结果为空，放弃合并（保留旧快照）")
        return 1
    merged, notes = merge(new_rows, old_rows)
    for n in notes:
        print("  ", n)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in merged:
            w.writerow({k: r.get(k, "") for k in FIELDS})
    print(f"合并完成：本次 {len(new_rows)} + 沿用 {len(merged) - len(new_rows)} = {len(merged)} 条 → {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
