"""CLI 渲染器：基于 rich 的牌桌渲染

使用 rich.table.Table / rich.panel.Panel / rich.text.Text 实现：
- 公共牌区（ASCII 牌面，花色着色）
- 玩家列表区（座位、名称、筹码、状态）
- 手牌区
- 摊牌结果
- 游戏结束总结

颜色规则：
- ♠/♣ 黑色花色：bright_white
- ♥/♦ 红色花色：red1
- 本家：bold cyan
- 已 fold：dim
- all_in：bold yellow
"""

from __future__ import annotations

from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from poker_cli_ai.engine.card import Card, Suit, SUIT_SYMBOLS, RANK_NAMES
from poker_cli_ai.storage.models import HandRecord


# 花色颜色映射
SUIT_COLORS: dict[str, str] = {
    "S": "bold bright_white",   # ♠
    "H": "bold bright_red",     # ♥
    "D": "bold bright_red",     # ♦
    "C": "bold bright_white",   # ♣
}


def _card_color(suit_char: str) -> str:
    """获取花色对应的 rich 颜色"""
    return SUIT_COLORS.get(suit_char.upper(), "white")


def render_card_text(card_code: str) -> Text:
    """将牌编码渲染为带颜色的 rich Text。

    Args:
        card_code: 牌编码，如 "AS", "10H"

    Returns:
        带花色颜色的 Text 对象
    """
    suit_char = card_code[-1].upper()
    rank_str = card_code[:-1]
    symbol = {"S": "♠", "H": "♥", "D": "♦", "C": "♣"}.get(suit_char, "?")
    color = _card_color(suit_char)
    return Text(f"{rank_str}{symbol}", style=color)


def render_ascii_card(card_code: str) -> list[str]:
    """生成单张牌的 ASCII 艺术字（5 行）。

    Args:
        card_code: 牌编码，如 "AS", "10H"

    Returns:
        5 行字符串列表
    """
    suit_char = card_code[-1].upper()
    rank_str = card_code[:-1]
    symbol = {"S": "♠", "H": "♥", "D": "♦", "C": "♣"}.get(suit_char, "?")

    # 左上角和右下角的标签
    top_left = f"{rank_str}{symbol}".ljust(3)
    bot_right = f"{symbol}{rank_str}".rjust(3)

    return [
        "┌───────┐",
        f"│ {top_left}   │",
        "│       │",
        f"│   {bot_right} │",
        "└───────┘",
    ]


def render_cards_row(card_codes: list[str]) -> str:
    """将多张牌横向排列为 ASCII 字符串。

    Args:
        card_codes: 牌编码列表

    Returns:
        多行字符串，牌横向排列
    """
    if not card_codes:
        return "  （无）"

    card_arts = [render_ascii_card(code) for code in card_codes]
    lines = []
    for row_idx in range(5):
        line = "  ".join(art[row_idx] for art in card_arts)
        lines.append(line)
    return "\n".join(lines)


def _stage_label(stage) -> str:
    """将 Stage 枚举或字符串统一转为可读标签。"""
    if hasattr(stage, "value"):
        return stage.value
    return str(stage)


class Renderer:
    """CLI 渲染器，负责牌桌状态的终端展示。

    所有渲染方法都是纯函数式的（输入快照，输出到 console），
    便于测试和复用。
    """

    def __init__(self, console: Console | None = None) -> None:
        self.console = console or Console()
        self._live: Live | None = None

    def start_live(self) -> None:
        """手牌开始时启动 Live 上下文，后续 render_table 原地刷新。"""
        if self.console.width < 80:
            return  # 终端宽度不足时降级
        self._live = Live(console=self.console, refresh_per_second=4, screen=False)
        self._live.start()

    def stop_live(self) -> None:
        """手牌结束时停止 Live 上下文。"""
        if self._live:
            self._live.stop()
            self._live = None

    def render_table(self, snapshot: dict) -> None:
        """渲染牌桌状态。

        Args:
            snapshot: 包含 hand_no, stage, pot, community_cards, players 的字典
        """
        hand_no = snapshot.get("hand_no", 0)
        stage = snapshot.get("stage", "")
        pot = snapshot.get("pot", 0)
        community = snapshot.get("community_cards", [])
        players = snapshot.get("players", [])

        # 标题栏
        title = f"Hand #{hand_no} | Pot: {pot:,} | Stage: {_stage_label(stage)}"

        # 公共牌
        if community:
            comm_text = Text("  ")
            for code in community:
                comm_text.append_text(render_card_text(code))
                comm_text.append("  ")
            comm_panel = Panel(comm_text, title="公共牌", border_style="cyan")
        else:
            comm_panel = Panel("  （未发牌）", title="公共牌", border_style="dim")

        # 玩家列表
        table = Table(show_header=True, header_style="bold cyan", expand=True)
        table.add_column("位置", width=5)
        table.add_column("名称", min_width=10)
        table.add_column("筹码", justify="right", min_width=8)
        table.add_column("下注", justify="right", min_width=8)
        table.add_column("状态", min_width=8)

        for p in players:
            # 位置标记
            pos_parts = []
            if p.get("is_dealer"):
                pos_parts.append("BTN")
            if p.get("is_small_blind"):
                pos_parts.append("SB")
            if p.get("is_big_blind"):
                pos_parts.append("BB")
            pos = "/".join(pos_parts) if pos_parts else ""

            # 状态样式
            status = p.get("status", "active")
            name = p.get("name", "")
            if status == "folded":
                style = "dim grey50"
            elif status == "all_in":
                style = "bold bright_yellow"
            else:
                style = "bold bright_cyan"

            table.add_row(
                pos,
                Text(name, style=style),
                f"{p.get('chips', 0):,}",
                f"{p.get('current_bet', 0):,}",
                status.upper(),
                style=style,
            )

        if self._live:
            from rich.rule import Rule
            renderable = Group(
                Rule(f"[bold bright_blue]{title}[/bold bright_blue]"),
                comm_panel,
                table,
            )
            self._live.update(renderable)
        else:
            self.console.print()
            self.console.rule(f"[bold bright_blue]{title}[/bold bright_blue]")
            self.console.print(comm_panel)
            self.console.print(table)

    def render_own_hand(self, player_id: str, hole_cards: list[str]) -> None:
        """渲染本家手牌。

        Args:
            player_id: 玩家 ID
            hole_cards: 底牌编码列表
        """
        if not hole_cards:
            return
        hand_text = Text("  ")
        for code in hole_cards:
            hand_text.append_text(render_card_text(code))
            hand_text.append("  ")
        self.console.print(
            Panel(hand_text, title="[bold cyan]你的手牌[/bold cyan]", border_style="cyan")
        )

    def render_legal_actions(
        self,
        legal: list[str],
        call_amount: int,
        min_raise_to: int | None,
        your_chips: int,
    ) -> None:
        """渲染合法动作提示。

        Args:
            legal: 合法动作列表
            call_amount: 需跟注金额
            min_raise_to: 最小加注到金额
            your_chips: 当前筹码
        """
        self.console.print()
        self.console.print("[bold green]你的回合[/bold green]")
        self.console.print(f"  需跟注：{call_amount:,}")
        self.console.print(f"  你的筹码：{your_chips:,}")
        self.console.print()
        self.console.print("[bold]可选动作：[/bold]")
        for i, action in enumerate(legal, 1):
            extra = ""
            if action == "call":
                extra = f" {call_amount:,}"
            elif action == "raise" and min_raise_to:
                extra = f"（最小加注至 {min_raise_to:,}）"
            self.console.print(f"  [{i}] {action}{extra}")

    def render_hand_result(self, record: HandRecord) -> None:
        """渲染一手牌的结果。

        Args:
            record: HandRecord 对象
        """
        self.console.print()
        self.console.rule("[bold bright_green]手牌结束[/bold bright_green]")

        # 公共牌
        if record.community_cards:
            comm_text = Text("  ")
            for code in record.community_cards:
                comm_text.append_text(render_card_text(code))
                comm_text.append("  ")
            self.console.print(Panel(comm_text, title="最终公共牌", border_style="green"))

        # 摊牌信息
        if record.showdown:
            self.console.print("[bold]摊牌：[/bold]")
            for entry in record.showdown:
                cards_text = Text("  ")
                for code in entry.hole_cards:
                    cards_text.append_text(render_card_text(code))
                    cards_text.append(" ")
                display_name = entry.name if entry.name else entry.player_id
                self.console.print(
                    f"  {display_name}: ", end=""
                )
                self.console.print(cards_text, end="")
                self.console.print(f"  [{entry.hand_category}]")

        # 赢家
        if record.winners:
            self.console.print()
            for w in record.winners:
                self.console.print(
                    f"  🏆 [bold yellow]{w.player_id}[/bold yellow] "
                    f"赢得 [bold green]{w.amount:,}[/bold green] 筹码"
                )

        # 筹码变化
        self.console.print()
        self.console.print("[bold]筹码状况：[/bold]")
        for pid, chips in record.chip_result.items():
            self.console.print(f"  {pid}: {chips:,}")

    def render_game_over(self, final_result: dict) -> None:
        """渲染游戏结束总结。

        Args:
            final_result: 最终结果字典
        """
        self.console.print()
        self.console.rule("[bold bright_red]🃏 游戏结束[/bold bright_red]")

        players = final_result.get("players", [])
        if players:
            # 按筹码降序排列
            sorted_players = sorted(players, key=lambda p: p.get("chips", 0), reverse=True)
            table = Table(title="最终排名", show_header=True, header_style="bold")
            table.add_column("排名", width=5, justify="center")
            table.add_column("名称", min_width=10)
            table.add_column("最终筹码", justify="right")

            for i, p in enumerate(sorted_players, 1):
                medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(i, f" {i}")
                table.add_row(
                    str(medal),
                    p.get("name", ""),
                    f"{p.get('chips', 0):,}",
                )
            self.console.print(table)

        total_hands = final_result.get("total_hands", 0)
        self.console.print(f"\n  共进行 {total_hands} 手牌")
        self.console.print("  [bold yellow]感谢游玩！👋[/bold yellow]\n")
