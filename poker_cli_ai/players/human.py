"""HumanAgent：人类玩家代理，桥接 CLI 交互

通过 cli.prompts.prompt_action 获取人类玩家的决策，
并通过 cli.renderer 展示手牌和合法动作。
"""

from __future__ import annotations

from poker_cli_ai.cli.renderer import Renderer
from poker_cli_ai.players.base import PlayerAgent
from poker_cli_ai.storage.models import PlayerAction, VisibleGameState


class HumanAgent(PlayerAgent):
    """人类玩家代理。

    通过终端交互获取玩家决策，支持：
    - 显示手牌
    - 显示合法动作菜单
    - 数字/英文输入
    - 非法输入重试（最多 3 次，超过自动 fold）
    """

    def __init__(
        self,
        player_id: str,
        name: str,
        renderer: Renderer | None = None,
        account_id: str | None = None,
    ) -> None:
        super().__init__(player_id, name, agent_type="human")
        self.renderer = renderer or Renderer()
        self.account_id = account_id

    def decide(self, visible_state: VisibleGameState) -> PlayerAction:
        """通过 CLI 交互获取人类玩家决策。

        Args:
            visible_state: 当前可见游戏状态

        Returns:
            PlayerAction 对象
        """
        # 显示手牌
        self.renderer.render_own_hand(
            self.player_id, visible_state.own_hole_cards
        )

        # 显示合法动作
        legal = visible_state.legal_actions
        self.renderer.render_legal_actions(
            legal=legal,
            call_amount=visible_state.call_amount,
            min_raise_to=visible_state.min_raise_to,
            your_chips=self._get_my_chips(visible_state),
        )

        # 获取输入（最多重试 3 次）
        max_retries = 3
        for attempt in range(max_retries):
            try:
                action, amount = self._get_input(visible_state)
                if action in legal:
                    return PlayerAction(
                        player_id=self.player_id,
                        action=action,
                        amount=amount,
                        source="human",
                    )
                self.renderer.console.print(
                    f"[red]不合法的动作: {action}，请重新选择[/red]"
                )
            except (ValueError, IndexError) as e:
                self.renderer.console.print(f"[red]输入错误: {e}[/red]")

        # 超过重试次数，自动 fold
        self.renderer.console.print(
            "[yellow]连续输入错误，自动弃牌[/yellow]"
        )
        return PlayerAction(
            player_id=self.player_id,
            action="fold",
            amount=None,
            source="human",
            reason="auto_fold_invalid_input",
        )

    def _get_input(
        self, vs: VisibleGameState
    ) -> tuple[str, int | None]:
        """从终端获取玩家输入。

        支持：
        - 数字选择（1, 2, 3...）
        - 英文动作名（fold, call, raise 100）

        Returns:
            (action, amount) 元组
        """
        legal = vs.legal_actions
        raw = self.renderer.console.input(
            "[bold green]请选择动作：[/bold green]"
        ).strip().lower()

        # 尝试数字选择
        if raw.isdigit():
            idx = int(raw) - 1
            if 0 <= idx < len(legal):
                action = legal[idx]
                amount = self._resolve_amount(action, vs)
                return action, amount
            raise ValueError(f"请输入 1-{len(legal)}")

        # 尝试英文动作名解析
        parts = raw.split()
        action = parts[0]

        # 动作别名
        aliases = {"f": "fold", "c": "call", "r": "raise", "k": "check", "b": "bet", "a": "all_in"}
        action = aliases.get(action, action)

        amount = None
        if len(parts) > 1:
            try:
                amount = int(parts[1])
            except ValueError:
                pass

        if amount is None:
            amount = self._resolve_amount(action, vs)

        return action, amount

    def _resolve_amount(
        self, action: str, vs: VisibleGameState
    ) -> int | None:
        """根据动作类型解析金额。

        raise/bet 未带金额时追问。
        """
        if action in ("fold", "check"):
            return None
        if action == "call":
            return vs.call_amount
        if action == "all_in":
            return self._get_my_chips(vs)
        if action in ("raise", "bet"):
            # 追问金额
            try:
                raw = self.renderer.console.input(
                    f"[bold green]加注至多少筹码？（最小 {vs.min_raise_to}）：[/bold green]"
                ).strip()
                return int(raw)
            except ValueError:
                return vs.min_raise_to
        return None

    def _get_my_chips(self, vs: VisibleGameState) -> int:
        """获取本家当前筹码"""
        for p in vs.players:
            if p.player_id == self.player_id:
                return p.chips
        return 0
