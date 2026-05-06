"""下注轮次机：管理单轮下注的合法动作、动作应用、回合终止判定

核心规则：
- 无人下注时可 Check / Bet / All-in
- 有人下注时可 Fold / Call / Raise / All-in
- min_raise 初始等于 big_blind，每次有效 raise 后更新为加注增量
- all_in 金额不足 min_raise 时不重新打开加注权（reopen=False）
- 仅剩一名未弃牌玩家时整手牌直接终止
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from poker_cli_ai.engine.rules import ActionType, PlayerStatus

if TYPE_CHECKING:
    from poker_cli_ai.storage.models import PlayerAction


@dataclass
class PlayerSeat:
    """下注轮中的玩家座位状态（轻量级，不依赖 pydantic）"""

    player_id: str
    chips: int
    current_bet: int = 0
    status: str = "active"  # active / folded / all_in / busted


class IllegalActionError(Exception):
    """非法动作异常"""
    pass


@dataclass
class BettingRound:
    """单轮下注管理器。

    Attributes:
        seats: 所有玩家座位（按座位顺序）
        current_bet: 当前轮最高下注额
        min_raise: 最小加注增量
        big_blind: 大盲注金额
        _action_idx: 当前行动玩家索引
        _actions_since_last_raise: 自上次加注以来的行动计数
        _acted: 已行动过的玩家集合
        _num_active_at_start: 轮开始时的活跃玩家数
    """

    seats: list[PlayerSeat]
    current_bet: int = 0
    min_raise: int = 0
    big_blind: int = 10
    start_index: int = 0
    bb_player_id: str | None = None
    _action_idx: int = 0
    _actions_since_last_raise: int = 0
    _acted: set[str] = field(default_factory=set)
    _num_active_at_start: int = 0
    _round_started: bool = False

    def __post_init__(self) -> None:
        if not self._round_started:
            self._action_idx = self.start_index
            self._num_active_at_start = sum(
                1 for s in self.seats if s.status == PlayerStatus.ACTIVE
            )
            if self.min_raise == 0:
                self.min_raise = self.big_blind
            self._round_started = True

    # ──────────────────────────────────────────
    # 合法动作
    # ──────────────────────────────────────────

    def legal_actions(self, player_id: str) -> list[str]:
        """计算指定玩家当前可执行的合法动作列表。

        Args:
            player_id: 玩家 ID

        Returns:
            合法动作字符串列表，如 ["check", "bet", "all_in"]
        """
        seat = self._get_seat(player_id)

        # 非活跃玩家无合法动作
        if seat.status != PlayerStatus.ACTIVE:
            return []

        to_call = self.current_bet - seat.current_bet
        actions: list[str] = []

        if to_call <= 0:
            # 无人下注或已匹配
            actions.append(ActionType.CHECK)
            if seat.chips > 0:
                if self.current_bet == 0:
                    actions.append(ActionType.BET)
                else:
                    actions.append(ActionType.RAISE)
                actions.append(ActionType.ALL_IN)
        else:
            # 有人下注，需要跟注或弃牌
            actions.append(ActionType.FOLD)
            if seat.chips >= to_call:
                actions.append(ActionType.CALL)
            elif seat.chips > 0:
                # 筹码不足以 call，只能 all_in
                actions.append(ActionType.ALL_IN)
            if seat.chips > to_call:
                actions.append(ActionType.RAISE)
                actions.append(ActionType.ALL_IN)

        # 去重（all_in 可能被加两次）
        seen: set[str] = set()
        unique: list[str] = []
        for a in actions:
            if a not in seen:
                seen.add(a)
                unique.append(a)
        return unique

    # ──────────────────────────────────────────
    # 应用动作
    # ──────────────────────────────────────────

    def apply_action(self, player_id: str, action: str,
                     amount: int | None = None) -> int:
        """应用玩家动作，更新座位状态和轮次状态。

        Args:
            player_id: 玩家 ID
            action: 动作类型字符串
            amount: 下注/加注金额（bet/raise 时为 raise-to 目标值）

        Returns:
            本次动作实际从筹码中扣除的金额（delta）

        Raises:
            IllegalActionError: 动作不合法时抛出
        """
        seat = self._get_seat(player_id)
        legal = self.legal_actions(player_id)

        if action not in legal:
            raise IllegalActionError(
                f"非法动作: player={player_id}, action={action}, "
                f"legal={legal}"
            )

        delta = 0

        if action == ActionType.FOLD:
            seat.status = PlayerStatus.FOLDED

        elif action == ActionType.CHECK:
            pass  # 无筹码变动

        elif action == ActionType.CALL:
            to_call = self.current_bet - seat.current_bet
            delta = min(to_call, seat.chips)
            seat.chips -= delta
            seat.current_bet += delta
            if seat.chips == 0:
                seat.status = PlayerStatus.ALL_IN

        elif action == ActionType.BET:
            # bet 只在 current_bet == 0 时合法
            bet_amount = amount if amount is not None else self.big_blind
            if bet_amount < self.big_blind:
                bet_amount = self.big_blind
            if bet_amount > seat.chips:
                bet_amount = seat.chips
            delta = bet_amount
            seat.chips -= delta
            seat.current_bet = bet_amount
            self.current_bet = bet_amount
            self.min_raise = bet_amount
            self._actions_since_last_raise = 0
            self._acted.clear()
            if seat.chips == 0:
                seat.status = PlayerStatus.ALL_IN

        elif action == ActionType.RAISE:
            # amount 是 raise-to 目标值
            target = amount if amount is not None else (
                self.current_bet + self.min_raise
            )
            # 校验最小加注量
            raise_increment = target - self.current_bet
            if raise_increment < self.min_raise and target < seat.current_bet + seat.chips:
                raise IllegalActionError(
                    f"加注量不足: raise_to={target}, current_bet={self.current_bet}, "
                    f"min_raise={self.min_raise}"
                )
            if target > seat.current_bet + seat.chips:
                target = seat.current_bet + seat.chips
            delta = target - seat.current_bet
            seat.chips -= delta
            seat.current_bet = target
            self.min_raise = target - self.current_bet
            self.current_bet = target
            self._actions_since_last_raise = 0
            self._acted.clear()
            if seat.chips == 0:
                seat.status = PlayerStatus.ALL_IN

        elif action == ActionType.ALL_IN:
            delta = seat.chips
            seat.current_bet += delta
            seat.chips = 0
            seat.status = PlayerStatus.ALL_IN
            # 如果 all_in 超过当前最高注，更新
            if seat.current_bet > self.current_bet:
                raise_increment = seat.current_bet - self.current_bet
                # 只有加注增量 >= min_raise 才重新打开加注权
                if raise_increment >= self.min_raise:
                    self.min_raise = raise_increment
                    self._actions_since_last_raise = 0
                    self._acted.clear()
                self.current_bet = seat.current_bet

        # 记录已行动
        self._acted.add(player_id)
        self._actions_since_last_raise += 1

        return delta

    # ──────────────────────────────────────────
    # 回合状态查询
    # ──────────────────────────────────────────

    def is_round_complete(self) -> bool:
        """判断当前下注轮是否结束。

        结束条件：
        1. 仅剩 0 或 1 名活跃玩家（其余全部 fold 或 all_in）
        2. 所有活跃玩家都已行动且下注额匹配当前最高注
        3. Pre-Flop 时 BB 未行动则不结束（BB Option）

        Returns:
            True 表示本轮结束
        """
        active = [s for s in self.seats if s.status == PlayerStatus.ACTIVE]

        # 无活跃玩家或仅剩一人
        if len(active) <= 1:
            return True

        # 所有活跃玩家下注额匹配且都已行动
        all_matched = all(s.current_bet == self.current_bet for s in active)
        all_acted = all(s.player_id in self._acted for s in active)

        if not (all_matched and all_acted):
            return False

        # BB Option: Pre-Flop 时 BB 未行动过则不结束
        if self.bb_player_id and self.bb_player_id not in self._acted:
            bb_seat = next(
                (s for s in active if s.player_id == self.bb_player_id), None
            )
            if bb_seat is not None:
                return False

        return True

    def next_to_act(self) -> PlayerSeat | None:
        """找到下一个需要行动的玩家。

        从当前索引开始，按座位顺序查找第一个活跃且未完成行动的玩家。

        Returns:
            下一个需要行动的 PlayerSeat，如果轮次结束返回 None
        """
        if self.is_round_complete():
            return None

        active = [s for s in self.seats if s.status == PlayerStatus.ACTIVE]
        if not active:
            return None

        # 从 _action_idx 开始循环查找
        n = len(self.seats)
        for i in range(n):
            idx = (self._action_idx + i) % n
            seat = self.seats[idx]
            if seat.status != PlayerStatus.ACTIVE:
                continue
            # 需要行动：未行动过，或下注额不匹配
            if (seat.player_id not in self._acted
                    or seat.current_bet < self.current_bet):
                self._action_idx = (idx + 1) % n
                return seat

        return None

    def only_one_remaining(self) -> bool:
        """是否仅剩一名未弃牌玩家（含 all_in）。

        Returns:
            True 表示整手牌应直接终止
        """
        not_folded = [
            s for s in self.seats
            if s.status in (PlayerStatus.ACTIVE, PlayerStatus.ALL_IN)
        ]
        return len(not_folded) <= 1

    def active_count(self) -> int:
        """返回当前活跃（可行动）的玩家数量。"""
        return sum(1 for s in self.seats if s.status == PlayerStatus.ACTIVE)

    # ──────────────────────────────────────────
    # 内部辅助
    # ──────────────────────────────────────────

    def _get_seat(self, player_id: str) -> PlayerSeat:
        """根据 player_id 查找座位。

        Raises:
            ValueError: 玩家不存在
        """
        for seat in self.seats:
            if seat.player_id == player_id:
                return seat
        raise ValueError(f"玩家不存在: {player_id}")

    def get_contributions(self) -> dict[str, int]:
        """返回每个玩家在本轮的总投入。"""
        return {s.player_id: s.current_bet for s in self.seats}

    def get_folded(self) -> set[str]:
        """返回已弃牌的玩家 ID 集合。"""
        return {s.player_id for s in self.seats if s.status == PlayerStatus.FOLDED}
