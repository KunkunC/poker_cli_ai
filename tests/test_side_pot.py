"""边池计算与分配测试：A100/B100/C300 场景、三方 all_in、全员 all_in、PBT 属性 P-4/P-7"""

from __future__ import annotations

import sys
sys.path.insert(0, "poker")

import pytest
from poker_cli_ai.engine.pot import SidePot, compute_side_pots, distribute_pots
from poker_cli_ai.engine.card import Card, Rank, Suit
from poker_cli_ai.engine.hand_evaluator import HandCategory, HandRank, evaluate_best_hand


def c(code: str) -> Card:
    return Card.from_code(code)


def make_hand_rank(category: HandCategory, tiebreakers: tuple[int, ...]) -> HandRank:
    """创建用于测试的 HandRank（best_five 用占位）"""
    dummy_cards = tuple(
        Card(Rank.TWO, Suit.SPADES) for _ in range(5)
    )
    return HandRank(category=category, tiebreakers=tiebreakers, best_five=dummy_cards)


# ──────────────────────────────────────────────
# compute_side_pots 测试
# ──────────────────────────────────────────────
class TestComputeSidePots:
    """边池计算测试"""

    def test_equal_contributions_single_pot(self):
        """所有人投入相同 -> 单个主池"""
        contributions = {"A": 100, "B": 100, "C": 100}
        pots = compute_side_pots(contributions, folded=set())
        assert len(pots) == 1
        assert pots[0].amount == 300
        assert set(pots[0].eligible_player_ids) == {"A", "B", "C"}

    def test_a100_b100_c300_scenario(self):
        """PRD 场景：A 投 100，B 投 100，C 全下 300
        -> 主池 300（A,B,C eligible），边池 200（仅 C eligible）
        """
        contributions = {"A": 100, "B": 100, "C": 300}
        pots = compute_side_pots(contributions, folded=set())
        assert len(pots) == 2
        # 主池：每人投 100，共 300
        assert pots[0].amount == 300
        assert set(pots[0].eligible_player_ids) == {"A", "B", "C"}
        # 边池：只有 C 投了额外 200
        assert pots[1].amount == 200
        assert set(pots[1].eligible_player_ids) == {"C"}

    def test_three_different_all_in(self):
        """三方不同金额 all_in：A=50, B=150, C=300
        -> 三个池
        """
        contributions = {"A": 50, "B": 150, "C": 300}
        pots = compute_side_pots(contributions, folded=set())
        assert len(pots) == 3
        # 第一层 0->50：每人 50，共 150
        assert pots[0].amount == 150
        assert set(pots[0].eligible_player_ids) == {"A", "B", "C"}
        # 第二层 50->150：B 和 C 各投 100，共 200
        assert pots[1].amount == 200
        assert set(pots[1].eligible_player_ids) == {"B", "C"}
        # 第三层 150->300：只有 C 投 150
        assert pots[2].amount == 150
        assert set(pots[2].eligible_player_ids) == {"C"}

    def test_folded_player_excluded(self):
        """弃牌玩家不在 eligible 中"""
        contributions = {"A": 100, "B": 100, "C": 100}
        pots = compute_side_pots(contributions, folded={"B"})
        assert len(pots) == 1
        assert pots[0].amount == 300
        assert "B" not in pots[0].eligible_player_ids
        assert set(pots[0].eligible_player_ids) == {"A", "C"}

    def test_all_fold_except_one(self):
        """所有人弃牌仅剩一人"""
        contributions = {"A": 50, "B": 50, "C": 50}
        pots = compute_side_pots(contributions, folded={"A", "B"})
        assert len(pots) == 1
        assert pots[0].eligible_player_ids == ["C"]

    def test_empty_contributions(self):
        """空投入返回空列表"""
        pots = compute_side_pots({}, folded=set())
        assert pots == []

    def test_total_pot_equals_total_contributions(self):
        """底池总额等于总投入（P-4 基础验证）"""
        contributions = {"A": 50, "B": 150, "C": 300, "D": 200}
        pots = compute_side_pots(contributions, folded=set())
        total_pot = sum(p.amount for p in pots)
        total_contrib = sum(contributions.values())
        assert total_pot == total_contrib


# ──────────────────────────────────────────────
# distribute_pots 测试
# ──────────────────────────────────────────────
class TestDistributePots:
    """底池分配测试"""

    def test_single_winner(self):
        """单个赢家拿走全部"""
        pots = [SidePot(amount=300, eligible_player_ids=["A", "B", "C"])]
        hand_ranks = {
            "A": make_hand_rank(HandCategory.ONE_PAIR, (14, 13, 12, 11)),
            "B": make_hand_rank(HandCategory.HIGH_CARD, (14, 13, 12, 11, 10)),
            "C": make_hand_rank(HandCategory.HIGH_CARD, (14, 13, 12, 11, 9)),
        }
        payout = distribute_pots(pots, hand_ranks)
        assert payout["A"] == 300
        assert payout.get("B", 0) == 0
        assert payout.get("C", 0) == 0

    def test_tie_split_evenly(self):
        """平局均分"""
        pots = [SidePot(amount=300, eligible_player_ids=["A", "B", "C"])]
        same_rank = make_hand_rank(HandCategory.ONE_PAIR, (10, 9, 8, 7))
        hand_ranks = {"A": same_rank, "B": same_rank, "C": same_rank}
        payout = distribute_pots(pots, hand_ranks, seat_order=["A", "B", "C"])
        # 300 / 3 = 100 each
        assert payout["A"] == 100
        assert payout["B"] == 100
        assert payout["C"] == 100

    def test_tie_remainder_by_seat_order(self):
        """平局余数按座位顺序分配"""
        pots = [SidePot(amount=100, eligible_player_ids=["A", "B", "C"])]
        same_rank = make_hand_rank(HandCategory.ONE_PAIR, (10, 9, 8, 7))
        hand_ranks = {"A": same_rank, "B": same_rank, "C": same_rank}
        payout = distribute_pots(pots, hand_ranks, seat_order=["A", "B", "C"])
        # 100 / 3 = 33 each, remainder 1 -> A gets +1
        assert payout["A"] == 34
        assert payout["B"] == 33
        assert payout["C"] == 33

    def test_side_pot_winner(self):
        """边池分配：A 赢主池，C 赢边池"""
        pots = [
            SidePot(amount=300, eligible_player_ids=["A", "B", "C"]),
            SidePot(amount=200, eligible_player_ids=["C"]),
        ]
        hand_ranks = {
            "A": make_hand_rank(HandCategory.FLUSH, (14, 13, 11, 8, 3)),
            "B": make_hand_rank(HandCategory.HIGH_CARD, (14, 13, 12, 11, 10)),
            "C": make_hand_rank(HandCategory.ONE_PAIR, (10, 9, 8, 7)),
        }
        payout = distribute_pots(pots, hand_ranks)
        assert payout["A"] == 300  # 赢主池
        assert payout["C"] == 200  # 赢边池（唯一 eligible）
        assert payout.get("B", 0) == 0

    def test_payout_conservation(self):
        """P-4: Σ(payout) == Σ(pot.amount)"""
        pots = [
            SidePot(amount=150, eligible_player_ids=["A", "B", "C"]),
            SidePot(amount=200, eligible_player_ids=["B", "C"]),
            SidePot(amount=150, eligible_player_ids=["C"]),
        ]
        hand_ranks = {
            "A": make_hand_rank(HandCategory.TWO_PAIR, (14, 13, 12)),
            "B": make_hand_rank(HandCategory.ONE_PAIR, (14, 13, 12, 11)),
            "C": make_hand_rank(HandCategory.HIGH_CARD, (14, 13, 12, 11, 10)),
        }
        payout = distribute_pots(pots, hand_ranks)
        total_payout = sum(payout.values())
        total_pot = sum(p.amount for p in pots)
        assert total_payout == total_pot


# ──────────────────────────────────────────────
# PBT 属性测试
# ──────────────────────────────────────────────
from hypothesis import given, settings, assume
from hypothesis import strategies as st


class TestSidePotPBT:
    """PBT 属性测试：P-4 底池守恒、P-7 弃牌不参与分池"""

    @given(
        contribs=st.dictionaries(
            keys=st.sampled_from(["p0", "p1", "p2", "p3", "p4"]),
            values=st.integers(min_value=0, max_value=10000),
            min_size=2,
            max_size=5,
        ),
    )
    @settings(max_examples=300, deadline=None)
    def test_p4_pot_total_equals_contributions(self, contribs):
        """P-4: 底池总额 == 总投入"""
        # 过滤掉全 0 的情况
        contribs = {k: v for k, v in contribs.items() if v > 0}
        assume(len(contribs) >= 2)

        pots = compute_side_pots(contribs, folded=set())
        total_pot = sum(p.amount for p in pots)
        total_contrib = sum(contribs.values())
        assert total_pot == total_contrib, (
            f"底池不守恒: pot={total_pot}, contrib={total_contrib}, "
            f"contribs={contribs}"
        )

    @given(
        contribs=st.dictionaries(
            keys=st.sampled_from(["p0", "p1", "p2", "p3"]),
            values=st.integers(min_value=1, max_value=5000),
            min_size=3,
            max_size=4,
        ),
        fold_count=st.integers(min_value=0, max_value=2),
    )
    @settings(max_examples=200, deadline=None)
    def test_p7_folded_not_in_eligible(self, contribs, fold_count):
        """P-7: 弃牌玩家不在任何 side_pot 的 eligible 中"""
        players = list(contribs.keys())
        assume(len(players) >= 3)
        # 随机选择弃牌玩家
        folded = set(players[:min(fold_count, len(players) - 1)])

        pots = compute_side_pots(contribs, folded=folded)
        for pot in pots:
            for pid in folded:
                assert pid not in pot.eligible_player_ids, (
                    f"弃牌玩家 {pid} 出现在 eligible 中: {pot}"
                )

    @given(
        n_players=st.integers(min_value=2, max_value=6),
        base_contrib=st.integers(min_value=10, max_value=1000),
    )
    @settings(max_examples=200, deadline=None)
    def test_p4_distribute_conservation(self, n_players, base_contrib):
        """P-4: distribute_pots 后 Σ(payout) == Σ(contributions)"""
        # 创建不同投入的玩家
        contribs = {}
        for i in range(n_players):
            contribs[f"p{i}"] = base_contrib * (i + 1)

        pots = compute_side_pots(contribs, folded=set())

        # 为每个玩家创建不同强度的 hand_rank
        hand_ranks = {}
        for i, pid in enumerate(contribs):
            hand_ranks[pid] = make_hand_rank(
                HandCategory.HIGH_CARD, (14 - i, 13, 12, 11, 10)
            )

        payout = distribute_pots(pots, hand_ranks, seat_order=list(contribs.keys()))
        total_payout = sum(payout.values())
        total_contrib = sum(contribs.values())
        assert total_payout == total_contrib, (
            f"分配不守恒: payout={total_payout}, contrib={total_contrib}"
        )
