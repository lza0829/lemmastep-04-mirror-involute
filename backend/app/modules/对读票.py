# -*- coding: utf-8 -*-
"""对读栏与卡点台/导出同票。

接线后：
- 三通道（卡点台 / 对读栏 / 导出）默认同一世代，每轮扫描由主链路钉到同一票根；
- 「双枝树尺寸同轴」对读：镜像对合与两条尺寸性质同成败，
  对合绿而尺寸红、或收口过程把尺寸条目打成缺口，对读两边打架，整笔判错；
- 另固定守卫列表阶（P02）邻包已收口标题，收口 P03 时禁止被串伤。
"""
from __future__ import annotations

from typing import Any

# 尺寸相关标题轴：对合 + 两条尺寸性质，收口后必须同色（全部已收口）
尺寸轴标题: tuple[str, ...] = ("树尺寸为正", "镜像尺寸不变", "镜像对合卡点")

# 列表阶（P02）中已收口、与 P03 阶邻接的标题
邻包保全标题: tuple[str, ...] = ("空表长度", "拼接长度可加", "反转长度不变")

# 接线状态：三通道同世代（不再是 1/2/3 故意撕裂）
_通道世代: dict[str, int] = {"卡点台": 1, "对读栏": 1, "导出": 1}
_票根指纹: str = ""


def 通道世代() -> dict[str, int]:
    return dict(_通道世代)


def 拨同票(世代: int = 1) -> None:
    """实现侧调用：把三通道拨到同一世代。"""
    for k in list(_通道世代):
        _通道世代[k] = 世代


def 钉票根(scan: dict[str, Any], 世代: int | None = None) -> int:
    """以一次扫描快照为票根：三通道同世代，并记下快照指纹。"""
    global _票根指纹
    if 世代 is None:
        世代 = max(_通道世代.values(), default=0) + 1
    拨同票(世代)
    _票根指纹 = 快照指纹(scan)
    return 世代


def 同票校验(scan: dict[str, Any]) -> list[str]:
    gens = set(_通道世代.values())
    if len(gens) > 1:
        return [f"台对读导出世代撕裂:{_通道世代}"]
    # 已同世代时，再核对快照非空
    if not (scan.get("条目") or []):
        return ["同票快照空"]
    return []


def 标题状态向量(scan: dict[str, Any], 标题集合: tuple[str, ...] | list[str]) -> list[str]:
    """按给定标题集合顺序输出 `标题=状态` 向量；缺行记「缺失」。"""
    rows = scan.get("条目") or []
    vector: list[str] = []
    for title in 标题集合:
        row = next((r for r in rows if r.get("标题") == title), None)
        vector.append(f"{title}={row.get('状态') if row else '缺失'}")
    return vector


def 尺寸同成败校验(scan: dict[str, Any]) -> list[str]:
    """对合与尺寸同成败：尺寸轴三标题必须全部「已收口」。

    任一条目为未收口/未找到/缺失（包括「对合绿、尺寸红」）即返回撕裂说明。
    """
    vector = 标题状态向量(scan, 尺寸轴标题)
    bad = [v for v in vector if not v.endswith("=已收口")]
    if not bad:
        return []
    return ["尺寸轴不同成败:" + "；".join(vector)]


def 邻包串伤校验(scan: dict[str, Any]) -> list[str]:
    """列表阶邻包已收口标题必须保持已收口，不得被 P03 收口过程串伤。"""
    vector = 标题状态向量(scan, 邻包保全标题)
    bad = [v for v in vector if not v.endswith("=已收口")]
    if not bad:
        return []
    return ["列表阶邻包已收口被串伤:" + "；".join(vector)]


def 快照指纹(scan: dict[str, Any]) -> str:
    rows = scan.get("条目") or []
    parts = [f"{r.get('标题')}={r.get('状态')}" for r in rows]
    return "|".join(parts)
