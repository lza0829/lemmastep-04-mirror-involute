#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""镜像对合（E04「镜像对合未收口」）收口验收仪式。

把题面每一条落成可复跑的机器检查与留痕：

  capture  --label LABEL
      尺寸相关标题（树尺寸为正 / 镜像尺寸不变 / 镜像对合卡点）的一次对读截取，
      标题集合与状态向量写入导出备注行；导出正文与结构化 JSON 落 records/。
      收口前、收口后各跑一次，即「起栈先导出一版，收口后再导出对照，尺寸侧不得变差」。

  rounds [--rounds 5]
      五轮交替：主轴动作按 助手探测 → 扫描 → 禁偷渡页刷新 循环；
      每轮都跑 E04 演练，并按计划安排「先禁偷渡再演练」与「先演练再禁偷渡」两种顺序；
      同轮比对 接口扫描 / 页面对读栏数据源(/api/check/run 条目) / 卡点台(/api/gaps) /
      证册目录(/api/catalog) 与导出，要求通道同世代、门与导出同真假、指纹一致；
      偷渡种类行不得新增、班况进程异常五轮末仍为 0、探测耗时 ≤ 8000ms、
      摘要勾到「镜像对合卡点」且备注含标题集合与状态向量。

  negative
      负例演练：在 size_mirror（镜像尺寸不变）定理体内注入真实缺口标记，
      制造「对合绿、尺寸红」，必须被尺寸同轴门与导出判红，
      先留红态导出（时间戳可分）；随后字节级还原 TreeStep.lean，
      再留绿态导出并重跑 E04 单条。还原校验 sha256。

  all
      capture(after) + rounds + negative，修复后一键复跑。

退出码：0 全部符合；2 有断言失败；3 服务不可达或环境前置不满足。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RECORDS = Path(os.environ.get("验收记录目录") or str(ROOT / "records"))
BASE = os.environ.get("验收基址", "http://127.0.0.1:13010").rstrip("/")
LIMIT_MS = float(os.environ.get("收口耗时上限毫秒", "8000"))
E04 = "E04"

# 与 backend/app/modules/对读票.py 保持同一套标题轴
SIZE_TITLES = ["树尺寸为正", "镜像尺寸不变", "镜像对合卡点"]
PACK_TITLES = ["空表长度", "拼接长度可加", "反转长度不变"]
MS_STAMP_RE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}")

# 五轮排程：主轴动作三循环；顺序上第 2、4 轮先禁偷渡再演练（题面要求至少一轮），
# 其余轮顺序颠倒（先演练再禁偷渡），同样必须过。
PLAN: list[dict[str, str | int]] = [
    {"轮": 1, "主轴": "助手探测", "顺序": "drill-first"},
    {"轮": 2, "主轴": "扫描", "顺序": "smuggle-first"},
    {"轮": 3, "主轴": "禁偷渡页刷新", "顺序": "drill-first"},
    {"轮": 4, "主轴": "助手探测", "顺序": "smuggle-first"},
    {"轮": 5, "主轴": "扫描", "顺序": "drill-first"},
]


# ---------------------------------------------------------------- 基础工具

def log(msg: str) -> None:
    print(msg, flush=True)


def stamp_ms() -> str:
    now = datetime.now()
    return now.strftime("%Y%m%d-%H%M%S-") + f"{now.microsecond // 1000:03d}"


def iso_now() -> str:
    return datetime.now().isoformat(timespec="milliseconds")


def call(path: str, method: str = "GET", body: dict[str, Any] | None = None,
         timeout: int = 180) -> dict[str, Any]:
    data = None
    headers = {"Content-Type": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as ex:
        detail = ex.read().decode("utf-8", "replace")
        raise RuntimeError(f"HTTP {ex.code} {path}: {detail[:600]}") from ex


def wait_health(timeout: float = 90.0) -> None:
    t0 = time.time()
    last = "尚未连接"
    while time.time() - t0 < timeout:
        try:
            health = call("/api/health", timeout=5)
            if health.get("状态") == "正常":
                return
            last = str(health)
        except Exception as ex:  # noqa: BLE001
            last = str(ex)
        time.sleep(0.5)
    raise RuntimeError(f"服务不可达 {BASE}（{last}）；请先启动后端（scripts/run_backend.sh）")


def save_text(subdir: str, name: str, text: str) -> Path:
    d = RECORDS / subdir
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    p.write_text(text, encoding="utf-8")
    return p


def save_json(subdir: str, name: str, payload: dict[str, Any]) -> Path:
    return save_text(subdir, name, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def save_root_json(name: str, payload: dict[str, Any]) -> Path:
    RECORDS.mkdir(parents=True, exist_ok=True)
    p = RECORDS / name
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return p


def append_manifest(rec: dict[str, Any]) -> None:
    RECORDS.mkdir(parents=True, exist_ok=True)
    with (RECORDS / "manifest.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def vector_of(entries: list[dict[str, Any]], titles: list[str]) -> list[str]:
    by_title = {r.get("标题"): r for r in entries}
    out = []
    for title in titles:
        row = by_title.get(title)
        out.append(f"{title}={row.get('状态') if row else '缺失'}")
    return out


def all_sealed(vec: list[str]) -> bool:
    return bool(vec) and all(v.endswith("=已收口") for v in vec)


def rel(p: Path) -> str:
    try:
        return str(p.relative_to(ROOT))
    except ValueError:
        return str(p)


# ---------------------------------------------------------------- capture

def cmd_capture(args: argparse.Namespace) -> int:
    wait_health()
    label = args.label
    stamp = stamp_ms()
    check = call("/api/check/run", "POST", {})
    export = call("/api/export/summary")
    status = call("/api/status")
    entries = (check.get("扫描") or {}).get("条目") or []
    size_vec = vector_of(entries, SIZE_TITLES)
    pack_vec = vector_of(entries, PACK_TITLES)
    export_path = save_text("exports", f"size-{label}-{stamp}.txt", export.get("正文", ""))
    time_line = next((ln.get("内容", "") for ln in export.get("行") or []
                      if str(ln.get("内容", "")).startswith("时间：")), "")
    payload = {
        "类型": "尺寸相关标题对读截取",
        "标签": label,
        "时间戳": iso_now(),
        "文件名戳": stamp,
        "基址": BASE,
        "时间行": time_line,
        "尺寸相关标题集合": SIZE_TITLES,
        "尺寸轴状态向量": size_vec,
        "列表阶邻包状态向量": pack_vec,
        "尺寸轴全收口": all_sealed(size_vec),
        "邻包全收口": all_sealed(pack_vec),
        "导出整包通过": export.get("整包通过"),
        "门槛全绿": export.get("门槛全绿"),
        "导出探测耗时毫秒": export.get("探测耗时毫秒"),
        "耗时上限毫秒": export.get("耗时上限毫秒"),
        "快照指纹": export.get("快照指纹"),
        "班况": {k: status.get(k) for k in ("扫描次数", "演练次数", "进程异常", "已收口", "未收口", "偷渡句")},
        "导出正文文件": rel(export_path),
    }
    json_path = save_json("size-capture", f"{label}-{stamp}.json", payload)
    append_manifest({"kind": "capture", "label": label, "stamp": stamp,
                      "时间": iso_now(), "json": rel(json_path), "export": rel(export_path),
                      "尺寸向量": size_vec})
    log(json.dumps({"capture": label, "尺寸轴向量": size_vec, "邻包向量": pack_vec,
                    "导出通过": export.get("整包通过"), "记录": rel(json_path)},
                   ensure_ascii=False))
    return 0


# ---------------------------------------------------------------- rounds

def refresh_smuggle_page() -> dict[str, Any]:
    """复刻前端「禁偷渡」页载入/重新扫描：POST /api/check/run + GET /api/status。"""
    check = call("/api/check/run", "POST", {})
    status = call("/api/status")
    hits = (check.get("扫描") or {}).get("扫描命中") or []
    smuggle_rows = [h for h in hits if h.get("种类") == "偷渡"]
    return {
        "check": check,
        "status": status,
        "命中行": hits,
        "偷渡行": smuggle_rows,
        "命中种类集合": sorted({str(h.get("种类")) for h in hits}),
    }


def run_e04_drill() -> dict[str, Any]:
    return call("/api/drill/run", "POST", {"编号": E04})


def run_round(plan: dict[str, str | int], run_idx: int, start_faults: int,
              seen_smuggle_keys: set[str]) -> dict[str, Any]:
    n = int(plan["轮"])
    errors: list[str] = []
    checks: list[dict[str, Any]] = []

    def record(name: str, ok: bool, detail: Any = "") -> None:
        checks.append({"项": name, "过": bool(ok), "细节": detail})
        if not ok:
            errors.append(f"[轮{n}] {name} 失败：{detail}")

    t0 = time.perf_counter()
    status_before = call("/api/status")
    faults_before_round = int(status_before.get("进程异常") or 0)

    # 按排程顺序执行两类动作
    drill_resp: dict[str, Any] | None = None
    sm: dict[str, Any] | None = None
    if plan["顺序"] == "smuggle-first":
        sm = refresh_smuggle_page()
        drill_resp = run_e04_drill()
        order_steps = ["禁偷渡页刷新", "E04演练"]
    else:
        drill_resp = run_e04_drill()
        sm = refresh_smuggle_page()
        order_steps = ["E04演练", "禁偷渡页刷新"]

    # 同轮双通道对读截取：规范扫描（对读栏数据源）/ 导出 / 卡点台 / 证册目录
    check_resp = call("/api/check/run", "POST", {})
    export = call("/api/export/summary")
    gaps_resp = call("/api/gaps")
    catalog_resp = call("/api/catalog")
    status_after = call("/api/status")
    round_ms = (time.perf_counter() - t0) * 1000

    scan = check_resp.get("扫描") or {}
    entries = scan.get("条目") or []
    gates = check_resp.get("门槛") or {}
    channels = check_resp.get("对读通道") or {}
    drill_result = drill_resp.get("结果") or {}
    drill_gates = drill_resp.get("门槛") or {}
    sm_status = sm["status"] if sm else {}
    sm_rows = sm["偷渡行"] if sm else []
    sm_keys = {f"{h.get('包名')}:{h.get('行号')}" for h in sm_rows}
    new_smuggle = sorted(sm_keys - seen_smuggle_keys)
    seen_smuggle_keys.update(sm_keys)

    size_vec = vector_of(entries, SIZE_TITLES)
    pack_vec = vector_of(entries, PACK_TITLES)
    cat_entries = catalog_resp.get("条目") or []
    cat_size_vec = vector_of(cat_entries, SIZE_TITLES)
    cat_pack_vec = vector_of(cat_entries, PACK_TITLES)
    fp_client = "|".join(f"{r.get('标题')}={r.get('状态')}" for r in entries)
    gap_titles_scan = sorted(str(r.get("标题")) for r in entries if r.get("状态") == "未收口")
    gap_titles_console = sorted(str(g.get("标题")) for g in (gaps_resp.get("缺口") or []))
    time_line = next((ln.get("内容", "") for ln in export.get("行") or []
                      if str(ln.get("内容", "")).startswith("时间：")), "")
    probe_ms = float(scan.get("探测耗时毫秒") or scan.get("耗时毫秒") or 0.0)
    export_probe_ms = float(export.get("探测耗时毫秒") or 0.0)
    export_text = export.get("正文", "")

    gate_all_green = all(bool(g.get("通过")) for g in gates.values())
    drill_gate_all_green = all(bool(g.get("通过")) for g in drill_gates.values())
    drill_checks = drill_result.get("核对") or {}

    # ---- 断言 ----
    record("三通道同世代", len(set(channels.values())) == 1 and bool(channels), channels)
    record("门槛与导出同真假",
           gate_all_green == bool(export.get("整包通过")) == bool(export.get("门槛全绿")),
           {"门槛全绿": gate_all_green, "导出通过": export.get("整包通过"),
            "导出门槛全绿": export.get("门槛全绿")})
    record("E04按已收口通过",
           drill_result.get("核对通过") is True and drill_checks.get("已收口") is True,
           {"核对通过": drill_result.get("核对通过"), "核对": drill_checks,
            "说明": drill_result.get("说明")})
    record("E04随附门槛全绿(对合尺寸同成败)", drill_gate_all_green,
           {k: v.get("通过") for k, v in drill_gates.items()})
    record("偷渡种类行清零且不新增",
           len(sm_rows) == 0 and int(sm_status.get("偷渡句") or 0) == 0
           and int((scan.get("统计") or {}).get("偷渡句") or 0) == 0 and not new_smuggle,
           {"偷渡行": sm_rows, "status偷渡句": sm_status.get("偷渡句"),
            "新增偷渡行": new_smuggle, "命中种类": sm["命中种类集合"] if sm else None})
    record("班况进程异常为零",
           int(status_after.get("进程异常") or 0) == 0
           and int(faults_before_round or 0) == 0 and int(start_faults or 0) == 0,
           {"轮前": faults_before_round, "轮后": status_after.get("进程异常"),
            "开跑基线": start_faults})
    record("探测耗时≤8秒",
           probe_ms <= LIMIT_MS and export_probe_ms <= LIMIT_MS
           and bool((gates.get("收口耗时") or {}).get("通过")),
           {"扫描探测ms": probe_ms, "导出探测ms": export_probe_ms, "上限": LIMIT_MS})
    record("摘要勾到对合标题", "镜像对合卡点" in export_text and "✓" in export_text
           and export.get("尺寸同轴绿") is True,
           {"尺寸同轴绿": export.get("尺寸同轴绿"), "勾销行": next(
               (ln.get("内容") for ln in export.get("行") or [] if "对合标题勾销" in str(ln.get("内容"))), "")})
    record("备注含标题集合与状态向量",
           "备注·尺寸相关标题集合：" + "、".join(SIZE_TITLES) in export_text
           and "备注·尺寸轴状态向量：" + "；".join(size_vec) in export_text
           and "备注·列表阶邻包已收口向量：" + "；".join(pack_vec) in export_text,
           {"size_vec": size_vec, "pack_vec": pack_vec})
    record("尺寸轴三轴同收口", all_sealed(size_vec), size_vec)
    record("列表阶邻包标题未串伤", all_sealed(pack_vec), pack_vec)
    record("指纹跨通道一致", fp_client == export.get("快照指纹"),
           {"client": fp_client[:120], "export": str(export.get("快照指纹"))[:120]})
    record("卡点台与扫描缺口集合一致", gap_titles_console == gap_titles_scan,
           {"卡点台": gap_titles_console, "扫描未收口": gap_titles_scan})
    record("证册目录与对读栏状态一致",
           size_vec == cat_size_vec and pack_vec == cat_pack_vec,
           {"check_size": size_vec, "catalog_size": cat_size_vec,
            "check_pack": pack_vec, "catalog_pack": cat_pack_vec})
    record("导出时间戳带毫秒可分", bool(MS_STAMP_RE.search(time_line)), time_line)
    record("本轮耗时留痕", round_ms < 60000, round_ms)

    stamp = stamp_ms()
    export_path = save_text("exports", f"round-{n}-{stamp}.txt", export_text)
    round_payload = {
        "轮": n,
        "时间戳": iso_now(),
        "文件名戳": stamp,
        "主轴动作": plan["主轴"],
        "演练顺序": plan["顺序"],
        "步骤顺序": order_steps,
        "本轮仪式耗时毫秒": round(round_ms, 2),
        "检查": checks,
        "错误": errors,
        "通过": not errors,
        "通道世代": channels,
        "门槛通过": {k: bool(v.get("通过")) for k, v in gates.items()},
        "门槛全绿": gate_all_green,
        "导出整包通过": export.get("整包通过"),
        "导出时间行": time_line,
        "导出文件": rel(export_path),
        "E04": {"编号": E04, "核对通过": drill_result.get("核对通过"), "核对": drill_checks,
                "说明": drill_result.get("说明"), "耗时毫秒": drill_result.get("耗时毫秒")},
        "助手探测": {"说明": (scan.get("助手") or {}).get("说明"),
                  "整包绿": (scan.get("助手") or {}).get("整包绿"),
                  "探测耗时毫秒": (scan.get("助手") or {}).get("探测耗时毫秒")},
        "偷渡": {"状态偷渡句": sm_status.get("偷渡句"), "偷渡行数": len(sm_rows),
                "命中种类集合": sm["命中种类集合"] if sm else []},
        "班况": {"轮前进程异常": faults_before_round, "轮后进程异常": status_after.get("进程异常"),
                "扫描次数": status_after.get("扫描次数"), "演练次数": status_after.get("演练次数")},
        "探测耗时毫秒": probe_ms,
        "尺寸轴向量": size_vec,
        "邻包向量": pack_vec,
        "卡点台缺口": gap_titles_console,
        "扫描未收口": gap_titles_scan,
        "快照指纹": export.get("快照指纹"),
    }
    json_path = save_json("five_rounds", f"round-{n}-{stamp}.json", round_payload)
    with (RECORDS / "five_rounds.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(round_payload, ensure_ascii=False) + "\n")
    append_manifest({"kind": "round", "轮": n, "stamp": stamp, "时间": iso_now(),
                     "json": rel(json_path), "export": rel(export_path), "通过": not errors,
                     "主轴": plan["主轴"], "顺序": plan["顺序"]})
    log(json.dumps({"轮": n, "主轴": plan["主轴"], "顺序": plan["顺序"],
                    "通过": not errors, "门槛全绿": gate_all_green,
                    "E04通过": drill_result.get("核对通过"),
                    "偷渡行": len(sm_rows), "进程异常": status_after.get("进程异常"),
                    "探测ms": probe_ms, "时间": time_line, "错误": errors},
                   ensure_ascii=False))
    return round_payload


def cmd_rounds(args: argparse.Namespace) -> int:
    wait_health()
    rounds_n = int(args.rounds)
    plan = PLAN[:rounds_n] if rounds_n <= len(PLAN) else (
        PLAN + [dict(PLAN[i % len(PLAN)], 轮=i + 1) for i in range(len(PLAN), rounds_n)]
    )
    RECORDS.mkdir(parents=True, exist_ok=True)
    run_id = stamp_ms()
    start_status = call("/api/status")
    start_faults = int(start_status.get("进程异常") or 0)
    seen_smuggle: set[str] = set()
    round_payloads = []
    for plan_row in plan:
        round_payloads.append(run_round(plan_row, len(round_payloads), start_faults, seen_smuggle))
        time.sleep(0.25)
    end_status = call("/api/status")
    smuggle_first = [r for r in round_payloads if r["演练顺序"] == "smuggle-first"]
    drill_first = [r for r in round_payloads if r["演练顺序"] == "drill-first"]
    all_pass = all(r["通过"] for r in round_payloads)
    summary = {
        "类型": "五轮验收汇总",
        "运行戳": run_id,
        "时间": iso_now(),
        "基址": BASE,
        "轮数": rounds_n,
        "全过": all_pass,
        "开跑班况": {k: start_status.get(k) for k in ("扫描次数", "演练次数", "进程异常", "偷渡句")},
        "末轮班况": {k: end_status.get(k) for k in ("扫描次数", "演练次数", "进程异常", "偷渡句")},
        "顺序覆盖": {"先禁偷渡再演练轮次": [r["轮"] for r in smuggle_first],
                  "先演练再禁偷渡轮次": [r["轮"] for r in drill_first]},
        "至少一轮先禁偷渡再演练": len(smuggle_first) >= 1,
        "五轮末进程异常为零": int(end_status.get("进程异常") or 0) == 0,
        "偷渡种类行全程未新增": all(
            int(r["偷渡"]["偷渡行数"]) == 0 for r in round_payloads
        ),
        "探测耗时上限毫秒": LIMIT_MS,
        "各轮": [{k: r[k] for k in ("轮", "主轴动作", "演练顺序", "通过", "错误",
                                  "门槛全绿", "导出整包通过", "探测耗时毫秒", "尺寸轴向量")}
                 for r in round_payloads],
    }
    summary_path = save_json("five_rounds", f"summary-{run_id}.json", summary)
    # 同时维护一个固定名汇总，方便评测/人直接读
    (RECORDS / "five_rounds_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    append_manifest({"kind": "rounds-summary", "run_id": run_id, "时间": iso_now(),
                     "json": rel(summary_path), "全过": all_pass})
    log(f"SUMMARY rounds={sum(1 for r in round_payloads if r['通过'])}/{rounds_n} "
        f"all_pass={all_pass} 末轮进程异常={end_status.get('进程异常')} "
        f"先禁偷渡轮={[r['轮'] for r in smuggle_first]} 记录={rel(summary_path)}", )
    if not all_pass:
        return 2
    if not summary["至少一轮先禁偷渡再演练"] or not summary["五轮末进程异常为零"]:
        return 2
    return 0


# ---------------------------------------------------------------- negative

def _proofs_dir() -> Path:
    env = os.environ.get("证明目录") or os.environ.get("LEMMASSTEP_PROOFS")
    return Path(env) if env else ROOT / "proofs"


def cmd_negative(args: argparse.Namespace) -> int:
    wait_health()
    target = _proofs_dir() / "Lemmastep" / "TreeStep.lean"
    if not target.exists():
        log(f"负例失败：找不到 {target}")
        return 3
    original = target.read_bytes()
    sha_before = hashlib.sha256(original).hexdigest()
    text = original.decode("utf-8")
    anchor = "theorem size_mirror {α : Type} (t : Bin α) : size (mirror t) = size t := by\n"
    if anchor not in text:
        # 兼容 CRLF 或空白差异
        m = re.search(r"theorem size_mirror[^\n]*:= by\r?\n", text)
        if not m:
            log("负例失败：未定位 size_mirror 定理锚点")
            return 3
        anchor = m.group(0)
    mutated_text = text.replace(
        anchor,
        anchor + "  sorry\n",  # 真实缺口标记：尺寸条目被打成未收口
        1,
    )
    mutated = mutated_text.encode("utf-8")
    if mutated == original:
        log("负例失败：注入未生效")
        return 3

    red_stamp = stamp_ms()
    result: dict[str, Any] = {
        "类型": "负例：对合绿尺寸红 → 还原 → 绿态",
        "时间": iso_now(),
        "基址": BASE,
        "目标文件": str(target),
        "sha256_注入前": sha_before,
        "红态戳": red_stamp,
    }
    red_ok = False
    restore_ok = False
    try:
        target.write_bytes(mutated)
        time.sleep(0.2)
        red_check = call("/api/check/run", "POST", {})
        red_export = call("/api/export/summary")
        # 红态下也跑 E04：对合条目自身仍绿（核对通过），但演练回执随附的整笔门槛
        # 必须因尺寸同轴红而不全绿——证明不会「只收对合、不顾尺寸侧」就算过。
        red_e04 = run_e04_drill()
        red_e04_result = red_e04.get("结果") or {}
        red_e04_gates = red_e04.get("门槛") or {}
        red_entries = (red_check.get("扫描") or {}).get("条目") or []
        red_vec = vector_of(red_entries, SIZE_TITLES)
        mirror_row = next((r for r in red_entries if r.get("标题") == "镜像对合卡点"), {})
        size_row = next((r for r in red_entries if r.get("标题") == "镜像尺寸不变"), {})
        red_path = save_text("exports", f"red-对合绿尺寸红-{red_stamp}.txt", red_export.get("正文", ""))
        red_checks = [
            ("对合保持已收口(对合绿)", mirror_row.get("状态") == "已收口", mirror_row.get("状态")),
            ("尺寸条目变未收口(尺寸红)", size_row.get("状态") == "未收口", size_row.get("状态")),
            ("尺寸同轴门判红", (red_check.get("门槛") or {}).get("尺寸同轴", {}).get("通过") is False,
             (red_check.get("门槛") or {}).get("尺寸同轴")),
            ("门槛非全绿", all(g.get("通过") for g in (red_check.get("门槛") or {}).values()) is False,
             {k: v.get("通过") for k, v in (red_check.get("门槛") or {}).items()}),
            ("导出整包判红(不谎绿)", red_export.get("整包通过") is False
             and red_export.get("门槛全绿") is False,
             {"整包通过": red_export.get("整包通过"), "门槛全绿": red_export.get("门槛全绿")}),
            ("红态摘要仍勾到对合标题", "镜像对合卡点" in red_export.get("正文", ""), None),
            ("红态备注写入状态向量", "备注·尺寸轴状态向量：" + "；".join(red_vec)
             in red_export.get("正文", ""), red_vec),
            ("异常条目含尺寸撕裂",
             any("尺寸轴不同成败" in str(x) for x in (red_check.get("扫描") or {}).get("异常条目") or [])
             or "尺寸同轴" in json.dumps(red_check.get("门槛"), ensure_ascii=False),
             (red_check.get("扫描") or {}).get("异常条目")),
            ("红态E04对合自身过但整笔门槛因尺寸红不全绿(禁止只收对合)",
             red_e04_result.get("核对通过") is True
             and (red_e04_gates.get("尺寸同轴") or {}).get("通过") is False
             and all(bool(g.get("通过")) for g in red_e04_gates.values()) is False,
             {"E04核对通过": red_e04_result.get("核对通过"),
              "E04说明": red_e04_result.get("说明"),
              "E04门槛": {k: v.get("通过") for k, v in red_e04_gates.items()}}),
        ]
        red_ok = all(ok for _, ok, _ in red_checks)
        result["红态"] = {
            "导出文件": rel(red_path),
            "时间行": next((ln.get("内容") for ln in red_export.get("行") or []
                          if str(ln.get("内容", "")).startswith("时间：")), ""),
            "尺寸向量": red_vec,
            "对合状态": mirror_row.get("状态"),
            "尺寸状态": size_row.get("状态"),
            "红态E04双判": {
                "演练核对通过": red_e04_result.get("核对通过"),
                "演练说明": red_e04_result.get("说明"),
                "随附门槛通过": {k: v.get("通过") for k, v in red_e04_gates.items()},
            },
            "检查": [{"项": n, "过": ok, "细节": d} for n, ok, d in red_checks],
        }
        append_manifest({"kind": "red-export", "stamp": red_stamp, "时间": iso_now(),
                          "file": rel(red_path), "红态成立": red_ok, "尺寸向量": red_vec})
        log(json.dumps({"红态导出": rel(red_path), "红态成立": red_ok, "向量": red_vec},
                       ensure_ascii=False))
        if not red_ok:
            raise AssertionError("负例红态未被系统正确识别：" + json.dumps(
                [c for c in result["红态"]["检查"] if not c["过"]], ensure_ascii=False))
    finally:
        target.write_bytes(original)
        sha_after = hashlib.sha256(target.read_bytes()).hexdigest()
        restore_ok = sha_after == sha_before
        result["sha256_还原后"] = sha_after
        result["字节级还原"] = restore_ok
        if not restore_ok:
            log(f"严重：{target} 还原校验失败 {sha_before} != {sha_after}")

    # 让绿态时间戳与红态在秒级也可分（文件名戳本身已带毫秒）
    time.sleep(1.1)
    green_stamp = stamp_ms()
    green_check = call("/api/check/run", "POST", {})
    green_export = call("/api/export/summary")
    green_e04 = run_e04_drill()
    green_entries = (green_check.get("扫描") or {}).get("条目") or []
    green_vec = vector_of(green_entries, SIZE_TITLES)
    green_path = save_text("exports", f"green-镜像对合已收口-{green_stamp}.txt",
                           green_export.get("正文", ""))
    green_checks = [
        ("还原后尺寸轴全收口", all_sealed(green_vec), green_vec),
        ("还原后门槛全绿", all(g.get("通过") for g in (green_check.get("门槛") or {}).values()),
         {k: v.get("通过") for k, v in (green_check.get("门槛") or {}).items()}),
        ("还原后导出判绿", green_export.get("整包通过") is True
         and green_export.get("门槛全绿") is True,
         {"整包通过": green_export.get("整包通过"), "门槛全绿": green_export.get("门槛全绿")}),
        ("E04单条重跑仍过", (green_e04.get("结果") or {}).get("核对通过") is True,
         green_e04.get("结果")),
        ("绿态探测耗时在限内", float(green_export.get("探测耗时毫秒") or 0) <= LIMIT_MS,
         green_export.get("探测耗时毫秒")),
        ("绿态导出时间戳晚于红态", green_stamp > red_stamp, {"red": red_stamp, "green": green_stamp}),
    ]
    green_ok = all(ok for _, ok, _ in green_checks)
    result["绿态"] = {
        "导出文件": rel(green_path),
        "戳": green_stamp,
        "时间行": next((ln.get("内容") for ln in green_export.get("行") or []
                       if str(ln.get("内容", "")).startswith("时间：")), ""),
        "尺寸向量": green_vec,
        "E04重跑": green_e04.get("结果"),
        "检查": [{"项": n, "过": ok, "细节": d} for n, ok, d in green_checks],
    }
    result["红先绿后时间戳可分"] = green_stamp > red_stamp
    summary_path = save_root_json("negative_result.json", result)
    append_manifest({"kind": "negative", "时间": iso_now(), "红": rel(red_path) if red_ok else None,
                     "绿": rel(green_path), "红态成立": red_ok, "绿态成立": green_ok,
                     "还原": restore_ok})
    log(json.dumps({"绿态导出": rel(green_path), "绿态成立": green_ok,
                    "字节还原": restore_ok, "红戳": red_stamp, "绿戳": green_stamp},
                   ensure_ascii=False))
    if not (red_ok and green_ok and restore_ok):
        return 2
    return 0


def cmd_all(args: argparse.Namespace) -> int:
    rc = cmd_capture(argparse.Namespace(label="after-一键复跑"))
    if rc:
        return rc
    rc = cmd_rounds(argparse.Namespace(rounds=args.rounds))
    if rc:
        return rc
    return cmd_negative(argparse.Namespace())


def main() -> int:
    ap = argparse.ArgumentParser(description="镜像对合五轮验收仪式与红/绿导出留痕")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_cap = sub.add_parser("capture", help="尺寸标题对读截取")
    p_cap.add_argument("--label", default="manual")
    p_cap.set_defaults(func=cmd_capture)

    p_rounds = sub.add_parser("rounds", help="五轮交替验收")
    p_rounds.add_argument("--rounds", type=int, default=5)
    p_rounds.set_defaults(func=cmd_rounds)

    p_neg = sub.add_parser("negative", help="负例红态与还原绿态留痕")
    p_neg.set_defaults(func=cmd_negative)

    p_all = sub.add_parser("all", help="capture + rounds + negative")
    p_all.add_argument("--rounds", type=int, default=5)
    p_all.set_defaults(func=cmd_all)

    args = ap.parse_args()
    try:
        return int(args.func(args))
    except RuntimeError as ex:
        log(f"ERROR: {ex}")
        return 3


if __name__ == "__main__":
    sys.exit(main())
