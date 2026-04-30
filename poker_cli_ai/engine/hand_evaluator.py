"""牌型评估器：7 选 5 最佳牌型判定

支持全部 10 种德州扑克牌型（高牌到皇家同花顺），
通过枚举 C(7,5)=21 种组合选出最佳 5 张。

关键边界：
- A-2-3-4-5 顺子 top_rank 按 5 处理
- 葫芦比较：先比三条，再比对子
- 平局：tiebreakers 完全相等视为真正平局
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from enum import IntEnum
from itertools import combinations
from typing import Sequence

from poker_cli_ai.engine.card import Card, Rank


# ──────────────────────────────────────────────
# 牌型分类枚举
# ──────────────────────────────────────────────
class HandCategory(IntEnum):
    """德州扑克牌型分类（值越大牌型越强）"""

    HIGH_CARD = 1           # 高牌
    ONE_PAIR = 2            # 一对
    TWO_PAIR = 3            # 两对
    THREE_OF_A_KIND = 4     # 三条
    STRAIGHT = 5            # 顺子
    FLUSH = 6               # 同花
    FULL_HOUSE = 7          # 葫芦
    FOUR_OF_A_KIND = 8      # 四条
    STRAIGHT_FLUSH = 9      # 同花顺
    ROYAL_FLUSH = 10        # 皇家同花顺


# ──────────────────────────────────────────────
# 牌型排名
# ──────────────────────────────────────────────
@dataclass(frozen=True, slots=True)
class HandRank:
    """牌型排名，用于比较两手牌的大小。

    Attributes:
        category: 牌型分类
        tiebreakers: 降序关键点数元组，用于同类牌型比大小
        best_five: 最佳 5 张牌
    """

    category: HandCategory
    tiebreakers: tuple[int, ...]
    best_five: tuple[Card, ...]

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, HandRank):
            return NotImplemented
        if self.category != other.category:
            return self.category < other.category
        return self.tiebreakers < other.tiebreakers

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, HandRank):
            return NotImplemented
        return (self.category == other.category
                and self.tiebreakers == other.tiebreakers)

    def __le__(self, other: object) -> bool:
        if not isinstance(other, HandRank):
            return NotImplemented
        return self == other or self < other

    def __gt__(self, other: object) -> bool:
        if not isinstance(other, HandRank):
            return NotImplemented
        return not self <= other

    def __ge__(self, other: object) -> bool:
        if not isinstance(other, HandRank):
            return NotImplemented
        return not self < other

    def __hash__(self) -> int:
        return hash((self.category, self.tiebreakers))


# ──────────────────────────────────────────────
# 辅助函数
# ──────────────────────────────────────────────

def check_straight(ranks_sorted: list[int]) -> tuple[bool, int]:
    """检查 5 张牌是否构成顺子。

    Args:
        ranks_sorted: 降序排列的点数列表（长度 5）

    Returns:
        (是否顺子, 顺子最高点数)

    关键边界：A-2-3-4-5 轮转顺子，top_rank 按 5 处理。
    即 [14, 5, 4, 3, 2] -> (True, 5)
    """
    # 普通顺子：相邻差值均为 1
    if all(ranks_sorted[i] - ranks_sorted[i + 1] == 1 for i in range(4)):
        return True, ranks_sorted[0]

    # A-2-3-4-5 轮转顺子（Wheel）
    if ranks_sorted == [Rank.ACE, Rank.FIVE, Rank.FOUR, Rank.THREE, Rank.TWO]:
        return True, 5  # top_rank 按 5 处理

    return False, 0


def rank_five(cards: Sequence[Card]) -> HandRank:
    """对恰好 5 张牌进行牌型分类和排名。

    Args:
        cards: 5 张牌的序列

    Returns:
        HandRank 对象，包含牌型分类、tiebreakers 和最佳 5 张牌
    """
    assert len(cards) == 5, f"rank_five 需要恰好 5 张牌，收到 {len(cards)} 张"

    five = tuple(cards)
    ranks_sorted = sorted([c.rank.value for c in cards], reverse=True)
    suits = [c.suit for c in cards]

    # 判断同花
    is_flush = len(set(suits)) == 1

    # 判断顺子
    is_straight, top_rank = check_straight(ranks_sorted)

    # 统计点数出现次数，按 (次数降序, 点数降序) 排列
    counts = Counter(c.rank.value for c in cards)
    groups = sorted(counts.items(), key=lambda kv: (-kv[1], -kv[0]))

    # 按优先级从高到低判定牌型
    # 1. 皇家同花顺
    if is_flush and is_straight and top_rank == Rank.ACE:
        return HandRank(HandCategory.ROYAL_FLUSH, (Rank.ACE,), five)

    # 2. 同花顺
    if is_flush and is_straight:
        return HandRank(HandCategory.STRAIGHT_FLUSH, (top_rank,), five)

    # 3. 四条
    if groups[0][1] == 4:
        four_rank = groups[0][0]
        kicker = groups[1][0]
        return HandRank(HandCategory.FOUR_OF_A_KIND, (four_rank, kicker), five)

    # 4. 葫芦
    if groups[0][1] == 3 and groups[1][1] >= 2:
        three_rank = groups[0][0]
        pair_rank = groups[1][0]
        return HandRank(HandCategory.FULL_HOUSE, (three_rank, pair_rank), five)

    # 5. 同花
    if is_flush:
        return HandRank(HandCategory.FLUSH, tuple(ranks_sorted), five)

    # 6. 顺子
    if is_straight:
        return HandRank(HandCategory.STRAIGHT, (top_rank,), five)

    # 7. 三条
    if groups[0][1] == 3:
        three_rank = groups[0][0]
        kickers = tuple(r for r, _ in groups[1:3])
        return HandRank(
            HandCategory.THREE_OF_A_KIND, (three_rank,) + kickers, five
        )

    # 8. 两对
    if groups[0][1] == 2 and groups[1][1] == 2:
        pair_hi = max(groups[0][0], groups[1][0])
        pair_lo = min(groups[0][0], groups[1][0])
        kicker = groups[2][0]
        return HandRank(HandCategory.TWO_PAIR, (pair_hi, pair_lo, kicker), five)

    # 9. 一对
    if groups[0][1] == 2:
        pair_rank = groups[0][0]
        kickers = tuple(r for r, _ in groups[1:4])
        return HandRank(HandCategory.ONE_PAIR, (pair_rank,) + kickers, five)

    # 10. 高牌
    return HandRank(HandCategory.HIGH_CARD, tuple(ranks_sorted), five)


# ──────────────────────────────────────────────
# 主要公开函数
# ──────────────────────────────────────────────

def evaluate_best_hand(
    hole_cards: list[Card], community: list[Card]
) -> HandRank:
    """从 2 张手牌 + 最多 5 张公共牌中选出最佳 5 张组合。

    枚举 C(n, 5) 个组合（n = len(hole + community)），取 HandRank 最大的。
    当总牌数 < 5 时，对所有牌直接评估（用于 pre-flop 等场景）。

    Args:
        hole_cards: 手牌列表（通常 2 张）
        community: 公共牌列表（0-5 张）

    Returns:
        最佳 HandRank
    """
    all_cards = hole_cards + community

    # 牌数不足 5 张时无法正常评估，返回高牌
    if len(all_cards) < 5:
        ranks_sorted = sorted([c.rank.value for c in all_cards], reverse=True)
        return HandRank(
            HandCategory.HIGH_CARD,
            tuple(ranks_sorted),
            tuple(all_cards),
        )

    # 枚举所有 C(n, 5) 组合，取最大
    best: HandRank | None = None
    for combo in combinations(all_cards, 5):
        rank = rank_five(combo)
        if best is None or rank > best:
            best = rank

    assert best is not None, "至少有一个 5 张组合"
    return best


def compare_hands(a: HandRank, b: HandRank) -> int:
    """比较两个 HandRank。

    Args:
        a: 第一个 HandRank
        b: 第二个 HandRank

    Returns:
        1 (a > b), 0 (a == b), -1 (a < b)
    """
    if a > b:
        return 1
    if a < b:
        return -1
    return 0
