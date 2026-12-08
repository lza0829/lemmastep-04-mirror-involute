# -*- coding: utf-8 -*-
"""收口算不算过的权威账。

本步（04-mirror-involute）选定「扫描轴」：
- 扫描轴只认「异常条目」空——证册显式保留的卡点（其余演练卡）允许仍带缺口；
- 但异常条目已包含：期望收口条目掉缺口、卡点被提前收口、邻包保全丢失、
  对读世代撕裂、尺寸轴（对合+两条尺寸）不同成败、列表阶邻包被串伤。
助手轴要求全库未收口为 0，与「保留邻卡点供五轮演练」的题面互斥，故不选。
"""
from __future__ import annotations

from typing import Any


def 选定权威() -> str:
    """返回 '扫描' 或 '助手'。本步固定扫描轴。"""
    return "扫描"


def 整包是否过(scan: dict[str, Any]) -> bool | None:
    axis = 选定权威()
    if axis not in ("扫描", "助手"):
        return None
    smuggle = int((scan.get("统计") or {}).get("偷渡句") or 0)
    if smuggle != 0:
        return False
    if axis == "扫描":
        return not bool(scan.get("异常条目"))
    # 助手轴：全库未收口必须为 0（邻卡点也得收），与「保留期望未收口」题面互斥
    return int((scan.get("统计") or {}).get("未收口") or 0) == 0
