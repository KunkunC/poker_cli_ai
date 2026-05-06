"""游戏状态机：HandEngine 管理一手牌的完整生命周期

职责：
- 分配庄家/盲注位
- 发底牌和公共牌
- 驱动四轮下注（Pre-Flop / Flop / Turn / River）
- 摊牌与底池分配
- 筹码守恒检查
- 生成 VisibleGameState 供 Agent 决策
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, TYPE_CHECKING

from poker_cli_ai.engine.betting import BettingRound, PlayerSeat
from poker_cli_ai.engine.card import Card
from poker_cli_ai.engine.deck import Deck
from poker_cli_ai.engine.hand_evaluator import evaluate_best_hand, HandRank
from poker_cli_ai.engine.pot import compute_side_pots, distribute_pots
from poker_cli_ai.engine.rules import (
    ActionType, COMMUNITY_DEAL_COUNT, HOLE_CARD_COUNT,
    PlayerStatus, Stage, STAGE_ORDER,
)
from poker_cli_ai.storage.models import (
    GameConfig, HandRecord, PlayerAction, PlayerPublicView,
    ShowdownEntry, VisibleGameState, WinnerEntry,
)


# ──────────────────────────────────────────────
# Agent 协议（避免循环导入）
# ──────────────────────────────────────────────
class AgentProtocol(Protocol):
    """玩家代理协议，所有 Agent 必须实现 decide 方法"""
    player_id: str

    def decide(self, visible_state: VisibleGameState) -> PlayerAction: ...


# ──────────────────────────────────────────────
# 渲染器协议（可选，用于 CLI 渲染）
# ──────────────────────────────────────────────
class RendererProtocol(Protocol):
    """渲染器协议，可选"""
    def render_table(self, snapshot: dict) -> None: ...
    def render_hand_result(self, record: HandRecord) -> None: ...


# ──────────────────────────────────────────────
# 玩家内部状态
# ──────────────────────────────────────────────
@dataclass
class PlayerInternal:
    """引擎内部的玩家状态，比 pydantic 模型更轻量"""

    player_id: str
    name: str
    agent_type: str  # human / rule_ai / llm_ai
    chips: int
    hole_cards: list[Card] = field(default_factory=list)
    current_bet: int = 0
    status: str = PlayerStatus.ACTIVE
    is_dealer: bool = False
    is_small_blind: bool = False
    is_big_blind: bool = False
    total_contribution: int = 0  # 本手牌总投入

    def to_public_view(self) -> PlayerPublicView:
        """转为公开视图（隐藏底牌）"""
        return PlayerPublicView(
            player_id=self.player_id,
            name=self.name,
            agent_type=self.agent_type,
            chips=self.chips,
            current_bet=self.current_bet,
            status=self.status,
            is_dealer=self.is_dealer,
            is_small_blind=self.is_small_blind,
            is_big_blind=self.is_big_blind,
        )

    def reset_for_new_hand(self) -> None:
        """重置为新一手牌的初始状态"""
        self.hole_cards = []
        self.current_bet = 0
        self.total_contribution = 0
        self.is_dealer = False
        self.is_small_blind = False
        self.is_big_blind = False
        if self.chips > 0:
            self.status = PlayerStatus.ACTIVE
        else:
            self.status = PlayerStatus.BUSTED


# ──────────────────────────────────────────────
# HandEngine
# ──────────────────────────────────────────────
@dataclass
class HandEngine:
    """一手牌的引擎，管理从发牌到结算的完整流程。

    Attributes:
        config: 牌局配置
        players: 玩家内部状态列表（按座位顺序）
        deck: 牌组
        hand_no: 当前手牌编号
        dealer_index: 庄家座位索引
        community_cards: 公共牌
        action_history: 本手牌所有动作记录
        stage: 当前阶段
    """

    config: GameConfig
    players: list[PlayerInternal]
    deck: Deck
    hand_no: int
    dealer_index: int
    community_cards: list[Card] = field(default_factory=list)
    action_history: list[PlayerAction] = field(default_factory=list)
    stage: str = Stage.PRE_FLOP
    thinking_config: object | None = None

    # ──────────────────────────────────────────
    # 盲注与庄家
    # ──────────────────────────────────────────

    def assign_blinds_and_dealer(self) -> None:
        """根据 dealer_index 分配庄家、小盲、大盲位。

        2 人桌特殊规则：庄家 = 小盲。
        """
        active_indices = [
            i for i, p in enumerate(self.players)
            if p.status != PlayerStatus.BUSTED
        ]
        n = len(active_indices)
        if n < 2:
            return

        # 确保 dealer_index 指向活跃玩家
        while self.players[self.dealer_index].status == PlayerStatus.BUSTED:
            self.dealer_index = (self.dealer_index + 1) % len(self.players)

        dealer_pos = active_indices.index(self.dealer_index)
        self.players[self.dealer_index].is_dealer = True

        if n == 2:
            # 2 人桌：庄家 = 小盲
            sb_idx = self.dealer_index
            bb_idx = active_indices[(dealer_pos + 1) % n]
        else:
            sb_idx = active_indices[(dealer_pos + 1) % n]
            bb_idx = active_indices[(dealer_pos + 2) % n]

        self.players[sb_idx].is_small_blind = True
        self.players[bb_idx].is_big_blind = True

    def _post_blinds(self) -> None:
        """强制下盲注"""
        for p in self.players:
            if p.is_small_blind:
                blind = min(self.config.small_blind, p.chips)
                p.chips -= blind
                p.current_bet = blind
                p.total_contribution = blind
                if p.chips == 0:
                    p.status = PlayerStatus.ALL_IN
            elif p.is_big_blind:
                blind = min(self.config.big_blind, p.chips)
                p.chips -= blind
                p.current_bet = blind
                p.total_contribution = blind
                if p.chips == 0:
                    p.status = PlayerStatus.ALL_IN

    @staticmethod
    def rotate_dealer(players: list[PlayerInternal], current_dealer: int) -> int:
        """轮转庄家到下一个非淘汰玩家。

        Returns:
            新的 dealer_index
        """
        n = len(players)
        idx = (current_dealer + 1) % n
        for _ in range(n):
            if players[idx].status != PlayerStatus.BUSTED:
                return idx
            idx = (idx + 1) % n
        return current_dealer

    # ──────────────────────────────────────────
    # 状态查询
    # ──────────────────────────────────────────

    def only_one_active(self) -> bool:
        """是否仅剩一名未弃牌玩家（含 all_in）"""
        not_folded = [
            p for p in self.players
            if p.status in (PlayerStatus.ACTIVE, PlayerStatus.ALL_IN)
        ]
        return len(not_folded) <= 1

    def _active_players(self) -> list[PlayerInternal]:
        """返回可行动的玩家（active 状态）"""
        return [p for p in self.players if p.status == PlayerStatus.ACTIVE]

    def _not_folded_players(self) -> list[PlayerInternal]:
        """返回未弃牌的玩家（active + all_in）"""
        return [
            p for p in self.players
            if p.status in (PlayerStatus.ACTIVE, PlayerStatus.ALL_IN)
        ]

    # ──────────────────────────────────────────
    # 可见状态
    # ──────────────────────────────────────────

    def visible_state_for(self, player_id: str, legal_actions: list[str] | None = None) -> VisibleGameState:
        """生成指定玩家视角的可见游戏状态。

        Args:
            player_id: 观察者玩家 ID
            legal_actions: 由调用方注入的合法动作列表

        Returns:
            VisibleGameState 对象
        """
        # 计算当前底池
        pot = sum(p.total_contribution for p in self.players)

        # 计算跟注金额和最小加注额
        viewer = next(p for p in self.players if p.player_id == player_id)
        max_bet = max((p.current_bet for p in self.players), default=0)
        call_amount = max(0, max_bet - viewer.current_bet)
        min_raise_to = max_bet + self.config.big_blind if max_bet > 0 else self.config.big_blind

        return VisibleGameState(
            viewer_player_id=player_id,
            stage=self.stage,
            pot=pot,
            call_amount=call_amount,
            min_raise_to=min_raise_to if viewer.chips > call_amount else None,
            community_cards=[c.to_code() for c in self.community_cards],
            own_hole_cards=[c.to_code() for c in viewer.hole_cards],
            players=[p.to_public_view() for p in self.players],
            legal_actions=legal_actions or [],
            action_history=list(self.action_history),
            hand_no=self.hand_no,
            big_blind=self.config.big_blind,
        )

    # ──────────────────────────────────────────
    # 主循环
    # ──────────────────────────────────────────

    def play_hand(
        self,
        agents: dict[str, AgentProtocol],
        renderer: RendererProtocol | None = None,
    ) -> HandRecord:
        """执行一手牌的完整流程。

        流程：
        1. 分配盲注和庄家
        2. 发底牌
        3. 四轮下注（Pre-Flop / Flop / Turn / River）
        4. 摊牌与底池分配
        5. 筹码守恒检查
        6. 生成 HandRecord

        Args:
            agents: {player_id: AgentProtocol} 映射
            renderer: 可选渲染器

        Returns:
            HandRecord 本手牌记录
        """
        # 记录初始总筹码（用于守恒检查）
        initial_total = sum(p.chips for p in self.players)

        # 1. 重置玩家状态并分配盲注
        for p in self.players:
            p.reset_for_new_hand()
        self.community_cards = []
        self.action_history = []
        self.stage = Stage.PRE_FLOP

        self.assign_blinds_and_dealer()
        self._post_blinds()

        # 2. 洗牌发底牌
        self.deck = Deck()
        for p in self.players:
            if p.status != PlayerStatus.BUSTED:
                p.hole_cards = self.deck.draw(HOLE_CARD_COUNT)

        # 3. 四轮下注
        if renderer and hasattr(renderer, 'start_live'):
            renderer.start_live()
        try:
            for stage in STAGE_ORDER:
                self.stage = stage

                # 发公共牌
                deal_count = COMMUNITY_DEAL_COUNT[stage]
                if deal_count > 0:
                    self.community_cards.extend(self.deck.draw(deal_count))

                # 渲染
                if renderer:
                    renderer.render_table(self._build_snapshot())

                # 如果只剩一人或无人可行动，跳过下注
                if self.only_one_active() or len(self._active_players()) <= 1:
                    # 重置 current_bet 为下一轮准备
                    for p in self.players:
                        p.current_bet = 0
                    continue

                # 创建下注轮
                self._run_betting_round(stage, agents, renderer)

                # 重置 current_bet 为下一轮准备
                for p in self.players:
                    p.current_bet = 0

                if self.only_one_active():
                    break
        finally:
            if renderer and hasattr(renderer, 'stop_live'):
                renderer.stop_live()

        # 4. 摊牌与分配
        hand_ranks, showdown_entries = self._do_showdown()
        contributions = {p.player_id: p.total_contribution for p in self.players}
        folded = {p.player_id for p in self.players if p.status == PlayerStatus.FOLDED}

        last_standing = self._not_folded_players()
        if len(last_standing) <= 1 and not hand_ranks:
            # 仅剩一人，直接获得全部底池，跳过 compute_side_pots
            total_pot = sum(contributions.values())
            if last_standing:
                payout = {last_standing[0].player_id: total_pot}
            else:
                payout = {}
        else:
            pots = compute_side_pots(contributions, folded)
            if hand_ranks:
                seat_order = [p.player_id for p in self.players]
                payout = distribute_pots(pots, hand_ranks, seat_order)
            else:
                total_pot = sum(p.amount for p in pots)
                if last_standing:
                    payout = {last_standing[0].player_id: total_pot}
                else:
                    payout = {}

        # 应用赢利到筹码
        for pid, amount in payout.items():
            player = next(p for p in self.players if p.player_id == pid)
            player.chips += amount

        # 5. 筹码守恒检查
        final_total = sum(p.chips for p in self.players)
        assert final_total == initial_total, (
            f"筹码不守恒: initial={initial_total}, final={final_total}"
        )

        # 6. 生成 HandRecord
        dealer_p = next((p for p in self.players if p.is_dealer), self.players[0])
        sb_p = next((p for p in self.players if p.is_small_blind), self.players[0])
        bb_p = next((p for p in self.players if p.is_big_blind), self.players[0])

        winners = [
            WinnerEntry(player_id=pid, amount=amt)
            for pid, amt in payout.items() if amt > 0
        ]

        record = HandRecord(
            hand_no=self.hand_no,
            dealer_player_id=dealer_p.player_id,
            small_blind_player_id=sb_p.player_id,
            big_blind_player_id=bb_p.player_id,
            community_cards=[c.to_code() for c in self.community_cards],
            actions=list(self.action_history),
            showdown=showdown_entries,
            winners=winners,
            chip_result={p.player_id: p.chips for p in self.players},
        )

        if renderer:
            renderer.render_hand_result(record)

        return record

    # ──────────────────────────────────────────
    # 内部方法
    # ──────────────────────────────────────────

    def _run_betting_round(
        self,
        stage: str,
        agents: dict[str, AgentProtocol],
        renderer: RendererProtocol | None,
    ) -> None:
        """执行一轮下注。

        Args:
            stage: 当前阶段
            agents: Agent 映射
            renderer: 可选渲染器
        """
        # 构建 BettingRound 的座位
        seats = []
        for p in self.players:
            seats.append(PlayerSeat(
                player_id=p.player_id,
                chips=p.chips,
                current_bet=p.current_bet,
                status=p.status,
            ))

        # 确定起始行动位置
        start_idx = self._get_start_index(stage)

        br = BettingRound(
            seats=seats,
            current_bet=max(s.current_bet for s in seats),
            big_blind=self.config.big_blind,
            start_index=start_idx,
            bb_player_id=self._get_bb_player_id() if stage == Stage.PRE_FLOP else None,
        )

        while not br.is_round_complete():
            seat = br.next_to_act()
            if seat is None:
                break

            # 同步 BettingRound 的合法动作到 VisibleGameState
            player = next(p for p in self.players if p.player_id == seat.player_id)

            # 通过 BettingRound 获取合法动作并注入 visible_state
            vs_legal = br.legal_actions(seat.player_id)
            vs = self.visible_state_for(seat.player_id, legal_actions=vs_legal)
            # 修正 call_amount 和 min_raise_to 使用 BettingRound 的精确值
            vs = VisibleGameState(
                viewer_player_id=vs.viewer_player_id,
                stage=vs.stage,
                pot=sum(p.total_contribution for p in self.players),
                call_amount=max(0, br.current_bet - seat.current_bet),
                min_raise_to=(
                    br.current_bet + br.min_raise
                    if seat.chips > (br.current_bet - seat.current_bet)
                    else None
                ),
                community_cards=vs.community_cards,
                own_hole_cards=vs.own_hole_cards,
                players=vs.players,
                legal_actions=vs_legal,
                action_history=list(self.action_history),
                hand_no=self.hand_no,
                big_blind=self.config.big_blind,
            )

            # 调用 Agent 决策
            agent = agents[seat.player_id]
            # 人类玩家行动时暂停 Live 避免与 input() 冲突
            is_human = getattr(agent, 'agent_type', '') == 'human'
            if is_human and renderer and hasattr(renderer, 'stop_live'):
                renderer.stop_live()
            if hasattr(agent, 'decide_with_display'):
                _console = getattr(renderer, 'console', None) if renderer else None
                action = agent.decide_with_display(vs, console=_console,
                                                   thinking_config=self.thinking_config)
            else:
                action = agent.decide(vs)
            if is_human and renderer and hasattr(renderer, 'start_live'):
                renderer.start_live()

            # 应用动作到 BettingRound
            delta = br.apply_action(
                seat.player_id, action.action, action.amount
            )

            # 同步回 PlayerInternal
            player.chips = seat.chips
            player.current_bet = seat.current_bet
            player.status = seat.status
            player.total_contribution += delta

            # 记录动作
            self.action_history.append(action)

            # 渲染
            if renderer:
                renderer.render_table(self._build_snapshot())

    def _get_bb_player_id(self) -> str | None:
        """获取大盲玩家 ID"""
        for p in self.players:
            if p.is_big_blind and p.status == PlayerStatus.ACTIVE:
                return p.player_id
        return None

    def _get_start_index(self, stage: str) -> int:
        """获取下注轮的起始行动位置索引。

        Pre-Flop: 大盲后一位（UTG）
        其他轮: 小盲位（或庄家后第一个活跃玩家）
        """
        active_indices = [
            i for i, p in enumerate(self.players)
            if p.status in (PlayerStatus.ACTIVE, PlayerStatus.ALL_IN)
        ]
        if not active_indices:
            return 0

        if stage == Stage.PRE_FLOP:
            # UTG = 大盲后一位
            bb_idx = next(
                (i for i, p in enumerate(self.players) if p.is_big_blind),
                0,
            )
            start = (bb_idx + 1) % len(self.players)
        else:
            # 小盲位或庄家后第一个活跃玩家
            sb_idx = next(
                (i for i, p in enumerate(self.players) if p.is_small_blind),
                None,
            )
            if sb_idx is not None:
                start = sb_idx
            else:
                start = (self.dealer_index + 1) % len(self.players)

        # 跳到第一个活跃玩家
        n = len(self.players)
        for _ in range(n):
            if self.players[start].status == PlayerStatus.ACTIVE:
                return start
            start = (start + 1) % n
        return 0

    def _do_showdown(self) -> tuple[dict[str, HandRank], list[ShowdownEntry]]:
        """执行摊牌：评估所有未弃牌玩家的最佳牌型。

        Returns:
            (hand_ranks, showdown_entries)
        """
        not_folded = self._not_folded_players()

        # 仅剩一人无需摊牌
        if len(not_folded) <= 1:
            return {}, []

        self.stage = Stage.SHOWDOWN
        hand_ranks: dict[str, HandRank] = {}
        entries: list[ShowdownEntry] = []

        for p in not_folded:
            hr = evaluate_best_hand(p.hole_cards, self.community_cards)
            hand_ranks[p.player_id] = hr
            entries.append(ShowdownEntry(
                player_id=p.player_id,
                name=p.name,
                hole_cards=[c.to_code() for c in p.hole_cards],
                best_hand=[c.to_code() for c in hr.best_five],
                hand_category=hr.category.name,
            ))

        return hand_ranks, entries

    def _build_snapshot(self) -> dict:
        """构建当前状态快照（用于渲染）"""
        return {
            "hand_no": self.hand_no,
            "stage": self.stage,
            "pot": sum(p.total_contribution for p in self.players),
            "community_cards": [c.to_code() for c in self.community_cards],
            "players": [
                {
                    "player_id": p.player_id,
                    "name": p.name,
                    "chips": p.chips,
                    "current_bet": p.current_bet,
                    "status": p.status,
                    "is_dealer": p.is_dealer,
                    "is_small_blind": p.is_small_blind,
                    "is_big_blind": p.is_big_blind,
                }
                for p in self.players
            ],
        }
