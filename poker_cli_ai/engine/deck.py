"""Deck：洗牌、发牌

提供标准 52 张扑克牌组，支持可选随机种子以实现可重复测试。

不变式：
- 初始化后 len(cards) == 52
- 无重复牌：len(set(cards)) == len(cards)
- draw(n) 后 remaining() 减少 n
"""

import random

from poker_cli_ai.engine.card import Card, Suit, Rank


class Deck:
    """标准 52 张扑克牌组。

    Attributes:
        _cards: 当前剩余的牌列表
        _rng: 随机数生成器（可通过 seed 控制）
    """

    def __init__(self, seed: int | None = None) -> None:
        """初始化 52 张标准牌组并洗牌。

        Args:
            seed: 可选随机种子，传入后使用确定性 Random，
                  否则使用 SystemRandom（不可重复）。
        """
        self._cards: list[Card] = [
            Card(rank, suit) for suit in Suit for rank in Rank
        ]
        self._rng: random.Random = (
            random.Random(seed) if seed is not None else random.SystemRandom()
        )
        self.shuffle()

    def shuffle(self) -> None:
        """洗牌（原地打乱剩余牌的顺序）。"""
        self._rng.shuffle(self._cards)

    def draw(self, n: int = 1) -> list[Card]:
        """从牌组顶部抽取 n 张牌。

        从列表末尾取牌（视为牌组顶部），保持 O(1) 均摊复杂度。

        Args:
            n: 要抽取的牌数，默认 1。

        Returns:
            抽取到的牌列表。

        Raises:
            ValueError: 剩余牌不足时抛出。
        """
        if n > len(self._cards):
            raise ValueError(
                f"牌不足：需要 {n} 张，剩余 {len(self._cards)} 张"
            )
        drawn = self._cards[-n:]
        self._cards = self._cards[:-n]
        return drawn

    def remaining(self) -> int:
        """返回剩余牌数。"""
        return len(self._cards)
