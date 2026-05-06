"""AI 思考动画显示器"""

from __future__ import annotations

import time

from rich.console import Console


class ThinkingDisplay:
    """AI 思考动画，作为上下文管理器使用。"""

    def __init__(self, player_name: str, agent_type: str, console: Console,
                 min_delay: float = 0.8) -> None:
        self.player_name = player_name
        self.agent_type = agent_type
        self.console = console
        self.min_delay = min_delay
        self._start: float = 0.0

    def __enter__(self):
        self._start = time.time()
        label = "🤔 思考中" if self.agent_type == "llm_ai" else "💭 计算中"
        self.console.print(
            f"  [dim]{self.player_name}[/dim] [yellow]{label}...[/yellow]",
            end="\r",
        )
        return self

    def __exit__(self, *args):
        elapsed = time.time() - self._start
        remaining = self.min_delay - elapsed
        if remaining > 0:
            time.sleep(remaining)
        self.console.print(" " * 60, end="\r")

    def show_decision(self, action: str, amount: int | None = None,
                      reason: str = "") -> None:
        """展示决策结果。"""
        amount_str = f" {amount}" if amount is not None else ""
        reason_str = f"  [dim italic]({reason[:40]})[/dim italic]" if reason else ""
        self.console.print(
            f"  [bold cyan]{self.player_name}[/bold cyan]: "
            f"[bold green]{action.upper()}{amount_str}[/bold green]{reason_str}"
        )
