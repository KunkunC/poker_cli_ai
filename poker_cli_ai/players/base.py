"""PlayerAgent 抽象基类

所有玩家代理（HumanAgent、RuleAgent、LLMAgent）必须继承此基类，
实现 decide() 方法，接收 VisibleGameState 返回 PlayerAction。
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from poker_cli_ai.storage.models import PlayerAction, VisibleGameState


class PlayerAgent(ABC):
    """玩家代理抽象基类。

    所有 Agent 必须实现 decide 方法，该方法接收当前可见游戏状态，
    返回一个合法的 PlayerAction。

    Attributes:
        player_id: 玩家唯一 ID
        name: 显示名称
        agent_type: 代理类型（human / rule_ai / llm_ai）
    """

    def __init__(self, player_id: str, name: str, agent_type: str) -> None:
        self.player_id = player_id
        self.name = name
        self.agent_type = agent_type

    @abstractmethod
    def decide(self, visible_state: VisibleGameState) -> PlayerAction:
        """根据当前可见游戏状态做出决策。"""
        ...

    def decide_with_display(self, visible_state: VisibleGameState,
                            console=None, thinking_config=None) -> PlayerAction:
        """带思考动画的决策包装。人类玩家直接调用 decide()。"""
        if self.agent_type == "human" or console is None:
            return self.decide(visible_state)

        if thinking_config and not thinking_config.enabled:
            return self.decide(visible_state)

        from poker_cli_ai.cli.thinking import ThinkingDisplay
        min_delay = thinking_config.min_delay if thinking_config else 0.8
        show_reason = thinking_config.show_reason if thinking_config else True
        with ThinkingDisplay(self.name, self.agent_type, console, min_delay) as display:
            action = self.decide(visible_state)
            reason = action.reason if show_reason else ""
            display.show_decision(action.action, action.amount, reason)
        return action
