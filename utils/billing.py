"""停车计费纯函数模块。

计费规则：
- 免费时长 15 分钟（可按规则配置）；
- 首小时 5 元，之后 2 元/小时；
- 不足一个计费单位（15 分钟）向上取整；
- 单日封顶 30 元；
- 跨天按自然日分别计算，免费时长从第一段中扣除。

本模块不依赖 Django，便于单元测试与复用。
"""
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import ceil
from typing import Any, Dict, List

CENT = Decimal("0.01")


def _money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class BillingRule:
    """计费规则（不可变数据结构）。"""

    free_minutes: int = 15
    billing_unit_minutes: int = 15
    first_hour_price: Decimal = Decimal("5.00")
    extra_hour_price: Decimal = Decimal("2.00")
    daily_cap: Decimal = Decimal("30.00")

    @classmethod
    def build(cls, data: Dict[str, Any] | None) -> "BillingRule":
        data = data or {}
        return cls(
            free_minutes=int(data.get("free_minutes", 15) or 0),
            billing_unit_minutes=max(int(data.get("billing_unit_minutes", 15) or 15), 1),
            first_hour_price=_money(Decimal(str(data.get("first_hour_price", "5.00")))),
            extra_hour_price=_money(Decimal(str(data.get("extra_hour_price", "2.00")))),
            daily_cap=_money(Decimal(str(data.get("daily_cap", "30.00")))),
        )


def format_minutes(minutes: int) -> str:
    """把分钟数格式化为“X 小时 Y 分钟”。"""
    hours, mins = divmod(int(minutes), 60)
    if hours and mins:
        return f"{hours} 小时 {mins} 分钟"
    if hours:
        return f"{hours} 小时"
    return f"{mins} 分钟"


def _day_segments(entry_time: datetime, exit_time: datetime) -> List[Dict[str, Any]]:
    """按自然日切分停车时段。"""
    segments: List[Dict[str, Any]] = []
    day = entry_time.date()
    end_date = exit_time.date()
    while day <= end_date:
        day_start = datetime.combine(day, time.min)
        day_end = day_start + timedelta(days=1)
        seg_start = max(entry_time, day_start)
        seg_end = min(exit_time, day_end)
        if seg_end > seg_start:
            seconds = (seg_end - seg_start).total_seconds()
            segments.append(
                {
                    "date": day,
                    "start": seg_start,
                    "end": seg_end,
                    "minutes": max(int(ceil(seconds / 60)), 1),
                }
            )
        day += timedelta(days=1)
    return segments


def calculate_fee(
    entry_time: datetime,
    exit_time: datetime,
    rule: BillingRule | Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """计算停车费用。

    返回：{minutes, amount, detail, days}
    """
    if not isinstance(rule, BillingRule):
        rule = BillingRule.build(rule)

    if exit_time <= entry_time:
        return {"minutes": 0, "amount": Decimal("0.00"), "detail": "出场时间早于入场时间，未产生费用。", "days": []}

    total_minutes = max(int(ceil((exit_time - entry_time).total_seconds() / 60)), 1)
    segments = _day_segments(entry_time, exit_time)

    if total_minutes <= rule.free_minutes:
        detail = (
            f"停车 {format_minutes(total_minutes)}，未超过免费时长 {rule.free_minutes} 分钟，免收停车费。"
        )
        return {"minutes": total_minutes, "amount": Decimal("0.00"), "detail": detail, "days": []}

    remaining_free = rule.free_minutes
    total = Decimal("0.00")
    days: List[Dict[str, Any]] = []
    lines: List[str] = []

    for index, seg in enumerate(segments, start=1):
        free_used = min(remaining_free, seg["minutes"])
        remaining_free -= free_used
        billable = seg["minutes"] - free_used
        if billable <= 0:
            days.append({**{k: seg[k] for k in ("date", "start", "end", "minutes")},
                         "billable_minutes": 0, "billed_minutes": 0, "amount": Decimal("0.00")})
            lines.append(f"第 {index} 段（{seg['start']:%m-%d %H:%M} ~ {seg['end']:%m-%d %H:%M}）"
                         f"免收（免费时长内）。")
            continue

        billed_minutes = int(ceil(billable / rule.billing_unit_minutes)) * rule.billing_unit_minutes
        if billed_minutes <= 60:
            fee = rule.first_hour_price
            formula = f"首小时 {rule.first_hour_price:.2f} 元"
        else:
            extra_minutes = billed_minutes - 60
            extra_fee = _money(Decimal(extra_minutes) / Decimal(60) * rule.extra_hour_price)
            fee = rule.first_hour_price + extra_fee
            formula = (
                f"首小时 {rule.first_hour_price:.2f} 元 + 续时 {extra_minutes} 分钟"
                f"（{Decimal(extra_minutes) / Decimal(60):.2f} 小时 × {rule.extra_hour_price:.2f} 元）"
                f" = {_money(fee):.2f} 元"
            )
        capped = fee > rule.daily_cap
        fee = _money(min(fee, rule.daily_cap))
        total += fee
        days.append({**{k: seg[k] for k in ("date", "start", "end", "minutes")},
                     "billable_minutes": billable, "billed_minutes": billed_minutes,
                     "amount": fee, "capped": capped})
        suffix = f"，已达单日封顶 {rule.daily_cap:.2f} 元" if capped else ""
        lines.append(
            f"第 {index} 段（{seg['start']:%m-%d %H:%M} ~ {seg['end']:%m-%d %H:%M}）"
            f"计费 {billable} 分钟，按 {rule.billing_unit_minutes} 分钟取整为 {billed_minutes} 分钟："
            f"{formula}{suffix}。"
        )

    total = _money(total)
    head = f"停车 {format_minutes(total_minutes)}，免费 {rule.free_minutes} 分钟"
    if len(segments) > 1:
        head += f"，跨 {len(segments)} 个自然日分别计费"
    detail = head + "。" + "".join(lines) + f"合计应收 {total:.2f} 元。"
    return {"minutes": total_minutes, "amount": total, "detail": detail, "days": days}
