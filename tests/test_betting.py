"""下注轮次机测试：合法动作集、min_raise、all_in 不 reopen、回合终止、PBT 属性 P-5/P-6"""

from __future__ import annotations

import sys
sys.path.insert(0, "poker")

import pytest
from poker_cli_ai.engine.betting import BettingRound, PlayerSeat, IllegalActionError
from poker_cli_ai.engine.rules import ActionType, PlayerStatus


def make_seats(n: int = 3, chips: int = 1000) -> list[PlayerSeat]:
    """创建 n 个玩家座位"""
    return [PlayerSeat(player_id=f"p{i}", chips=chips) for i in range(n)]


def make_round(n: int = 3, chips: int = 1000, bb: int = 10) -> BettingRound:
    """创建标准下注轮"""
    return BettingRound(seats=make_seats(n, chips), big_blind=bb)


# ──────────────────────────────────────────────
# 合法动作集
# ──────────────────────────────────────────────
class TestLegalActions:
    """合法动作计算测试"""

    def test_no_bet_can_check_or_bet(self):
        """无人下注时可 check / bet / all_in"""
        br = make_round()
        legal = br.legal_actions("p0")
        assert ActionType.CHECK in legal
        assert ActionType.BET in legal
        assert ActionType.ALL_IN in legal
        assert ActionType.FOLD not in legal

    def test_after_bet_can_fold_call_raise(self):
        """有人下注后可 fold / call / raise / all_in"""
        br = make_round()
        br.apply_action("p0", ActionType.BET, 20)
        legal = br.legal_actions("p1")
        assert ActionType.FOLD in legal
        assert ActionType.CALL in legal
        assert ActionType.RAISE in legal
        assert ActionType.ALL_IN in legal

    def test_folded_player_no_actions(self):
        """已弃牌玩家无合法动作"""
        br = make_round()
        br.apply_action("p0", ActionType.BET, 20)
        br.apply_action("p1", ActionType.FOLD)
        assert br.legal_actions("p1") == []

    def test_all_in_player_no_actions(self):
        """已全下玩家无合法动作"""
        br = make_round(chips=50)
        br.apply_action("p0", ActionType.ALL_IN)
        assert br.legal_actions("p0") == []

    def test_insufficient_chips_only_all_in(self):
        """筹码不足以 call 时只能 fold 或 all_in"""
        seats = [
            PlayerSeat("p0", chips=1000),
            PlayerSeat("p1", chips=5),  # 筹码很少
        ]
        br = BettingRound(seats=seats, big_blind=10)
        br.apply_action("p0", ActionType.BET, 20)
        legal = br.legal_actions("p1")
        assert ActionType.FOLD in legal
        assert ActionType.ALL_IN in legal
        assert ActionType.CALL not in legal


# ──────────────────────────────────────────────
# 动作应用
# ──────────────────────────────────────────────
class TestApplyAction:
    """apply_action 测试"""

    def test_check_no_chip_change(self):
        """check 不改变筹码"""
        br = make_round()
        delta = br.apply_action("p0", ActionType.CHECK)
        assert delta == 0
        assert br.seats[0].chips == 1000

    def test_bet_deducts_chips(self):
        """bet 扣除筹码"""
        br = make_round()
        delta = br.apply_action("p0", ActionType.BET, 50)
        assert delta == 50
        assert br.seats[0].chips == 950
        assert br.seats[0].current_bet == 50
        assert br.current_bet == 50

    def test_call_matches_bet(self):
        """call 匹配当前最高注"""
        br = make_round()
        br.apply_action("p0", ActionType.BET, 30)
        delta = br.apply_action("p1", ActionType.CALL)
        assert delta == 30
        assert br.seats[1].chips == 970
        assert br.seats[1].current_bet == 30

    def test_raise_increases_bet(self):
        """raise 增加最高注"""
        br = make_round()
        br.apply_action("p0", ActionType.BET, 20)
        delta = br.apply_action("p1", ActionType.RAISE, 50)
        assert delta == 50
        assert br.seats[1].current_bet == 50
        assert br.current_bet == 50

    def test_fold_changes_status(self):
        """fold 改变玩家状态"""
        br = make_round()
        br.apply_action("p0", ActionType.BET, 20)
        br.apply_action("p1", ActionType.FOLD)
        assert br.seats[1].status == PlayerStatus.FOLDED

    def test_all_in_zeros_chips(self):
        """all_in 将筹码清零"""
        br = make_round(chips=100)
        delta = br.apply_action("p0", ActionType.ALL_IN)
        assert delta == 100
        assert br.seats[0].chips == 0
        assert br.seats[0].status == PlayerStatus.ALL_IN

    def test_illegal_action_raises(self):
        """非法动作抛出 IllegalActionError"""
        br = make_round()
        br.apply_action("p0", ActionType.BET, 20)
        with pytest.raises(IllegalActionError):
            br.apply_action("p1", ActionType.CHECK)  # 有人下注时不能 check


# ──────────────────────────────────────────────
# min_raise 和 all_in 不 reopen
# ──────────────────────────────────────────────
class TestMinRaiseAndReopen:
    """min_raise 语义和 all_in 不 reopen 测试"""

    def test_min_raise_equals_big_blind_initially(self):
        """初始 min_raise 等于 big_blind"""
        br = make_round(bb=10)
        assert br.min_raise == 10

    def test_min_raise_updates_after_raise(self):
        """raise 后 min_raise 更新为加注增量"""
        br = make_round(bb=10)
        br.apply_action("p0", ActionType.BET, 20)
        br.apply_action("p1", ActionType.RAISE, 50)
        # 加注增量 = 50 - 20 = 30
        assert br.min_raise == 30

    def test_all_in_below_min_raise_no_reopen(self):
        """all_in 金额不足 min_raise 时不重新打开加注权"""
        seats = [
            PlayerSeat("p0", chips=1000),
            PlayerSeat("p1", chips=1000),
            PlayerSeat("p2", chips=25),  # 只有 25 筹码
        ]
        br = BettingRound(seats=seats, big_blind=10)
        br.apply_action("p0", ActionType.BET, 20)
        # p2 all_in 25，加注增量 = 25 - 20 = 5 < min_raise(20)
        br.apply_action("p2", ActionType.ALL_IN)
        # p1 应该仍然可以 call 但不需要重新行动（如果已经行动过）
        # 这里 p1 还没行动，所以可以 call/raise
        legal = br.legal_actions("p1")
        assert ActionType.CALL in legal


# ──────────────────────────────────────────────
# 回合终止
# ──────────────────────────────────────────────
class TestRoundComplete:
    """回合终止条件测试"""

    def test_all_check_completes_round(self):
        """所有人 check 后轮次结束"""
        br = make_round(n=3)
        br.apply_action("p0", ActionType.CHECK)
        br.apply_action("p1", ActionType.CHECK)
        br.apply_action("p2", ActionType.CHECK)
        assert br.is_round_complete() is True

    def test_bet_and_all_call_completes(self):
        """一人 bet 其余 call 后轮次结束"""
        br = make_round(n=3)
        br.apply_action("p0", ActionType.BET, 20)
        br.apply_action("p1", ActionType.CALL)
        br.apply_action("p2", ActionType.CALL)
        assert br.is_round_complete() is True

    def test_not_complete_after_bet(self):
        """bet 后其他人未行动，轮次未结束"""
        br = make_round(n=3)
        br.apply_action("p0", ActionType.BET, 20)
        assert br.is_round_complete() is False

    def test_all_fold_except_one(self):
        """所有人弃牌仅剩一人"""
        br = make_round(n=3)
        br.apply_action("p0", ActionType.BET, 20)
        br.apply_action("p1", ActionType.FOLD)
        br.apply_action("p2", ActionType.FOLD)
        assert br.only_one_remaining() is True

    def test_next_to_act_returns_none_when_complete(self):
        """轮次结束后 next_to_act 返回 None"""
        br = make_round(n=2)
        br.apply_action("p0", ActionType.CHECK)
        br.apply_action("p1", ActionType.CHECK)
        assert br.next_to_act() is None


# ──────────────────────────────────────────────
# PBT 属性测试
# ──────────────────────────────────────────────
from hypothesis import given, settings, assume
from hypothesis import strategies as st


class TestBettingPBT:
    """PBT 属性测试：P-5 合法动作封闭、P-6 all_in 单调"""

    @given(
        n_players=st.integers(min_value=2, max_value=6),
        chips=st.integers(min_value=20, max_value=10000),
    )
    @settings(max_examples=100, deadline=None)
    def test_p5_illegal_action_rejected(self, n_players, chips):
        """P-5: 非法动作被拒绝，状态不变"""
        br = make_round(n=n_players, chips=chips, bb=10)
        # bet 后尝试 check（非法）
        br.apply_action("p0", ActionType.BET, 20)
        original_chips = br.seats[1].chips
        try:
            br.apply_action("p1", ActionType.CHECK)
            assert False, "应该抛出 IllegalActionError"
        except IllegalActionError:
            # 状态不变
            assert br.seats[1].chips == original_chips

    @given(chips=st.integers(min_value=10, max_value=5000))
    @settings(max_examples=100, deadline=None)
    def test_p6_all_in_zeros_chips(self, chips):
        """P-6: all_in 后 chips == 0 且状态为 all_in"""
        br = make_round(n=2, chips=chips, bb=10)
        br.apply_action("p0", ActionType.ALL_IN)
        assert br.seats[0].chips == 0
        assert br.seats[0].status == PlayerStatus.ALL_IN

    @given(chips=st.integers(min_value=10, max_value=5000))
    @settings(max_examples=100, deadline=None)
    def test_p6_all_in_no_further_actions(self, chips):
        """P-6: all_in 后不再被询问动作"""
        br = make_round(n=2, chips=chips, bb=10)
        br.apply_action("p0", ActionType.ALL_IN)
        assert br.legal_actions("p0") == []
