"""Card / Suit / Rank 数据定义

提供扑克牌的基础数据类型：花色枚举、点数枚举、Card 不可变数据类。
支持编码字符串（如 "AS"、"10H"）与人类可读格式（如 "A♠"、"10♥"）之间的互转。
"""

from dataclasses import dataclass
from enum import Enum


# ──────────────────────────────────────────────
# 花色枚举
# ──────────────────────────────────────────────
class Suit(str, Enum):
    """扑克牌花色"""

    SPADES = "S"      # ♠
    HEARTS = "H"      # ♥
    DIAMONDS = "D"    # ♦
    CLUBS = "C"       # ♣


# ──────────────────────────────────────────────
# 点数枚举
# ──────────────────────────────────────────────
class Rank(int, Enum):
    """扑克牌点数（2-14，其中 11=J, 12=Q, 13=K, 14=A）"""

    TWO = 2
    THREE = 3
    FOUR = 4
    FIVE = 5
    SIX = 6
    SEVEN = 7
    EIGHT = 8
    NINE = 9
    TEN = 10
    JACK = 11
    QUEEN = 12
    KING = 13
    ACE = 14


# ──────────────────────────────────────────────
# 辅助常量
# ──────────────────────────────────────────────

# 点数 -> 显示名称
RANK_NAMES: dict[Rank, str] = {
    Rank.ACE: "A",
    Rank.KING: "K",
    Rank.QUEEN: "Q",
    Rank.JACK: "J",
    Rank.TEN: "10",
    Rank.NINE: "9",
    Rank.EIGHT: "8",
    Rank.SEVEN: "7",
    Rank.SIX: "6",
    Rank.FIVE: "5",
    Rank.FOUR: "4",
    Rank.THREE: "3",
    Rank.TWO: "2",
}

# 花色 -> Unicode 符号
SUIT_SYMBOLS: dict[Suit, str] = {
    Suit.SPADES: "♠",
    Suit.HEARTS: "♥",
    Suit.DIAMONDS: "♦",
    Suit.CLUBS: "♣",
}

# 显示名称 -> 点数（反向映射，用于 from_code 解析）
NAME_TO_RANK: dict[str, Rank] = {name: rank for rank, name in RANK_NAMES.items()}


# ──────────────────────────────────────────────
# Card 数据类
# ──────────────────────────────────────────────
@dataclass(frozen=True, slots=True)
class Card:
    """一张扑克牌，不可变且可哈希（可放入 set / 用作 dict 键）。

    Attributes:
        rank: 点数（2-14）
        suit: 花色（S/H/D/C）
    """

    rank: Rank
    suit: Suit

    def to_code(self) -> str:
        """转为编码字符串，如 "AS"、"10H"、"2C"。

        Rank 映射：14->A, 13->K, 12->Q, 11->J, 其余用数字。
        """
        return f"{RANK_NAMES[self.rank]}{self.suit.value}"

    @classmethod
    def from_code(cls, code: str) -> "Card":
        """从编码字符串解析，如 "AS" -> Card(ACE, SPADES)。

        支持 "10H" 这种两位数字的点数。

        Raises:
            ValueError: 编码字符串格式不合法时抛出。
        """
        if len(code) < 2:
            raise ValueError(f"无效的牌编码：'{code}'")

        # 花色始终是最后一个字符
        suit_char = code[-1].upper()
        rank_str = code[:-1].upper()

        # 解析花色
        try:
            suit = Suit(suit_char)
        except ValueError:
            raise ValueError(f"无效的花色：'{suit_char}'（来自编码 '{code}'）")

        # 解析点数
        if rank_str not in NAME_TO_RANK:
            raise ValueError(f"无效的点数：'{rank_str}'（来自编码 '{code}'）")
        rank = NAME_TO_RANK[rank_str]

        return cls(rank=rank, suit=suit)

    def __str__(self) -> str:
        """人类可读格式，如 "A♠"、"10♥"、"K♦"。

        花色映射：S->♠, H->♥, D->♦, C->♣
        """
        return f"{RANK_NAMES[self.rank]}{SUIT_SYMBOLS[self.suit]}"

    def __repr__(self) -> str:
        """调试格式，如 Card(A♠)"""
        return f"Card({self})"
