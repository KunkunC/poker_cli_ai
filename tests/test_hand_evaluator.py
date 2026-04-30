"""牌型评估器测试：10 种牌型全覆盖、A-2-3-4-5 顺子、平局 tiebreaker、PBT 属性 P-8"""

from __future__ import annotations

import sys
sys.path.insert(0, "poker")

import pytest
from poker_cli_ai.engine.card import Card, Rank, Suit
from poker_cli_ai.engine.hand_evaluator import (
    HandCategory,
    HandRank,
    check_straight,
    compare_hands,
    evaluate_best_hand,
    rank_five,
)


# ──────────────────────────────────────────────
# 辅助函数
# ──────────────────────────────────────────────
def c(code: str) -> Card:
    """快捷创建 Card"""
    return Card.from_code(code)


def cards(*codes: str) -> list[Card]:
    """批量创建 Card 列表"""
    return [Card.from_code(code) for code in codes]


# ──────────────────────────────────────────────
# 10 种牌型全覆盖
# ──────────────────────────────────────────────
class TestAllHandCategories:
    """测试全部 10 种牌型的正确识别"""

    def test_royal_flush(self):
        """皇家同花顺：A-K-Q-J-10 同花"""
        hand = cards("AS", "KS", "QS", "JS", "10S")
        r = rank_five(hand)
        assert r.category == HandCategory.ROYAL_FLUSH

    def test_straight_flush(self):
        """同花顺：9-8-7-6-5 同花"""
        hand = cards("9H", "8H", "7H", "6H", "5H")
        r = rank_five(hand)
        assert r.category == HandCategory.STRAIGHT_FLUSH
        assert r.tiebreakers == (9,)

    def test_four_of_a_kind(self):
        """四条：四个 K + 一个 A"""
        hand = cards("KS", "KH", "KD", "KC", "AS")
        r = rank_five(hand)
        assert r.category == HandCategory.FOUR_OF_A_KIND
        assert r.tiebreakers == (13, 14)

    def test_full_house(self):
        """葫芦：三个 A + 两个 K"""
        hand = cards("AS", "AH", "AD", "KS", "KH")
        r = rank_five(hand)
        assert r.category == HandCategory.FULL_HOUSE
        assert r.tiebreakers == (14, 13)

    def test_flush(self):
        """同花：A-J-8-6-2 同花"""
        hand = cards("AS", "JS", "8S", "6S", "2S")
        r = rank_five(hand)
        assert r.category == HandCategory.FLUSH
        assert r.tiebreakers == (14, 11, 8, 6, 2)

    def test_straight(self):
        """顺子：10-9-8-7-6 不同花"""
        hand = cards("10S", "9H", "8D", "7C", "6S")
        r = rank_five(hand)
        assert r.category == HandCategory.STRAIGHT
        assert r.tiebreakers == (10,)

    def test_three_of_a_kind(self):
        """三条：三个 Q + K + J"""
        hand = cards("QS", "QH", "QD", "KS", "JS")
        r = rank_five(hand)
        assert r.category == HandCategory.THREE_OF_A_KIND
        assert r.tiebreakers == (12, 13, 11)

    def test_two_pair(self):
        """两对：AA + KK + Q"""
        hand = cards("AS", "AH", "KS", "KH", "QS")
        r = rank_five(hand)
        assert r.category == HandCategory.TWO_PAIR
        assert r.tiebreakers == (14, 13, 12)

    def test_one_pair(self):
        """一对：AA + K + Q + J"""
        hand = cards("AS", "AH", "KS", "QH", "JD")
        r = rank_five(hand)
        assert r.category == HandCategory.ONE_PAIR
        assert r.tiebreakers == (14, 13, 12, 11)

    def test_high_card(self):
        """高牌：A-K-J-8-3 不同花"""
        hand = cards("AS", "KH", "JD", "8C", "3S")
        r = rank_five(hand)
        assert r.category == HandCategory.HIGH_CARD
        assert r.tiebreakers == (14, 13, 11, 8, 3)


# ──────────────────────────────────────────────
# A-2-3-4-5 顺子（Wheel）边界
# ──────────────────────────────────────────────
class TestWheelStraight:
    """A-2-3-4-5 轮转顺子的特殊处理"""

    def test_wheel_straight(self):
        """A-2-3-4-5 是顺子，top_rank = 5"""
        hand = cards("AH", "2C", "3D", "4S", "5H")
        r = rank_five(hand)
        assert r.category == HandCategory.STRAIGHT
        assert r.tiebreakers == (5,)

    def test_wheel_straight_flush(self):
        """A-2-3-4-5 同花是同花顺，top_rank = 5"""
        hand = cards("AH", "2H", "3H", "4H", "5H")
        r = rank_five(hand)
        assert r.category == HandCategory.STRAIGHT_FLUSH
        assert r.tiebreakers == (5,)

    def test_wheel_loses_to_higher_straight(self):
        """A-2-3-4-5 顺子 < 2-3-4-5-6 顺子"""
        wheel = rank_five(cards("AH", "2C", "3D", "4S", "5H"))
        six_high = rank_five(cards("2H", "3C", "4D", "5S", "6H"))
        assert wheel < six_high

    def test_check_straight_wheel(self):
        """check_straight 正确处理 A-2-3-4-5"""
        is_str, top = check_straight([14, 5, 4, 3, 2])
        assert is_str is True
        assert top == 5

    def test_check_straight_normal(self):
        """check_straight 正确处理普通顺子"""
        is_str, top = check_straight([10, 9, 8, 7, 6])
        assert is_str is True
        assert top == 10

    def test_check_straight_not(self):
        """check_straight 正确拒绝非顺子"""
        is_str, top = check_straight([14, 10, 8, 6, 2])
        assert is_str is False


# ──────────────────────────────────────────────
# 平局与 tiebreaker 比较
# ──────────────────────────────────────────────
class TestTiebreakers:
    """同类牌型的 tiebreaker 比较"""

    def test_flush_tiebreaker(self):
        """同花比较：A-K-J-8-3 > A-K-J-8-2"""
        flush1 = rank_five(cards("AS", "KS", "JS", "8S", "3S"))
        flush2 = rank_five(cards("AH", "KH", "JH", "8H", "2H"))
        assert flush1 > flush2

    def test_pair_tiebreaker_kicker(self):
        """一对比较：AA+K > AA+Q（kicker 不同）"""
        pair1 = rank_five(cards("AS", "AH", "KS", "QH", "JD"))
        pair2 = rank_five(cards("AD", "AC", "QS", "JH", "10D"))
        assert pair1 > pair2

    def test_two_pair_tiebreaker(self):
        """两对比较：AA+KK > AA+QQ"""
        tp1 = rank_five(cards("AS", "AH", "KS", "KH", "2D"))
        tp2 = rank_five(cards("AD", "AC", "QS", "QH", "2S"))
        assert tp1 > tp2

    def test_full_house_tiebreaker(self):
        """葫芦比较：先比三条 AAA+KK > KKK+AA"""
        fh1 = rank_five(cards("AS", "AH", "AD", "KS", "KH"))
        fh2 = rank_five(cards("KD", "KC", "KS", "AS", "AH"))
        # fh1 三条=A(14), fh2 三条=K(13)
        assert fh1 > fh2

    def test_exact_tie(self):
        """完全平局：相同牌型和 tiebreakers"""
        hand1 = rank_five(cards("AS", "KH", "QD", "JC", "9S"))
        hand2 = rank_five(cards("AH", "KD", "QC", "JS", "9H"))
        assert hand1 == hand2
        assert compare_hands(hand1, hand2) == 0

    def test_category_beats_tiebreaker(self):
        """高类牌型总是赢低类牌型：最小一对 > 最大高牌"""
        pair = rank_five(cards("2S", "2H", "3D", "4C", "5S"))
        high = rank_five(cards("AS", "KH", "QD", "JC", "9S"))
        assert pair > high


# ──────────────────────────────────────────────
# evaluate_best_hand（7 选 5）
# ──────────────────────────────────────────────
class TestEvaluateBestHand:
    """7 选 5 最佳牌型测试"""

    def test_seven_cards_picks_best(self):
        """7 张牌中选出最佳 5 张"""
        hole = cards("AS", "KS")
        comm = cards("QS", "JS", "10S", "2H", "3D")
        r = evaluate_best_hand(hole, comm)
        assert r.category == HandCategory.ROYAL_FLUSH

    def test_full_house_from_seven(self):
        """7 张牌中选出葫芦"""
        hole = cards("AS", "AH")
        comm = cards("AD", "KS", "KH", "2C", "3D")
        r = evaluate_best_hand(hole, comm)
        assert r.category == HandCategory.FULL_HOUSE
        assert r.tiebreakers == (14, 13)

    def test_fewer_than_five_cards(self):
        """不足 5 张牌时返回高牌"""
        hole = cards("AS", "KH")
        comm: list[Card] = []
        r = evaluate_best_hand(hole, comm)
        assert r.category == HandCategory.HIGH_CARD

    def test_exactly_five_cards(self):
        """恰好 5 张牌"""
        hole = cards("AS", "KS")
        comm = cards("QS", "JS", "10S")
        r = evaluate_best_hand(hole, comm)
        assert r.category == HandCategory.ROYAL_FLUSH

    def test_compare_hands_function(self):
        """compare_hands 返回正确的比较结果"""
        r1 = evaluate_best_hand(cards("AS", "KS"), cards("QS", "JS", "10S"))
        r2 = evaluate_best_hand(cards("2H", "3D"), cards("5C", "7S", "9H"))
        assert compare_hands(r1, r2) == 1
        assert compare_hands(r2, r1) == -1
        assert compare_hands(r1, r1) == 0


# ──────────────────────────────────────────────
# HandRank 比较运算符
# ──────────────────────────────────────────────
class TestHandRankComparison:
    """HandRank 的所有比较运算符"""

    def test_lt(self):
        high = rank_five(cards("AS", "KH", "QD", "JC", "9S"))
        pair = rank_five(cards("AS", "AH", "KD", "QC", "JS"))
        assert high < pair

    def test_gt(self):
        pair = rank_five(cards("AS", "AH", "KD", "QC", "JS"))
        high = rank_five(cards("AS", "KH", "QD", "JC", "9S"))
        assert pair > high

    def test_le_equal(self):
        h1 = rank_five(cards("AS", "KH", "QD", "JC", "9S"))
        h2 = rank_five(cards("AH", "KD", "QC", "JS", "9H"))
        assert h1 <= h2

    def test_le_less(self):
        high = rank_five(cards("AS", "KH", "QD", "JC", "9S"))
        pair = rank_five(cards("AS", "AH", "KD", "QC", "JS"))
        assert high <= pair

    def test_ge_equal(self):
        h1 = rank_five(cards("AS", "KH", "QD", "JC", "9S"))
        h2 = rank_five(cards("AH", "KD", "QC", "JS", "9H"))
        assert h1 >= h2

    def test_ge_greater(self):
        pair = rank_five(cards("AS", "AH", "KD", "QC", "JS"))
        high = rank_five(cards("AS", "KH", "QD", "JC", "9S"))
        assert pair >= high

    def test_hash_equal(self):
        """相等的 HandRank 有相同的 hash"""
        h1 = rank_five(cards("AS", "KH", "QD", "JC", "9S"))
        h2 = rank_five(cards("AH", "KD", "QC", "JS", "9H"))
        assert hash(h1) == hash(h2)


# ──────────────────────────────────────────────
# PBT 属性测试 P-8：牌型判定一致性
# ──────────────────────────────────────────────
from hypothesis import given, settings
from hypothesis import strategies as st
from itertools import combinations as iter_combinations


# 生成随机 5 张牌的策略
def random_five_cards():
    """生成不重复的 5 张随机牌"""
    all_cards = [
        Card(Rank(r), Suit(s))
        for s in ["S", "H", "D", "C"]
        for r in range(2, 15)
    ]
    return st.lists(
        st.sampled_from(all_cards),
        min_size=5,
        max_size=5,
        unique=True,
    )


class TestPBTHandEvaluator:
    """PBT 属性测试：牌型判定一致性（P-8）"""

    @given(hand=random_five_cards())
    @settings(max_examples=500, deadline=None)
    def test_rank_five_always_returns_valid_category(self, hand):
        """rank_five 总是返回有效的 HandCategory"""
        r = rank_five(hand)
        assert isinstance(r.category, HandCategory)
        assert 1 <= r.category <= 10

    @given(hand=random_five_cards())
    @settings(max_examples=500, deadline=None)
    def test_rank_five_tiebreakers_are_ints(self, hand):
        """tiebreakers 总是整数元组"""
        r = rank_five(hand)
        assert isinstance(r.tiebreakers, tuple)
        assert all(isinstance(t, int) for t in r.tiebreakers)

    @given(hand=random_five_cards())
    @settings(max_examples=200, deadline=None)
    def test_rank_five_reflexive_equality(self, hand):
        """同一手牌评估两次结果相等"""
        r1 = rank_five(hand)
        r2 = rank_five(hand)
        assert r1 == r2
        assert compare_hands(r1, r2) == 0

    @given(
        hand1=random_five_cards(),
        hand2=random_five_cards(),
    )
    @settings(max_examples=300, deadline=None)
    def test_comparison_antisymmetric(self, hand1, hand2):
        """比较的反对称性：如果 a > b 则 b < a"""
        r1 = rank_five(hand1)
        r2 = rank_five(hand2)
        cmp = compare_hands(r1, r2)
        assert cmp in (-1, 0, 1)
        assert compare_hands(r2, r1) == -cmp
