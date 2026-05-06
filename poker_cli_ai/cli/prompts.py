"""交互输入：账号管理、通用输入校验

使用 rich.console 进行输入输出，所有提示文字使用中文。
输入校验失败时重试，不崩溃。
"""

from __future__ import annotations

from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from poker_cli_ai.storage.account_store import AccountStore
from poker_cli_ai.storage.models import Account

console = Console()


# ──────────────────────────────────────────────
# 通用输入工具
# ──────────────────────────────────────────────


def prompt_str(
    prompt_text: str,
    min_len: int = 1,
    max_len: int = 32,
) -> str:
    """通用字符串输入，支持长度校验

    Args:
        prompt_text: 提示文字
        min_len: 最小长度，默认 1
        max_len: 最大长度，默认 32

    Returns:
        校验通过的字符串
    """
    while True:
        value = console.input(prompt_text).strip()
        if len(value) < min_len:
            console.print(
                f"[red]输入太短，至少需要 {min_len} 个字符[/red]"
            )
            continue
        if len(value) > max_len:
            console.print(
                f"[red]输入太长，最多允许 {max_len} 个字符[/red]"
            )
            continue
        return value



def prompt_int(
    prompt_text: str,
    default: int | None = None,
    min_val: int | None = None,
    max_val: int | None = None,
) -> int:
    """通用整数输入，支持默认值和范围校验

    Args:
        prompt_text: 提示文字
        default: 默认值，用户直接回车时使用
        min_val: 最小值（含），None 表示不限
        max_val: 最大值（含），None 表示不限

    Returns:
        校验通过的整数
    """
    while True:
        raw = console.input(prompt_text).strip()
        # 空输入使用默认值
        if raw == "" and default is not None:
            return default
        # 尝试解析整数
        try:
            value = int(raw)
        except ValueError:
            console.print("[red]请输入有效的整数[/red]")
            continue
        # 范围校验
        if min_val is not None and value < min_val:
            console.print(f"[red]数值不能小于 {min_val}[/red]")
            continue
        if max_val is not None and value > max_val:
            console.print(f"[red]数值不能大于 {max_val}[/red]")
            continue
        return value



# ──────────────────────────────────────────────
# 账号相关交互
# ──────────────────────────────────────────────


def prompt_create_account(store: AccountStore) -> Account:
    """交互式创建账号

    流程：
    1. 提示输入名称（1-32 字符）
    2. 提示输入初始余额（默认 10000，最小 0）
    3. 调用 store.create_account 创建账号
    4. 显示创建结果

    Args:
        store: AccountStore 实例

    Returns:
        新创建的 Account 对象
    """
    console.print("\n[bold cyan]── 创建新账号 ──[/bold cyan]")

    # 输入名称
    name = prompt_str("请输入账号名称（1-32 字符）: ", min_len=1, max_len=32)

    # 输入初始余额
    balance = prompt_int(
        "请输入初始余额（默认 10000）: ",
        default=10000,
        min_val=0,
    )

    # 创建账号
    account = store.create_account(name, balance)

    # 显示结果
    console.print(
        Panel(
            f"账号 ID: {account.account_id}\n"
            f"名称: {account.name}\n"
            f"余额: {account.balance:,}",
            title="[green]✓ 账号创建成功[/green]",
            border_style="green",
        )
    )

    return account



def prompt_select_account(store: AccountStore) -> Account | None:
    """交互式选择账号

    流程：
    1. 列出所有账号（编号 + 名称 + 余额）
    2. 提示输入编号选择
    3. 返回选中的 Account，输入 0 或无账号时返回 None

    Args:
        store: AccountStore 实例

    Returns:
        选中的 Account 对象，取消返回 None
    """
    accounts = store.list_accounts()

    if not accounts:
        console.print("[yellow]暂无账号，请先创建一个账号[/yellow]")
        return None

    # 构建账号列表表格
    table = Table(title="账号列表", show_header=True, header_style="bold cyan")
    table.add_column("编号", style="dim", width=6, justify="right")
    table.add_column("名称", min_width=10)
    table.add_column("余额", justify="right", min_width=10)
    table.add_column("账号 ID", style="dim")

    for idx, acc in enumerate(accounts, start=1):
        table.add_row(
            str(idx),
            acc.name,
            f"{acc.balance:,}",
            acc.account_id,
        )

    console.print(table)

    # 选择账号
    choice = prompt_int(
        f"请输入编号选择账号（1-{len(accounts)}，0 取消）: ",
        min_val=0,
        max_val=len(accounts),
    )

    if choice == 0:
        console.print("[dim]已取消选择[/dim]")
        return None

    selected = accounts[choice - 1]
    console.print(f"[green]已选择账号: {selected.name}[/green]")
    return selected



def _display_all_accounts(store: AccountStore) -> None:
    """显示所有账号信息（内部辅助函数）

    Args:
        store: AccountStore 实例
    """
    accounts = store.list_accounts()

    if not accounts:
        console.print("[yellow]暂无账号[/yellow]")
        return

    table = Table(title="所有账号", show_header=True, header_style="bold cyan")
    table.add_column("编号", style="dim", width=6, justify="right")
    table.add_column("名称", min_width=10)
    table.add_column("余额", justify="right", min_width=10)
    table.add_column("账号 ID", style="dim")
    table.add_column("创建时间", style="dim")

    for idx, acc in enumerate(accounts, start=1):
        table.add_row(
            str(idx),
            acc.name,
            f"{acc.balance:,}",
            acc.account_id,
            acc.created_at,
        )

    console.print(table)
    console.print(f"[dim]共 {len(accounts)} 个账号[/dim]")


def prompt_manage_accounts(store: AccountStore) -> None:
    """账号管理菜单

    循环显示菜单，支持以下操作：
    1. 创建新账号
    2. 查看所有账号
    3. 返回主菜单

    Args:
        store: AccountStore 实例
    """
    while True:
        console.print("\n[bold cyan]── 账号管理 ──[/bold cyan]")
        console.print("  [1] 创建新账号")
        console.print("  [2] 查看所有账号")
        console.print("  [3] 返回主菜单")

        choice = prompt_int("请选择操作: ", min_val=1, max_val=3)

        if choice == 1:
            prompt_create_account(store)
        elif choice == 2:
            _display_all_accounts(store)
        elif choice == 3:
            console.print("[dim]返回主菜单[/dim]")
            break


def prompt_ready(
    hand_no: int,
    remaining_hands: int,
    chip_summary: dict[str, int],
    console_obj: Console | None = None,
) -> bool:
    """局间准备确认。返回 True 继续，False 退出。"""
    c = console_obj or console
    c.print()
    max_chips = max(chip_summary.values()) if chip_summary else 1
    for name, chips in chip_summary.items():
        bar_len = int(chips / max_chips * 10)
        bar = "█" * bar_len + "░" * (10 - bar_len)
        c.print(f"  {name:<12} [{bar}] {chips:,}")
    c.print(f"\n  还剩 [bold]{remaining_hands}[/bold] 手牌\n")
    while True:
        raw = c.input("  按 [Enter] 开始下一手，或输入 [q] 退出：").strip().lower()
        if raw in ("", "y", "yes"):
            return True
        if raw in ("q", "quit", "exit"):
            return False
        c.print("  [dim]请按 Enter 继续或输入 q 退出[/dim]")
