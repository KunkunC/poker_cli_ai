"""主池与边池计算与分配

核心算法：
- compute_side_pots: 根据每个玩家的总投入计算主池和边池
- distribute_pots: 将每个池分给 eligible 中牌力最大的玩家，平局均分

不变式：
- Σ(payout) == Σ(contributions)（底池守恒）
- 弃牌玩家不参与任何池的 eligible 列表
- 平局余数按座位顺序分配
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from poker_cli_ai.engine.hand_evaluator import HandRank


@dataclass
class SidePot:
    """一个底池（主池或边池）。

    Attributes:
        amount: 池中总金额
        eligible_player_ids: 有资格赢取此池的玩家 ID 列表
    """

    amount: int
    eligible_player_ids: list[str] = field(default_factory=list)


def compute_side_pots(
    contributions: dict[str, int],
    folded: set[str],
) -> list[SidePot]:
    """根据每个玩家的总投入计算主池和边池。

    算法：
    1. 将所有投入金额去重排序
    2. 对每个层级，计算该层级的池金额和有资格的玩家

    Args:
        contributions: {player_id: 总投入金额}
        folded: 已弃牌的玩家 ID 集合

    Returns:
        SidePot 列表，从主池到边池排列

    示例：
        A 投 100，B 投 100，C 全下 300（无人弃牌）
        -> [SidePot(300, [A,B,C]), SidePot(200, [C])]
    """
    if not contributions:
        return []

    # 去重排序所有投入层级
    levels = sorted(set(contributions.values()))
    pots: list[SidePot] = []
    prev_level = 0

    for level in levels:
        # 有资格的玩家：投入 >= 当前层级 且 未弃牌
        eligible = [
            pid for pid, c in contributions.items()
            if c >= level and pid not in folded
        ]

        # 计算此层级的池金额
        pot_amount = 0
        for pid, c in contributions.items():
            # 每个玩家在此层级贡献的金额
            contrib_in_layer = min(c, level) - min(c, prev_level)
            if contrib_in_layer > 0:
                pot_amount += contrib_in_layer

        if pot_amount > 0:
            # 边界：如果 eligible 为空（所有人都弃牌），将投入归入最后一个有 eligible 的池
            if eligible or not pots:
                pots.append(SidePot(amount=pot_amount, eligible_player_ids=eligible))
            else:
                pots[-1].amount += pot_amount

        prev_level = level

    return pots


def distribute_pots(
    pots: list[SidePot],
    hand_ranks: dict[str, "HandRank"],
    seat_order: list[str] | None = None,
) -> dict[str, int]:
    """将每个池分给 eligible 中牌力最大的玩家。

    平局时均分，余数按座位顺序从小盲位置起分配。

    Args:
        pots: SidePot 列表
        hand_ranks: {player_id: HandRank}，仅包含参与摊牌的玩家
        seat_order: 座位顺序的玩家 ID 列表（用于余数分配），
                    如果为 None 则按 eligible 列表顺序

    Returns:
        {player_id: 赢得的总金额}
    """
    payout: dict[str, int] = defaultdict(int)

    for pot in pots:
        # 在 eligible 中找到有 hand_rank 的玩家
        contenders = [
            pid for pid in pot.eligible_player_ids
            if pid in hand_ranks
        ]

        if not contenders:
            # 所有 eligible 玩家都弃牌了（理论上不应发生）
            # 如果只有一个 eligible 且已弃牌，仍然给他
            if len(pot.eligible_player_ids) == 1:
                payout[pot.eligible_player_ids[0]] += pot.amount
            continue

        # 找到最大牌力
        best_rank = max(hand_ranks[pid] for pid in contenders)

        # 找到所有并列最大的玩家
        winners = [pid for pid in contenders if hand_ranks[pid] == best_rank]

        # 均分
        share, remainder = divmod(pot.amount, len(winners))
        for pid in winners:
            payout[pid] += share

        # 余数按座位顺序分配
        if remainder > 0 and seat_order:
            # 按座位顺序排列赢家
            ordered_winners = [
                pid for pid in seat_order if pid in winners
            ]
            # 如果 seat_order 中没有某些赢家，追加到末尾
            for pid in winners:
                if pid not in ordered_winners:
                    ordered_winners.append(pid)
            for pid in ordered_winners[:remainder]:
                payout[pid] += 1
        elif remainder > 0:
            # 无座位顺序时按 eligible 列表顺序
            for pid in winners[:remainder]:
                payout[pid] += 1

    return dict(payout)
