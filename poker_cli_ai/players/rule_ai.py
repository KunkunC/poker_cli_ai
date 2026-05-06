"""RuleAgent：基于规则的 AI 玩家

策略核心：
- Pre-Flop：使用静态起手牌强度表
- Flop/Turn/River：使用简化蒙特卡洛胜率估算
- 根据手牌强度和底池赔率决定 check/call/raise/fold
- 支持 Easy/Normal/Hard 三档难度

默认 Normal 难度：200 次蒙特卡洛采样，15% bluff 概率。
"""

from __future__ import annotations

import random
from itertools import combinations

from poker_cli_ai.engine.card import Card, Rank, Suit
from poker_cli_ai.engine.hand_evaluator import evaluate_best_hand
from poker_cli_ai.engine.rules import ActionType
from poker_cli_ai.players.base import PlayerAgent
from poker_cli_ai.storage.models import PlayerAction, VisibleGameState


# ──────────────────────────────────────────────
# Pre-Flop 起手牌强度表（简化版）
# ──────────────────────────────────────────────
# 键：(高牌rank, 低牌rank, 是否同花)
# 值：0.0 ~ 1.0 强度
PREFLOP_STRENGTH: dict[tuple[int, int, bool], float] = {}


def _init_preflop_table() -> None:
    """初始化 Pre-Flop 起手牌表"""
    # 口袋对子
    pair_strengths = {
        14: 1.0, 13: 0.95, 12: 0.90, 11: 0.85, 10: 0.80,
        9: 0.72, 8: 0.65, 7: 0.58, 6: 0.52, 5: 0.46,
        4: 0.40, 3: 0.35, 2: 0.30,
    }
    for r, s in pair_strengths.items():
        PREFLOP_STRENGTH[(r, r, True)] = s
        PREFLOP_STRENGTH[(r, r, False)] = s

    # 非对子：基于 Chen 公式简化
    for hi in range(2, 15):
        for lo in range(2, hi):
            gap = hi - lo
            base = (hi + lo) / 28.0  # 归一化到 0~1
            # 同花加成
            suited_bonus = 0.05
            # 连张加成
            connected_bonus = 0.03 if gap == 1 else (0.01 if gap == 2 else 0)
            # A 高牌加成
            ace_bonus = 0.08 if hi == 14 else 0
            strength = min(1.0, base + connected_bonus + ace_bonus)
            PREFLOP_STRENGTH[(hi, lo, True)] = min(1.0, strength + suited_bonus)
            PREFLOP_STRENGTH[(hi, lo, False)] = strength


_init_preflop_table()


def get_preflop_strength(hole_cards: list[str]) -> float:
    """获取 Pre-Flop 起手牌强度。

    Args:
        hole_cards: 底牌编码列表，如 ["AS", "KH"]

    Returns:
        0.0 ~ 1.0 的强度值
    """
    if len(hole_cards) != 2:
        return 0.5
    c1 = Card.from_code(hole_cards[0])
    c2 = Card.from_code(hole_cards[1])
    hi = max(c1.rank.value, c2.rank.value)
    lo = min(c1.rank.value, c2.rank.value)
    suited = c1.suit == c2.suit
    return PREFLOP_STRENGTH.get((hi, lo, suited), 0.3)


def estimate_hand_strength_mc(
    hole_cards: list[str],
    community_cards: list[str],
    n_samples: int = 200,
    n_opponents: int = 1,
) -> float:
    """使用蒙特卡洛模拟估算手牌胜率。

    随机补全公共牌和对手底牌，统计本家胜率。

    Args:
        hole_cards: 本家底牌编码
        community_cards: 已发公共牌编码
        n_samples: 采样次数
        n_opponents: 活跃对手数量

    Returns:
        0.0 ~ 1.0 的胜率估算
    """
    my_cards = [Card.from_code(c) for c in hole_cards]
    comm_cards = [Card.from_code(c) for c in community_cards]
    known = set(my_cards + comm_cards)

    # 构建剩余牌池
    all_cards = [Card(Rank(r), Suit(s)) for s in Suit for r in Rank]
    remaining = [c for c in all_cards if c not in known]

    wins = 0
    ties = 0

    for _ in range(n_samples):
        deck = list(remaining)
        random.shuffle(deck)
        idx = 0

        # 补全公共牌到 5 张
        need = 5 - len(comm_cards)
        sim_comm = comm_cards + deck[idx:idx + need]
        idx += need

        # 模拟多个对手
        my_rank = evaluate_best_hand(my_cards, sim_comm)
        beat_all = True
        tie_all = True
        for _ in range(n_opponents):
            opp_hole = deck[idx:idx + 2]
            idx += 2
            opp_rank = evaluate_best_hand(opp_hole, sim_comm)
            if my_rank < opp_rank:
                beat_all = False
                tie_all = False
                break
            elif my_rank > opp_rank:
                tie_all = False

        if beat_all and not tie_all:
            wins += 1
        elif beat_all and tie_all:
            ties += 1

    return (wins + ties * 0.5) / max(1, n_samples)


# ──────────────────────────────────────────────
# 难度配置
# ──────────────────────────────────────────────
DIFFICULTY_CONFIG = {
    "easy": {"samples": 50, "bluff_rate": 0.05},
    "normal": {"samples": 200, "bluff_rate": 0.15},
    "hard": {"samples": 500, "bluff_rate": 0.25},
}


class RuleAgent(PlayerAgent):
    """基于规则的 AI 玩家。

    策略：
    - 强牌（strength >= 0.85）：加注
    - 中等牌（strength >= 0.55）：根据赔率 call/check
    - 弱牌：check 或 fold
    - 随机 bluff

    Attributes:
        difficulty: 难度等级（easy/normal/hard）
        samples: 蒙特卡洛采样次数
        bluff_rate: bluff 概率
    """

    def __init__(
        self,
        player_id: str,
        name: str,
        difficulty: str = "normal",
    ) -> None:
        super().__init__(player_id, name, agent_type="rule_ai")
        config = DIFFICULTY_CONFIG.get(difficulty, DIFFICULTY_CONFIG["normal"])
        self.difficulty = difficulty
        self.samples: int = config["samples"]
        self.bluff_rate: float = config["bluff_rate"]

    def decide(self, visible_state: VisibleGameState) -> PlayerAction:
        """基于规则做出决策。

        Args:
            visible_state: 当前可见游戏状态

        Returns:
            合法的 PlayerAction
        """
        legal = visible_state.legal_actions
        if not legal:
            return PlayerAction(
                player_id=self.player_id, action="fold",
                source="rule_ai",
            )

        # 估算手牌强度
        if not visible_state.community_cards:
            strength = get_preflop_strength(visible_state.own_hole_cards)
        else:
            n_opponents = sum(
                1 for p in visible_state.players
                if p.player_id != self.player_id and p.status == "active"
            )
            strength = estimate_hand_strength_mc(
                visible_state.own_hole_cards,
                visible_state.community_cards,
                self.samples,
                n_opponents=max(1, n_opponents),
            )

        call_amount = visible_state.call_amount
        pot = visible_state.pot
        pot_odds = call_amount / max(1, pot + call_amount)
        bb = visible_state.big_blind

        # Bluff 检查
        if random.random() < self.bluff_rate:
            if ActionType.RAISE in legal and visible_state.min_raise_to:
                return PlayerAction(
                    player_id=self.player_id,
                    action=ActionType.RAISE,
                    amount=visible_state.min_raise_to,
                    source="rule_ai",
                    reason="bluff",
                )
            if ActionType.BET in legal:
                return PlayerAction(
                    player_id=self.player_id,
                    action=ActionType.BET,
                    amount=bb,
                    source="rule_ai",
                    reason="bluff",
                )

        # 强牌：加注
        if strength >= 0.85:
            return self._strong_hand(legal, visible_state, pot, bb)

        # 中等牌：根据赔率决定
        if strength >= 0.55:
            return self._medium_hand(legal, visible_state, strength, pot_odds, call_amount)

        # 弱牌：check 或 fold
        return self._weak_hand(legal, visible_state, pot_odds, call_amount)

    def _strong_hand(
        self, legal: list[str], vs: VisibleGameState, pot: int, bb: int,
    ) -> PlayerAction:
        """强牌策略：加注至 pot * 0.7 或 all_in"""
        # 获取本家筹码
        my_chips = self._get_my_chips(vs)
        target = min(my_chips + vs.call_amount, max(bb * 3, int(pot * 0.7)))

        if ActionType.RAISE in legal and vs.min_raise_to:
            raise_to = max(target, vs.min_raise_to)
            return PlayerAction(
                player_id=self.player_id,
                action=ActionType.RAISE,
                amount=raise_to,
                source="rule_ai",
                reason="strong_hand_raise",
            )
        if ActionType.BET in legal:
            return PlayerAction(
                player_id=self.player_id,
                action=ActionType.BET,
                amount=max(bb, target),
                source="rule_ai",
                reason="strong_hand_bet",
            )
        if ActionType.CALL in legal:
            return PlayerAction(
                player_id=self.player_id,
                action=ActionType.CALL,
                amount=vs.call_amount,
                source="rule_ai",
                reason="strong_hand_call",
            )
        if ActionType.CHECK in legal:
            return PlayerAction(
                player_id=self.player_id,
                action=ActionType.CHECK,
                source="rule_ai",
                reason="strong_hand_check",
            )
        return self._fallback(legal)

    def _medium_hand(
        self, legal: list[str], vs: VisibleGameState,
        strength: float, pot_odds: float, call_amount: int,
    ) -> PlayerAction:
        """中等牌策略：根据赔率 call/check"""
        if pot_odds < strength - 0.1 and ActionType.CALL in legal:
            return PlayerAction(
                player_id=self.player_id,
                action=ActionType.CALL,
                amount=call_amount,
                source="rule_ai",
                reason="medium_hand_call",
            )
        if ActionType.CHECK in legal:
            return PlayerAction(
                player_id=self.player_id,
                action=ActionType.CHECK,
                source="rule_ai",
                reason="medium_hand_check",
            )
        if ActionType.CALL in legal and call_amount <= self._get_my_chips(vs) * 0.1:
            return PlayerAction(
                player_id=self.player_id,
                action=ActionType.CALL,
                amount=call_amount,
                source="rule_ai",
                reason="medium_hand_cheap_call",
            )
        return PlayerAction(
            player_id=self.player_id,
            action=ActionType.FOLD,
            source="rule_ai",
            reason="medium_hand_fold",
        ) if ActionType.FOLD in legal else self._fallback(legal)

    def _weak_hand(
        self, legal: list[str], vs: VisibleGameState,
        pot_odds: float, call_amount: int,
    ) -> PlayerAction:
        """弱牌策略：check 或 fold"""
        if ActionType.CHECK in legal:
            return PlayerAction(
                player_id=self.player_id,
                action=ActionType.CHECK,
                source="rule_ai",
                reason="weak_hand_check",
            )
        # 极低赔率时跟注
        if pot_odds < 0.1 and ActionType.CALL in legal:
            return PlayerAction(
                player_id=self.player_id,
                action=ActionType.CALL,
                amount=call_amount,
                source="rule_ai",
                reason="weak_hand_cheap_call",
            )
        if ActionType.FOLD in legal:
            return PlayerAction(
                player_id=self.player_id,
                action=ActionType.FOLD,
                source="rule_ai",
                reason="weak_hand_fold",
            )
        return self._fallback(legal)

    def _fallback(self, legal: list[str]) -> PlayerAction:
        """兜底：从合法动作中选第一个"""
        action = legal[0] if legal else ActionType.FOLD
        return PlayerAction(
            player_id=self.player_id,
            action=action,
            source="rule_ai",
            reason="fallback",
        )

    def _get_my_chips(self, vs: VisibleGameState) -> int:
        """获取本家当前筹码"""
        for p in vs.players:
            if p.player_id == self.player_id:
                return p.chips
        return 0
