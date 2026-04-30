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
        """根据当前可见游戏状态做出决策。

        Args:
            visible_state: 当前玩家视角的游戏状态

        Returns:
            PlayerAction 对象，action 必须在 visible_state.legal_actions 中
        """
        ...
