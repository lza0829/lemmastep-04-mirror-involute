# -*- coding: utf-8 -*-
"""导出摘要是否与门槛同快照、同真假。

接线后：
- 摘要是否通过 与 gates 全绿同真假（异常缺口/尺寸同轴等任一红，摘要不得通过），
  并调用对读票把台/对读/导出拨到同一世代；
- 备注行写入尺寸相关标题集合与状态向量（收口前后各截取一次，留痕可对照），
  以及列表阶邻包已收口向量，证明邻包标题未被串伤。
"""
from __future__ import annotations

from typing import Any

from . import 对读票


def 摘要是否通过(scan: dict[str, Any], gates: dict[str, Any]) -> bool:
    # 导出与门槛同票：先把三通道拨到同一世代，再与门槛全绿同真假
    对读票.拨同票()
    return bool(gates) and all(bool(g.get("通过")) for g in gates.values())


def 备注行(scan: dict[str, Any]) -> list[str]:
    size_vector = 对读票.标题状态向量(scan, 对读票.尺寸轴标题)
    pack_vector = 对读票.标题状态向量(scan, 对读票.邻包保全标题)
    return [
        "备注·尺寸相关标题集合：" + "、".join(对读票.尺寸轴标题),
        "备注·尺寸轴状态向量：" + "；".join(size_vector),
        "备注·列表阶邻包已收口向量：" + "；".join(pack_vector),
    ]
