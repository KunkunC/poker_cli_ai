"""常量定义：阶段、动作类型、玩家状态、代理类型、游戏模式枚举及游戏常量"""

from enum import Enum


# ──────────────────────────────────────────────
# 游戏阶段
# ──────────────────────────────────────────────
class Stage(str, Enum):
    """德州扑克游戏阶段"""

    PRE_FLOP = "pre_flop"
    FLOP = "flop"
    TURN = "turn"
    RIVER = "river"
    SHOWDOWN = "showdown"


# ──────────────────────────────────────────────
# 玩家动作类型
# ──────────────────────────────────────────────
class ActionType(str, Enum):
    """玩家可执行的动作类型"""

    FOLD = "fold"       # 弃牌
    CHECK = "check"     # 过牌（无人下注时）
    CALL = "call"       # 跟注
    BET = "bet"         # 下注（无人下注时）
    RAISE = "raise"     # 加注
    ALL_IN = "all_in"   # 全下


# ──────────────────────────────────────────────
# 玩家状态
# ──────────────────────────────────────────────
class PlayerStatus(str, Enum):
    """玩家在牌局中的状态"""

    ACTIVE = "active"           # 正常参与
    FOLDED = "folded"           # 已弃牌
    ALL_IN = "all_in"           # 已全下
    BUSTED = "busted"           # 筹码归零，已淘汰
    SITTING_OUT = "sitting_out" # 暂离（联机预留）


# ──────────────────────────────────────────────
# 代理类型
# ──────────────────────────────────────────────
class AgentType(str, Enum):
    """玩家代理类型"""

    HUMAN = "human"       # 人类玩家
    RULE_AI = "rule_ai"   # 基于规则的 AI
    LLM_AI = "llm_ai"     # 基于大语言模型的 AI


# ──────────────────────────────────────────────
# 游戏模式
# ──────────────────────────────────────────────
class GameMode(str, Enum):
    """游戏运行模式"""

    LOCAL = "local"         # 本地单机
    NETWORK = "network"     # 联机（预留）


# ──────────────────────────────────────────────
# 游戏常量
# ──────────────────────────────────────────────

# 阶段顺序（不含 SHOWDOWN，用于下注轮推进）
STAGE_ORDER: list[Stage] = [Stage.PRE_FLOP, Stage.FLOP, Stage.TURN, Stage.RIVER]

# 每阶段发放的公共牌数量
COMMUNITY_DEAL_COUNT: dict[Stage, int] = {
    Stage.PRE_FLOP: 0,
    Stage.FLOP: 3,
    Stage.TURN: 1,
    Stage.RIVER: 1,
}

# 底牌数量
HOLE_CARD_COUNT: int = 2

# 最佳手牌张数
BEST_HAND_SIZE: int = 5

# 标准牌组大小
DECK_SIZE: int = 52
