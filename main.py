"""德州扑克 CLI AI 产品 - 主入口

提供 argparse 子命令路由和交互式主菜单。
子命令：new / history / resume / replay
无子命令时显示交互式主菜单循环。
"""

import argparse

from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel

from poker_cli_ai.cli.commands import (
    cmd_new,
    cmd_history,
    cmd_resume,
    cmd_replay,
    cmd_accounts,
)

# 全局 Console 实例
console = Console()


# ---------------------------------------------------------------------------
# 主菜单
# ---------------------------------------------------------------------------

MENU_TEXT = """\
🃏 CLI Texas Hold'em

1. 开始新牌局
2. 继续未完成
3. 历史牌局
4. 回放牌局
5. 账号管理
6. 退出
"""


def show_menu() -> None:
    """显示交互式主菜单并循环处理用户选择"""
    while True:
        console.print()
        console.print(Panel(MENU_TEXT.strip(), title="主菜单", border_style="bright_blue"))
        choice = console.input("[bold green]请选择：[/bold green]").strip()

        if choice == "1":
            cmd_new()
        elif choice == "2":
            cmd_resume()
        elif choice == "3":
            cmd_history()
        elif choice == "4":
            # 回放需要输入 game_id
            game_id = console.input("[bold green]请输入牌局 ID：[/bold green]").strip()
            if game_id:
                cmd_replay(game_id)
            else:
                console.print("[red]牌局 ID 不能为空[/red]")
        elif choice == "5":
            cmd_accounts()
        elif choice == "6":
            console.print("[bold yellow]👋 再见！[/bold yellow]")
            break
        else:
            console.print("[red]无效选择，请输入 1-6[/red]")


# ---------------------------------------------------------------------------
# argparse 定义与主函数
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    """构建命令行参数解析器

    Returns:
        配置好子命令的 ArgumentParser 实例
    """
    parser = argparse.ArgumentParser(
        prog="poker",
        description="🃏 CLI Texas Hold'em - 德州扑克 CLI AI 产品",
    )

    subparsers = parser.add_subparsers(dest="command")

    # new - 交互式新建牌局
    subparsers.add_parser("new", help="交互式新建牌局")

    # history - 列出历史牌局
    subparsers.add_parser("history", help="列出历史牌局")

    # resume - 选择一个未结束的牌局继续
    subparsers.add_parser("resume", help="选择一个未结束的牌局继续")

    # replay - 回放指定牌局
    replay_parser = subparsers.add_parser("replay", help="回放指定牌局")
    replay_parser.add_argument(
        "--game-id",
        required=True,
        help="要回放的牌局 ID",
    )

    return parser


def main() -> None:
    """程序主入口

    1. 加载 .env 环境变量
    2. 解析命令行参数
    3. 根据子命令路由到对应功能，无子命令时显示主菜单
    """
    # 加载 .env 文件中的环境变量（如 LLM API Key 等）
    load_dotenv()

    parser = build_parser()
    args = parser.parse_args()

    # 根据子命令路由
    if args.command == "new":
        cmd_new()
    elif args.command == "history":
        cmd_history()
    elif args.command == "resume":
        cmd_resume()
    elif args.command == "replay":
        cmd_replay(args.game_id)
    else:
        # 无子命令 → 显示交互式主菜单
        show_menu()


if __name__ == "__main__":
    main()
