"""pydantic 数据模型：GameConfig、PlayerAction、VisibleGameState、Account、AccountEvent、HandRecord 等

所有模型使用 pydantic v2 BaseModel，通过 validator 实现约束校验。
"""

from __future__ import annotations

from pydantic import BaseModel, field_validator, model_validator


# ──────────────────────────────────────────────
# AI 思考动画配置
# ──────────────────────────────────────────────
class ThinkingConfig(BaseModel):
    """AI 思考动画配置"""
    enabled: bool = True
    min_delay: float = 0.8
    show_reason: bool = True


# ──────────────────────────────────────────────
# 牌局配置
# ──────────────────────────────────────────────
class GameConfig(BaseModel):
    """牌局配置，对应 saves/games/<game_id>/config.json"""

    game_id: str                        # 牌局唯一 ID，如 "game_20260427_200000"
    mode: str = "local"                 # 游戏模式：local / network
    player_count: int                   # 玩家总数 2 ≤ n ≤ 10
    human_count: int                    # 人类玩家数量 0 或 1
    llm_ai_count: int                   # LLM AI 数量 ≥ 0
    rule_ai_count: int                  # Rule AI 数量 ≥ 0
    initial_chips: int                  # 初始筹码 ≥ big_blind × 20
    small_blind: int                    # 小盲注 ≥ 1 且 ≤ big_blind
    big_blind: int                      # 大盲注 ≥ small_blind 且 ≥ 2
    max_hands: int                      # 最大手数 ≥ 1
    created_at: str                     # ISO 格式时间戳

    @field_validator("player_count")
    @classmethod
    def _player_count_range(cls, v: int) -> int:
        """玩家总数必须在 2-10 之间"""
        if not (2 <= v <= 10):
            raise ValueError(f"player_count 必须在 2-10 之间，当前值: {v}")
        return v

    @field_validator("human_count")
    @classmethod
    def _human_count_range(cls, v: int) -> int:
        """人类玩家数量只能是 0 或 1"""
        if v not in (0, 1):
            raise ValueError(f"human_count 只能是 0 或 1，当前值: {v}")
        return v

    @field_validator("max_hands")
    @classmethod
    def _max_hands_positive(cls, v: int) -> int:
        """最大手数必须 ≥ 1"""
        if v < 1:
            raise ValueError(f"max_hands 必须 ≥ 1，当前值: {v}")
        return v

    @model_validator(mode="after")
    def _cross_field_checks(self) -> GameConfig:
        """跨字段校验：盲注关系、筹码下限、玩家数量一致性"""
        # 小盲 ≥ 1
        if self.small_blind < 1:
            raise ValueError(f"small_blind 必须 ≥ 1，当前值: {self.small_blind}")
        # 大盲 ≥ 2
        if self.big_blind < 2:
            raise ValueError(f"big_blind 必须 ≥ 2，当前值: {self.big_blind}")
        # 小盲 ≤ 大盲
        if self.small_blind > self.big_blind:
            raise ValueError(
                f"small_blind({self.small_blind}) 不能大于 big_blind({self.big_blind})"
            )
        # 初始筹码 ≥ big_blind × 20
        min_chips = self.big_blind * 20
        if self.initial_chips < min_chips:
            raise ValueError(
                f"initial_chips({self.initial_chips}) 必须 ≥ big_blind×20({min_chips})"
            )
        # 玩家数量一致性：human + llm_ai + rule_ai == player_count
        total = self.human_count + self.llm_ai_count + self.rule_ai_count
        if total != self.player_count:
            raise ValueError(
                f"human_count({self.human_count}) + llm_ai_count({self.llm_ai_count}) "
                f"+ rule_ai_count({self.rule_ai_count}) = {total}，"
                f"不等于 player_count({self.player_count})"
            )
        return self


# ──────────────────────────────────────────────
# 玩家动作
# ──────────────────────────────────────────────
class PlayerAction(BaseModel):
    """玩家动作记录，写入 hands.jsonl"""

    player_id: str                                  # 玩家 ID
    action: str                                     # fold/check/call/bet/raise/all_in
    amount: int | None = None                       # bet/raise/all_in/call 时 ≥ 0
    source: str = "human"                           # human/rule_ai/llm_ai/llm_fallback
    reason: str = ""                                # LLM 的策略说明

    @field_validator("action")
    @classmethod
    def _action_in_enum(cls, v: str) -> str:
        """动作必须是合法枚举值"""
        allowed = {"fold", "check", "call", "bet", "raise", "all_in"}
        if v not in allowed:
            raise ValueError(f"action 必须是 {allowed} 之一，当前值: {v!r}")
        return v

    @field_validator("source")
    @classmethod
    def _source_in_enum(cls, v: str) -> str:
        """来源必须是合法枚举值"""
        allowed = {"human", "rule_ai", "llm_ai", "llm_fallback"}
        if v not in allowed:
            raise ValueError(f"source 必须是 {allowed} 之一，当前值: {v!r}")
        return v

    @model_validator(mode="after")
    def _amount_check(self) -> PlayerAction:
        """bet/raise/all_in/call 时 amount 必须 ≥ 0"""
        needs_amount = {"bet", "raise", "all_in", "call"}
        if self.action in needs_amount:
            if self.amount is not None and self.amount < 0:
                raise ValueError(
                    f"action={self.action!r} 时 amount 必须 ≥ 0，当前值: {self.amount}"
                )
        return self


# ──────────────────────────────────────────────
# 玩家公开信息（其他玩家可见）
# ──────────────────────────────────────────────
class PlayerPublicView(BaseModel):
    """其他玩家的公开信息，用于 VisibleGameState"""

    player_id: str                                  # 玩家 ID
    name: str                                       # 显示名称
    agent_type: str                                 # human/rule_ai/llm_ai
    chips: int                                      # 当前筹码
    current_bet: int                                # 当前轮下注额
    status: str                                     # active/folded/all_in/busted/sitting_out
    is_dealer: bool = False                         # 是否庄家
    is_small_blind: bool = False                    # 是否小盲
    is_big_blind: bool = False                      # 是否大盲


# ──────────────────────────────────────────────
# 可见游戏状态（玩家视角）
# ──────────────────────────────────────────────
class VisibleGameState(BaseModel):
    """某位玩家视角的游戏状态，传递给 Agent.decide()"""

    viewer_player_id: str                           # 当前视角玩家 ID
    stage: str                                      # pre_flop/flop/turn/river/showdown
    pot: int                                        # 当前底池总额
    call_amount: int                                # 需要跟注的金额
    min_raise_to: int | None = None                 # 最小加注到的金额
    community_cards: list[str] = []                 # 公共牌编码，如 ["AS", "10H"]
    own_hole_cards: list[str] = []                  # 本家底牌编码
    players: list[PlayerPublicView] = []            # 所有玩家公开信息
    legal_actions: list[str] = []                   # 当前合法动作列表
    action_history: list[PlayerAction] = []         # 本手牌动作历史
    hand_no: int = 0                                # 当前手牌编号
    big_blind: int = 10                             # 大盲注金额


# ──────────────────────────────────────────────
# 账号
# ──────────────────────────────────────────────
class Account(BaseModel):
    """玩家账号，持久化到 saves/accounts.json"""

    account_id: str                                 # 唯一账号 ID
    name: str                                       # 显示名称 1-32 字符
    balance: int                                    # 余额 ≥ 0
    created_at: str                                 # ISO 格式创建时间
    updated_at: str                                 # ISO 格式更新时间

    @field_validator("name")
    @classmethod
    def _name_length(cls, v: str) -> str:
        """名称长度必须在 1-32 字符之间"""
        if not (1 <= len(v) <= 32):
            raise ValueError(f"name 长度必须在 1-32 之间，当前长度: {len(v)}")
        return v

    @field_validator("balance")
    @classmethod
    def _balance_non_negative(cls, v: int) -> int:
        """余额不可为负"""
        if v < 0:
            raise ValueError(f"balance 不可为负，当前值: {v}")
        return v


# ──────────────────────────────────────────────
# 账号事件（流水记录）
# ──────────────────────────────────────────────
class AccountEvent(BaseModel):
    """账号余额变动事件，追加写入 account_events.jsonl"""

    event_id: str                                   # 事件唯一 ID
    account_id: str                                 # 关联账号 ID
    game_id: str                                    # 关联牌局 ID
    hand_no: int                                    # 手牌编号
    before_balance: int                             # 变动前余额
    after_balance: int                              # 变动后余额
    delta: int                                      # 变动金额（可正可负）
    created_at: str                                 # ISO 格式时间戳


# ──────────────────────────────────────────────
# 摊牌条目
# ──────────────────────────────────────────────
class ShowdownEntry(BaseModel):
    """摊牌时单个玩家的手牌信息"""

    player_id: str                                  # 玩家 ID
    name: str = ""                                  # 玩家显示名称
    hole_cards: list[str]                           # 底牌编码，如 ["AS", "KS"]
    best_hand: list[str]                            # 最佳 5 张牌编码
    hand_category: str                              # 牌型名称，如 "FULL_HOUSE"


# ──────────────────────────────────────────────
# 赢家条目
# ──────────────────────────────────────────────
class WinnerEntry(BaseModel):
    """底池分配结果中的单个赢家"""

    player_id: str                                  # 玩家 ID
    amount: int                                     # 赢得金额
    pot_type: str = "main"                          # 池类型：main / side_1 / side_2 ...


# ──────────────────────────────────────────────
# 手牌记录
# ──────────────────────────────────────────────
class HandRecord(BaseModel):
    """单手牌完整记录，写入 hands.jsonl"""

    hand_no: int                                    # 手牌编号
    dealer_player_id: str                           # 庄家玩家 ID
    small_blind_player_id: str                      # 小盲玩家 ID
    big_blind_player_id: str                        # 大盲玩家 ID
    community_cards: list[str] = []                 # 公共牌编码
    actions: list[PlayerAction] = []                # 所有动作记录
    showdown: list[ShowdownEntry] = []              # 摊牌信息
    winners: list[WinnerEntry] = []                 # 赢家列表
    chip_result: dict[str, int] = {}                # player_id -> 最终筹码


# ──────────────────────────────────────────────
# accounts.json 根结构
# ──────────────────────────────────────────────
class AccountsData(BaseModel):
    """accounts.json 的根结构，包含所有账号"""

    accounts: list[Account] = []
