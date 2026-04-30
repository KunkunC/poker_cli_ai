"""LLM 回退测试：Mock API 超时/空响应/非法 JSON/非法 action，验证全部回退成功（P-11）"""

from __future__ import annotations

import sys
sys.path.insert(0, "poker")

import json
from unittest.mock import patch, MagicMock

import pytest
from poker_cli_ai.players.llm_ai import (
    LLMAgent, LLMConfig, parse_json_strict, validate_action,
    IllegalLLMActionError, build_user_prompt,
)
from poker_cli_ai.players.rule_ai import RuleAgent
from poker_cli_ai.storage.models import (
    PlayerAction, PlayerPublicView, VisibleGameState,
)


# ──────────────────────────────────────────────
# 测试用 VisibleGameState
# ──────────────────────────────────────────────
def make_vs(player_id: str = "p0") -> VisibleGameState:
    """创建测试用可见游戏状态"""
    return VisibleGameState(
        viewer_player_id=player_id,
        stage="flop",
        pot=100,
        call_amount=20,
        min_raise_to=40,
        community_cards=["AS", "KH", "7D"],
        own_hole_cards=["QS", "QH"],
        players=[
            PlayerPublicView(
                player_id="p0", name="LLM_Bot", agent_type="llm_ai",
                chips=980, current_bet=0, status="active",
            ),
            PlayerPublicView(
                player_id="p1", name="Rule_Bot", agent_type="rule_ai",
                chips=960, current_bet=20, status="active",
            ),
        ],
        legal_actions=["fold", "call", "raise", "all_in"],
        action_history=[],
        hand_no=1,
        big_blind=10,
    )


def make_llm_agent() -> tuple[LLMAgent, RuleAgent]:
    """创建 LLMAgent + RuleAgent fallback"""
    fallback = RuleAgent("p0", "Fallback_Bot")
    config = LLMConfig(
        provider="openai_compatible",
        model="test-model",
        api_key="sk-test",
        base_url="https://api.test.com",
        max_retries=0,
    )
    agent = LLMAgent("p0", "LLM_Bot", config, fallback)
    return agent, fallback


# ──────────────────────────────────────────────
# parse_json_strict 测试
# ──────────────────────────────────────────────
class TestParseJsonStrict:
    """JSON 解析容错测试"""

    def test_normal_json(self):
        raw = '{"action": "call", "amount": 20, "reason": "good odds"}'
        result = parse_json_strict(raw)
        assert result["action"] == "call"
        assert result["amount"] == 20

    def test_json_with_code_fence(self):
        raw = '```json\n{"action": "fold"}\n```'
        result = parse_json_strict(raw)
        assert result["action"] == "fold"

    def test_json_with_extra_text(self):
        raw = 'I think I should call.\n{"action": "call", "amount": 20}'
        result = parse_json_strict(raw)
        assert result["action"] == "call"

    def test_empty_string_raises(self):
        with pytest.raises(json.JSONDecodeError):
            parse_json_strict("")

    def test_no_action_field_raises(self):
        with pytest.raises((json.JSONDecodeError, KeyError)):
            parse_json_strict('{"move": "call"}')

    def test_invalid_json_raises(self):
        with pytest.raises(json.JSONDecodeError):
            parse_json_strict("not json at all")

    def test_missing_amount_ok(self):
        raw = '{"action": "check"}'
        result = parse_json_strict(raw)
        assert result["action"] == "check"
        assert "amount" not in result or result.get("amount") is None


# ──────────────────────────────────────────────
# validate_action 测试
# ──────────────────────────────────────────────
class TestValidateAction:
    """动作校验测试"""

    def test_valid_call(self):
        a, amt = validate_action(
            {"action": "call", "amount": 20},
            ["fold", "call", "raise"], 20, 40,
        )
        assert a == "call" and amt == 20

    def test_valid_fold(self):
        a, amt = validate_action(
            {"action": "fold"},
            ["fold", "call"], 20, None,
        )
        assert a == "fold" and amt is None

    def test_raise_below_min_corrected(self):
        """raise 金额低于 min_raise_to 时自动修正"""
        a, amt = validate_action(
            {"action": "raise", "amount": 30},
            ["fold", "call", "raise"], 20, 40,
        )
        assert a == "raise" and amt == 40

    def test_illegal_action_raises(self):
        with pytest.raises(IllegalLLMActionError):
            validate_action(
                {"action": "check"},
                ["fold", "call"], 20, None,
            )


# ──────────────────────────────────────────────
# LLMAgent fallback 测试（P-11）
# ──────────────────────────────────────────────
class TestLLMFallback:
    """P-11: LLM 异常时返回合法动作且 source=='llm_fallback'"""

    @patch("poker_cli_ai.players.llm_ai.call_llm")
    def test_api_timeout_fallback(self, mock_call):
        """API 超时 -> 回退 RuleAgent"""
        mock_call.side_effect = TimeoutError("Connection timed out")
        agent, _ = make_llm_agent()
        vs = make_vs()
        action = agent.decide(vs)
        assert action.source == "llm_fallback"
        assert action.action in vs.legal_actions
        assert "TimeoutError" in action.reason

    @patch("poker_cli_ai.players.llm_ai.call_llm")
    def test_empty_response_fallback(self, mock_call):
        """空响应 -> 回退"""
        mock_call.return_value = ""
        agent, _ = make_llm_agent()
        vs = make_vs()
        action = agent.decide(vs)
        assert action.source == "llm_fallback"
        assert action.action in vs.legal_actions

    @patch("poker_cli_ai.players.llm_ai.call_llm")
    def test_invalid_json_fallback(self, mock_call):
        """非法 JSON -> 回退"""
        mock_call.return_value = "I think fold is best here"
        agent, _ = make_llm_agent()
        vs = make_vs()
        action = agent.decide(vs)
        assert action.source == "llm_fallback"
        assert action.action in vs.legal_actions

    @patch("poker_cli_ai.players.llm_ai.call_llm")
    def test_illegal_action_fallback(self, mock_call):
        """LLM 返回非法动作 -> 回退"""
        mock_call.return_value = '{"action": "check", "amount": null}'
        agent, _ = make_llm_agent()
        vs = make_vs()  # legal_actions 不含 check
        action = agent.decide(vs)
        assert action.source == "llm_fallback"
        assert action.action in vs.legal_actions

    @patch("poker_cli_ai.players.llm_ai.call_llm")
    def test_connection_error_fallback(self, mock_call):
        """连接错误 -> 回退"""
        mock_call.side_effect = ConnectionError("Network unreachable")
        agent, _ = make_llm_agent()
        vs = make_vs()
        action = agent.decide(vs)
        assert action.source == "llm_fallback"
        assert "ConnectionError" in action.reason

    @patch("poker_cli_ai.players.llm_ai.call_llm")
    def test_successful_llm_call(self, mock_call):
        """LLM 正常返回 -> 不回退"""
        mock_call.return_value = '{"action": "call", "amount": 20, "reason": "good pot odds"}'
        agent, _ = make_llm_agent()
        vs = make_vs()
        action = agent.decide(vs)
        assert action.source == "llm_ai"
        assert action.action == "call"
        assert action.amount == 20
        assert action.reason == "good pot odds"

    @patch("poker_cli_ai.players.llm_ai.call_llm")
    def test_llm_raise_with_reason(self, mock_call):
        """LLM 返回 raise + reason"""
        mock_call.return_value = '{"action": "raise", "amount": 60, "reason": "strong hand"}'
        agent, _ = make_llm_agent()
        vs = make_vs()
        action = agent.decide(vs)
        assert action.source == "llm_ai"
        assert action.action == "raise"
        assert action.amount == 60
        assert action.reason == "strong hand"


# ──────────────────────────────────────────────
# build_user_prompt 测试
# ──────────────────────────────────────────────
class TestBuildPrompt:
    """Prompt 构建测试"""

    def test_prompt_contains_key_info(self):
        vs = make_vs()
        prompt = build_user_prompt(vs, "TestBot", "aggressive")
        assert "TestBot" in prompt
        assert "aggressive" in prompt
        assert "flop" in prompt
        assert "QS" in prompt
        assert "AS" in prompt
        assert "fold" in prompt

    def test_prompt_no_crash_empty_history(self):
        vs = make_vs()
        vs.action_history = []
        prompt = build_user_prompt(vs, "Bot", "")
        assert "Bot" in prompt


# ──────────────────────────────────────────────
# DeepSeek provider 配置测试
# ──────────────────────────────────────────────
class TestDeepSeekConfig:
    """DeepSeek provider 配置验证"""

    def test_deepseek_base_url(self):
        cfg = LLMConfig(provider="deepseek", model="deepseek-chat", api_key="sk-test")
        assert cfg.effective_base_url() == "https://api.deepseek.com"

    def test_deepseek_custom_base_url(self):
        cfg = LLMConfig(
            provider="deepseek", model="deepseek-chat",
            api_key="sk-test", base_url="https://custom.deepseek.com/v1",
        )
        assert cfg.effective_base_url() == "https://custom.deepseek.com/v1"

    def test_openai_base_url(self):
        cfg = LLMConfig(provider="openai_compatible", model="gpt-4o", api_key="sk-test")
        assert cfg.effective_base_url() == "https://api.openai.com/v1"

    def test_anthropic_base_url(self):
        cfg = LLMConfig(provider="anthropic", model="claude-3-5-sonnet", api_key="sk-test")
        assert cfg.effective_base_url() == "https://api.anthropic.com"
