"""LLMAgent：基于大语言模型的 AI 玩家

支持三种 provider：
- openai_compatible：OpenAI 原生 API（gpt-4o 等）
- deepseek：DeepSeek API（通过 OpenAI SDK + 自定义 base_url）
- anthropic：Anthropic Claude API

任何环节失败（API/超时/JSON 解析/非法动作）自动回退 RuleAgent。
回退时 action.source = "llm_fallback"，reason 记录错误类型。
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field

from poker_cli_ai.engine.rules import ActionType
from poker_cli_ai.players.base import PlayerAgent
from poker_cli_ai.storage.models import PlayerAction, VisibleGameState

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────
# LLM 配置
# ──────────────────────────────────────────────
@dataclass
class LLMConfig:
    """LLM 调用配置。

    Attributes:
        provider: 提供商类型
            - "openai_compatible": OpenAI 原生（gpt-4o 等）
            - "deepseek": DeepSeek（走 OpenAI SDK + 自定义 base_url）
            - "anthropic": Anthropic Claude
        model: 模型名称，如 "gpt-4o", "deepseek-chat", "claude-3-5-sonnet-20241022"
        api_key: API 密钥
        base_url: API 基础 URL（OpenAI/DeepSeek 使用）
        timeout_seconds: 超时时间
        max_retries: 最大重试次数
        temperature: 采样温度
    """

    provider: str = "openai_compatible"
    model: str = "gpt-4o"
    api_key: str = ""
    base_url: str | None = None
    timeout_seconds: float = 20.0
    max_retries: int = 1
    temperature: float = 0.4

    # 预设的 provider 默认 base_url
    PROVIDER_DEFAULTS: dict[str, str] = field(default_factory=lambda: {
        "openai_compatible": "https://api.openai.com/v1",
        "deepseek": "https://api.deepseek.com",
        "anthropic": "https://api.anthropic.com",
    })

    def effective_base_url(self) -> str | None:
        """获取实际使用的 base_url"""
        if self.base_url:
            return self.base_url
        return self.PROVIDER_DEFAULTS.get(self.provider)


# ──────────────────────────────────────────────
# 非法动作异常
# ──────────────────────────────────────────────
class IllegalLLMActionError(Exception):
    """LLM 返回的动作不合法"""
    pass


# ──────────────────────────────────────────────
# System Prompt
# ──────────────────────────────────────────────
SYSTEM_PROMPT = """你是一名参与无限注德州扑克（No-Limit Texas Hold'em）的专业 AI 玩家。
你的目标是在遵守规则的前提下最大化长期期望收益。
你必须严格以 JSON 对象返回决策，格式如下：
{"action": "fold|check|call|bet|raise|all_in", "amount": <int|null>, "reason": "<简短策略说明>"}
规则：
1. action 必须从给定的 legal_actions 中选择。
2. 当 action 为 call 时，amount 必须等于 call_amount。
3. 当 action 为 raise 时，amount 是 raise-to 的目标值，且不小于 min_raise_to。
4. 当 action 为 bet/all_in 时，amount 为此次下注总额。
5. 当 action 为 fold/check 时，amount 为 null。
6. 不要输出除 JSON 以外的任何文字，不要使用 Markdown 代码围栏。"""


# ──────────────────────────────────────────────
# Prompt 构建
# ──────────────────────────────────────────────

def build_user_prompt(vs: VisibleGameState, name: str, persona: str = "") -> str:
    """构建 User Prompt。

    Args:
        vs: 可见游戏状态
        name: 玩家名称
        persona: 风格描述（如 tight-aggressive）

    Returns:
        User Prompt 字符串
    """
    # 其他玩家信息
    opponents = []
    for p in vs.players:
        if p.player_id != vs.viewer_player_id:
            pos = []
            if p.is_dealer:
                pos.append("BTN")
            if p.is_small_blind:
                pos.append("SB")
            if p.is_big_blind:
                pos.append("BB")
            opponents.append(
                f"  - {'/'.join(pos) or '-'} {p.name}: "
                f"筹码={p.chips}, 下注={p.current_bet}, 状态={p.status}"
            )

    # 动作历史（最近 20 条）
    recent_actions = vs.action_history[-20:] if vs.action_history else []
    history_lines = []
    for a in recent_actions:
        amt = f" {a.amount}" if a.amount is not None else ""
        history_lines.append(f"  - {a.player_id}: {a.action}{amt}")

    return f"""【你的身份】
- 玩家名：{name}
- 风格：{persona or 'balanced'}
- 你的筹码：{_get_my_chips(vs)}
- 你当前本轮已投入：{_get_my_bet(vs)}

【牌局信息】
- 手牌编号：{vs.hand_no}
- 当前阶段：{vs.stage}
- 底池：{vs.pot}
- 需要跟注：{vs.call_amount}
- 最小加注至：{vs.min_raise_to or '无'}
- 公共牌：{', '.join(vs.community_cards) or '无'}
- 你的手牌：{', '.join(vs.own_hole_cards)}

【其他玩家】
{chr(10).join(opponents) or '  无'}

【本手动作历史】
{chr(10).join(history_lines) or '  无'}

【合法动作】
{', '.join(vs.legal_actions)}

请输出你的决策 JSON。"""


def _get_my_chips(vs: VisibleGameState) -> int:
    for p in vs.players:
        if p.player_id == vs.viewer_player_id:
            return p.chips
    return 0


def _get_my_bet(vs: VisibleGameState) -> int:
    for p in vs.players:
        if p.player_id == vs.viewer_player_id:
            return p.current_bet
    return 0


# ──────────────────────────────────────────────
# JSON 解析
# ──────────────────────────────────────────────

def parse_json_strict(raw: str) -> dict:
    """宽松解析 LLM 返回的 JSON。

    容错策略：
    1. 剥离 ```json ... ``` 代码围栏
    2. 尝试 json.loads
    3. 失败则用正则匹配第一个 {...}
    4. 必须包含 action 字段

    Args:
        raw: LLM 原始返回文本

    Returns:
        解析后的字典

    Raises:
        json.JSONDecodeError: 无法解析
        KeyError: 缺少 action 字段
    """
    text = raw.strip()

    # 剥离代码围栏
    fence_pattern = r"```(?:json)?\s*([\s\S]*?)```"
    match = re.search(fence_pattern, text)
    if match:
        text = match.group(1).strip()

    # 尝试直接解析
    try:
        data = json.loads(text)
        if isinstance(data, dict) and "action" in data:
            return data
    except json.JSONDecodeError:
        pass

    # 正则匹配第一个 JSON 对象
    obj_pattern = r"\{[^{}]*\}"
    match = re.search(obj_pattern, text)
    if match:
        data = json.loads(match.group())
        if "action" in data:
            return data

    raise json.JSONDecodeError("无法从 LLM 响应中解析 JSON", text, 0)


def validate_action(
    parsed: dict,
    legal_actions: list[str],
    call_amount: int,
    min_raise_to: int | None,
) -> tuple[str, int | None]:
    """校验 LLM 返回的动作是否合法。

    Args:
        parsed: 解析后的 JSON 字典
        legal_actions: 合法动作列表
        call_amount: 需跟注金额
        min_raise_to: 最小加注到金额

    Returns:
        (action, amount) 元组

    Raises:
        IllegalLLMActionError: 动作不合法
    """
    action = parsed.get("action", "").lower().strip()
    amount = parsed.get("amount")

    if action not in legal_actions:
        raise IllegalLLMActionError(
            f"LLM 返回非法动作: {action!r}, 合法: {legal_actions}"
        )

    # 金额校验
    if action == "call":
        amount = call_amount
    elif action == "raise" and min_raise_to is not None:
        if amount is None or amount < min_raise_to:
            amount = min_raise_to
    elif action in ("fold", "check"):
        amount = None

    if amount is not None:
        try:
            amount = int(amount)
        except (TypeError, ValueError):
            amount = None

    return action, amount


def call_anthropic(
    config: LLMConfig,
    system_prompt: str,
    user_prompt: str,
) -> str:
    """调用 Anthropic Claude API。

    Args:
        config: LLM 配置
        system_prompt: 系统提示
        user_prompt: 用户提示

    Returns:
        LLM 原始响应文本
    """
    import anthropic

    client = anthropic.Anthropic(
        api_key=config.api_key,
        base_url=config.effective_base_url(),
        timeout=config.timeout_seconds,
    )

    response = client.messages.create(
        model=config.model,
        max_tokens=256,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
        temperature=config.temperature,
    )

    # Claude 返回 content blocks
    if response.content and len(response.content) > 0:
        return response.content[0].text
    return ""


def call_openai_compatible(
    config: LLMConfig,
    system_prompt: str,
    user_prompt: str,
) -> str:
    """调用 OpenAI Compatible API（含 DeepSeek）。

    Args:
        config: LLM 配置
        system_prompt: 系统提示
        user_prompt: 用户提示

    Returns:
        LLM 原始响应文本
    """
    from openai import OpenAI

    client = OpenAI(
        api_key=config.api_key,
        base_url=config.effective_base_url(),
        timeout=config.timeout_seconds,
    )

    response = client.chat.completions.create(
        model=config.model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=config.temperature,
        max_tokens=256,
    )

    if response.choices and len(response.choices) > 0:
        return response.choices[0].message.content or ""
    return ""


def call_llm(config: LLMConfig, system_prompt: str, user_prompt: str) -> str:
    """统一 LLM 调用入口，根据 provider 路由。

    Args:
        config: LLM 配置
        system_prompt: 系统提示
        user_prompt: 用户提示

    Returns:
        LLM 原始响应文本

    Raises:
        各种 API 异常
    """
    if config.provider in ("openai_compatible", "deepseek"):
        return call_openai_compatible(config, system_prompt, user_prompt)
    elif config.provider == "anthropic":
        return call_anthropic(config, system_prompt, user_prompt)
    else:
        raise ValueError(f"不支持的 provider: {config.provider}")


# ──────────────────────────────────────────────
# LLMAgent
# ──────────────────────────────────────────────

class LLMAgent(PlayerAgent):
    """基于大语言模型的 AI 玩家。

    支持 OpenAI / DeepSeek / Anthropic 三种 provider。
    任何环节失败自动回退到 fallback Agent（通常是 RuleAgent）。

    Attributes:
        llm_config: LLM 调用配置
        fallback: 回退 Agent
        persona: 风格描述
    """

    def __init__(
        self,
        player_id: str,
        name: str,
        llm_config: LLMConfig,
        fallback: PlayerAgent,
        persona: str = "",
    ) -> None:
        super().__init__(player_id, name, agent_type="llm_ai")
        self.llm_config = llm_config
        self.fallback = fallback
        self.persona = persona

    def decide(self, visible_state: VisibleGameState) -> PlayerAction:
        """通过 LLM 做出决策，失败时回退。

        流程：
        1. build_prompt 组装 system + user prompt
        2. call_llm 调用对应 SDK
        3. parse_json_strict 解析 JSON
        4. validate_action 校验是否合法
        5. 任意步骤失败 -> fallback.decide()

        Args:
            visible_state: 当前可见游戏状态

        Returns:
            合法的 PlayerAction
        """
        try:
            # 1. 构建 prompt
            user_prompt = build_user_prompt(
                visible_state, self.name, self.persona
            )

            # 2. 调用 LLM
            raw = ""
            for attempt in range(self.llm_config.max_retries + 1):
                try:
                    raw = call_llm(
                        self.llm_config, SYSTEM_PROMPT, user_prompt
                    )
                    break
                except Exception as e:
                    if attempt == self.llm_config.max_retries:
                        raise
                    logger.warning("LLM 调用重试 %d: %s", attempt + 1, e)

            # 3. 解析 JSON
            parsed = parse_json_strict(raw)

            # 4. 校验动作
            action, amount = validate_action(
                parsed,
                visible_state.legal_actions,
                visible_state.call_amount,
                visible_state.min_raise_to,
            )

            reason = parsed.get("reason", "")
            return PlayerAction(
                player_id=self.player_id,
                action=action,
                amount=amount,
                source="llm_ai",
                reason=reason,
            )

        except Exception as e:
            logger.warning(
                "LLM fallback for %s: %s: %s",
                self.player_id, type(e).__name__, e,
            )
            fb = self.fallback.decide(visible_state)
            # 覆盖 source 和 reason 标记回退
            return PlayerAction(
                player_id=self.player_id,
                action=fb.action,
                amount=fb.amount,
                source="llm_fallback",
                reason=f"llm_error:{type(e).__name__}",
            )
