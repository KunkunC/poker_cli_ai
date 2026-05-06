"""CLI 子命令实现：new / history / resume / replay / accounts

提供完整的牌局生命周期管理：
- cmd_new: 交互式新建牌局并执行
- cmd_history: 列出历史牌局
- cmd_resume: 恢复未完成牌局
- cmd_replay: 回放已完成牌局
- cmd_accounts: 账号管理入口
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

from rich.console import Console
from rich.table import Table

from poker_cli_ai.cli.prompts import (
    prompt_create_account,
    prompt_select_account,
    prompt_manage_accounts,
    prompt_int,
    prompt_str,
    prompt_ready,
)
from poker_cli_ai.cli.renderer import Renderer
from poker_cli_ai.engine.deck import Deck
from poker_cli_ai.engine.game_state import HandEngine, PlayerInternal
from poker_cli_ai.engine.rules import PlayerStatus
from poker_cli_ai.players.human import HumanAgent
from poker_cli_ai.players.rule_ai import RuleAgent
from poker_cli_ai.players.llm_ai import LLMAgent, LLMConfig
from poker_cli_ai.storage.account_store import AccountStore
from poker_cli_ai.storage.save_manager import SaveManager
from poker_cli_ai.storage.models import GameConfig

console = Console()


# ──────────────────────────────────────────────
# 辅助函数
# ──────────────────────────────────────────────

def _detect_llm_api_key() -> tuple[str, str, str, str] | None:
    """检测环境变量中的 LLM API Key。

    按优先级检查：OPENAI_API_KEY > DEEPSEEK_API_KEY > ANTHROPIC_API_KEY。

    Returns:
        (provider, model, api_key, base_url) 元组，未找到返回 None
    """
    # OpenAI
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if key:
        return ("openai_compatible", "gpt-4o", key, "https://api.openai.com/v1")

    # DeepSeek
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if key:
        return ("deepseek", "deepseek-chat", key, "https://api.deepseek.com")

    # Anthropic
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if key:
        return ("anthropic", "claude-3-5-sonnet-20241022", key, "")

    return None


def _build_players_and_agents(
    config: GameConfig,
    account_id: str | None,
    account_name: str | None,
    renderer: Renderer,
    llm_info: tuple[str, str, str, str] | None,
    personas: list[str] | None = None,
) -> tuple[list[PlayerInternal], dict]:
    """根据 GameConfig 创建 PlayerInternal 列表和 Agent 字典。

    Args:
        config: 牌局配置
        account_id: 人类玩家账号 ID（无人类时为 None）
        account_name: 人类玩家名称
        renderer: 渲染器
        llm_info: LLM 配置元组 (provider, model, api_key, base_url)
        personas: LLM AI 风格列表（按顺序对应每个 LLM AI）

    Returns:
        (players, agents) 元组
    """
    players: list[PlayerInternal] = []
    agents: dict[str, object] = {}
    idx = 0

    # 人类玩家
    if config.human_count > 0:
        pid = account_id or f"human_{idx}"
        name = account_name or "你"
        players.append(PlayerInternal(
            player_id=pid,
            name=name,
            agent_type="human",
            chips=config.initial_chips,
        ))
        agents[pid] = HumanAgent(player_id=pid, name=name, renderer=renderer, account_id=account_id)
        idx += 1

    # LLM AI 玩家
    llm_names = ["Alice", "Bob", "Charlie", "Diana", "Eve", "Frank", "Grace", "Hank"]
    _personas = personas or []
    for i in range(config.llm_ai_count):
        pid = f"llm_{idx}"
        name = llm_names[i % len(llm_names)] + f"(LLM)"
        persona = _personas[i] if i < len(_personas) else ""
        players.append(PlayerInternal(
            player_id=pid,
            name=name,
            agent_type="llm_ai",
            chips=config.initial_chips,
        ))
        # 创建 LLM Agent（带 Rule AI 回退）
        fallback = RuleAgent(player_id=pid, name=name, difficulty="normal")
        if llm_info:
            provider, model, api_key, base_url = llm_info
            llm_config = LLMConfig(
                provider=provider,
                model=model,
                api_key=api_key,
                base_url=base_url or None,
            )
            agents[pid] = LLMAgent(
                player_id=pid,
                name=name,
                llm_config=llm_config,
                fallback=fallback,
                persona=persona,
            )
        else:
            # 无 API Key，降级为 Rule AI
            agents[pid] = fallback
        idx += 1

    # Rule AI 玩家
    rule_names = ["Rex", "Roxy", "Ringo", "Ruby", "Ralph", "Rita", "Roy", "Rosa"]
    for i in range(config.rule_ai_count):
        pid = f"rule_{idx}"
        name = rule_names[i % len(rule_names)] + f"(AI)"
        players.append(PlayerInternal(
            player_id=pid,
            name=name,
            agent_type="rule_ai",
            chips=config.initial_chips,
        ))
        agents[pid] = RuleAgent(player_id=pid, name=name, difficulty="normal")
        idx += 1

    return players, agents



def _count_active_players(players: list[PlayerInternal]) -> int:
    """统计有筹码的玩家数量"""
    return sum(1 for p in players if p.chips > 0)


def _build_state_snapshot(
    players: list[PlayerInternal],
    hand_no: int,
    dealer_index: int,
    config: GameConfig,
) -> dict:
    """构建用于 snapshot_state 的状态字典。

    Args:
        players: 玩家列表
        hand_no: 当前手牌编号
        dealer_index: 庄家索引
        config: 牌局配置

    Returns:
        状态字典
    """
    return {
        "hand_no": hand_no,
        "dealer_index": dealer_index,
        "players": [
            {
                "player_id": p.player_id,
                "name": p.name,
                "agent_type": p.agent_type,
                "chips": p.chips,
                "status": p.status,
            }
            for p in players
        ],
    }


def _run_game_loop(
    config: GameConfig,
    players: list[PlayerInternal],
    agents: dict,
    save_manager: SaveManager,
    renderer: Renderer,
    account_store: AccountStore,
    human_account_id: str | None,
    start_hand: int = 1,
    dealer_index: int = 0,
    thinking_config=None,
) -> None:
    """执行牌局主循环。

    从 start_hand 开始，循环执行 play_hand 直到：
    - 达到 max_hands
    - 仅剩一人有筹码

    每手结束后保存记录和快照。

    Args:
        config: 牌局配置
        players: 玩家列表
        agents: Agent 字典
        save_manager: 存档管理器
        renderer: 渲染器
        account_store: 账号存储
        human_account_id: 人类玩家账号 ID
        start_hand: 起始手牌编号
        dealer_index: 起始庄家索引
    """
    current_dealer = dealer_index
    last_hand_no = start_hand - 1  # 记录最后完成的手牌编号
    _prev_chips = {p.player_id: p.chips for p in players}

    for hand_no in range(start_hand, config.max_hands + 1):
        # 检查是否仅剩一人有筹码
        active_count = _count_active_players(players)
        if active_count <= 1:
            console.print("[bold yellow]仅剩一名玩家有筹码，牌局结束！[/bold yellow]")
            break

        console.print(f"\n[bold bright_blue]═══ 第 {hand_no}/{config.max_hands} 手 ═══[/bold bright_blue]")

        # 创建 HandEngine 并执行一手牌
        engine = HandEngine(
            config=config,
            players=players,
            deck=Deck(),
            hand_no=hand_no,
            dealer_index=current_dealer,
            thinking_config=thinking_config,
        )

        record = engine.play_hand(agents=agents, renderer=renderer)
        last_hand_no = hand_no

        # 保存手牌记录
        save_manager.append_hand(record)

        # 保存状态快照
        save_manager.snapshot_state(_build_state_snapshot(
            players, hand_no, current_dealer, config,
        ))

        # 更新人类玩家账号余额
        if human_account_id:
            agent = agents.get(human_account_id)
            aid = getattr(agent, "account_id", None)
            if aid:
                chips_before = config.initial_chips if hand_no == start_hand else _prev_chips.get(human_account_id, 0)
                chips_after = record.chip_result.get(human_account_id, chips_before)
                delta = chips_after - chips_before
                if delta != 0:
                    account_store.update_balance(
                        account_id=aid,
                        delta=delta,
                        game_id=config.game_id,
                        hand_no=hand_no,
                    )
            _prev_chips[human_account_id] = record.chip_result.get(human_account_id, 0)

        # 标记筹码归零的玩家为 busted
        for p in players:
            if p.chips <= 0:
                p.status = PlayerStatus.BUSTED

        # 轮转庄家
        current_dealer = HandEngine.rotate_dealer(players, current_dealer)

        # 局间准备确认
        if hand_no < config.max_hands and _count_active_players(players) > 1:
            chip_summary = {p.name: p.chips for p in players if p.chips > 0}
            if not prompt_ready(hand_no, config.max_hands - hand_no, chip_summary, console):
                break

    # 牌局结束，写入 final_result
    total_hands = last_hand_no - start_hand + 1 if last_hand_no >= start_hand else 0
    final_result = {
        "game_id": config.game_id,
        "total_hands": total_hands,
        "players": [
            {
                "player_id": p.player_id,
                "name": p.name,
                "agent_type": p.agent_type,
                "chips": p.chips,
            }
            for p in players
        ],
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }
    save_manager.write_final_result(final_result)

    # 渲染游戏结束总结
    renderer.render_game_over(final_result)



# ──────────────────────────────────────────────
# cmd_new：新建牌局
# ──────────────────────────────────────────────

def cmd_new() -> None:
    """交互式新建牌局。

    流程：
    1. 选择或创建账号
    2. 配置牌局参数（玩家数、AI 类型、筹码、盲注、手数）
    3. 检查 LLM API Key
    4. 创建 GameConfig 和 SaveManager
    5. 创建玩家和 Agent
    6. 执行牌局循环
    """
    console.print("\n[bold cyan]🎮 新建牌局[/bold cyan]\n")

    # 1. 账号管理
    account_store = AccountStore()
    human_account_id: str | None = None
    human_account_name: str | None = None

    # 询问是否有人类玩家
    console.print("是否有人类玩家参与？")
    console.print("  [1] 是（需要选择/创建账号）")
    console.print("  [2] 否（纯 AI 对局）")
    has_human_choice = prompt_int("请选择: ", min_val=1, max_val=2)
    has_human = has_human_choice == 1

    if has_human:
        # 尝试选择已有账号
        account = prompt_select_account(account_store)
        if account is None:
            # 没有账号或取消选择，创建新账号
            account = prompt_create_account(account_store)
        human_account_id = account.account_id
        human_account_name = account.name

    # 2. 配置牌局参数
    console.print("\n[bold cyan]── 牌局配置 ──[/bold cyan]")

    human_count = 1 if has_human else 0

    player_count = prompt_int(
        f"玩家总数（2-10，含人类 {human_count} 人，默认 4）: ",
        default=4, min_val=2, max_val=10,
    )

    ai_count = player_count - human_count
    if ai_count <= 0:
        console.print("[red]玩家总数必须大于人类玩家数[/red]")
        return

    # AI 类型分配
    console.print(f"\n共需 {ai_count} 个 AI 玩家：")
    llm_ai_count = prompt_int(
        f"其中 LLM AI 数量（0-{ai_count}，默认 0）: ",
        default=0, min_val=0, max_val=ai_count,
    )
    rule_ai_count = ai_count - llm_ai_count

    console.print(f"  LLM AI: {llm_ai_count}，Rule AI: {rule_ai_count}")

    # 筹码和盲注
    big_blind = prompt_int("大盲注（默认 10）: ", default=10, min_val=2)
    small_blind = prompt_int(
        f"小盲注（默认 {big_blind // 2}，最大 {big_blind}）: ",
        default=max(1, big_blind // 2), min_val=1, max_val=big_blind,
    )
    min_chips = big_blind * 20
    initial_chips = prompt_int(
        f"初始筹码（默认 1000，最小 {min_chips}）: ",
        default=max(1000, min_chips), min_val=min_chips,
    )
    max_hands = prompt_int("最大手数（默认 20）: ", default=20, min_val=1)

    # 3. 检查 LLM API Key
    llm_info = None
    if llm_ai_count > 0:
        llm_info = _detect_llm_api_key()
        if llm_info is None:
            console.print(
                "\n[yellow]⚠ 未检测到 LLM API Key "
                "（OPENAI_API_KEY / DEEPSEEK_API_KEY / ANTHROPIC_API_KEY）[/yellow]"
            )
            console.print(
                f"[yellow]  {llm_ai_count} 个 LLM AI 将降级为 Rule AI[/yellow]"
            )
        else:
            provider = llm_info[0]
            model = llm_info[1]
            console.print(f"\n[green]✓ 检测到 LLM: {provider} / {model}[/green]")

    # 3.5 LLM persona 配置
    personas: list[str] = []
    if llm_ai_count > 0 and llm_info:
        PRESET_PERSONAS = [
            ("tight-aggressive", "紧凶型：只玩强牌，下注凶狠"),
            ("loose-aggressive", "松凶型：参与多，下注激进"),
            ("tight-passive", "紧弱型：只玩强牌，倾向跟注"),
            ("loose-passive", "松弱型：参与多，很少加注"),
            ("balanced", "均衡型：根据牌力灵活调整"),
        ]
        console.print("\n[bold cyan]── LLM AI 风格配置 ──[/bold cyan]")
        for idx_p, (tag, desc) in enumerate(PRESET_PERSONAS, 1):
            console.print(f"  [{idx_p}] {tag} — {desc}")
        console.print(f"  [0] 跳过（全部使用 balanced）")

        for i in range(llm_ai_count):
            llm_names_preview = ["Alice", "Bob", "Charlie", "Diana", "Eve", "Frank", "Grace", "Hank"]
            ai_name = llm_names_preview[i % len(llm_names_preview)]
            choice = prompt_int(
                f"  {ai_name}(LLM) 的风格（0-{len(PRESET_PERSONAS)}，默认 5）: ",
                default=5, min_val=0, max_val=len(PRESET_PERSONAS),
            )
            if choice == 0:
                personas.append("")
            else:
                personas.append(PRESET_PERSONAS[choice - 1][0])

    # 3.6 AI 思考内容展示配置
    from poker_cli_ai.storage.models import ThinkingConfig
    show_ai_reason = True
    if llm_ai_count > 0 or rule_ai_count > 0:
        console.print("\n是否展示 AI 的思考内容（策略说明）？")
        console.print("  [1] 是（可看到 AI 决策理由，但会暴露信息）")
        console.print("  [2] 否（只显示动作，不显示理由）")
        reason_choice = prompt_int("请选择（默认 2）: ", default=2, min_val=1, max_val=2)
        show_ai_reason = reason_choice == 1
    thinking_cfg = ThinkingConfig(enabled=True, show_reason=show_ai_reason)

    # 4. 创建 GameConfig
    now = datetime.now(timezone.utc)
    game_id = f"game_{now.strftime('%Y%m%d_%H%M%S')}"

    config = GameConfig(
        game_id=game_id,
        mode="local",
        player_count=player_count,
        human_count=human_count,
        llm_ai_count=llm_ai_count,
        rule_ai_count=rule_ai_count,
        initial_chips=initial_chips,
        small_blind=small_blind,
        big_blind=big_blind,
        max_hands=max_hands,
        created_at=now.isoformat(),
    )

    # 创建 SaveManager 并写入配置
    save_manager = SaveManager(game_id)
    save_manager.write_config(config)

    # 5. 创建玩家和 Agent
    renderer = Renderer(console=console)
    players, agents = _build_players_and_agents(
        config, human_account_id, human_account_name,
        renderer, llm_info, personas=personas,
    )

    console.print(f"\n[bold green]✓ 牌局 {game_id} 已创建[/bold green]")
    console.print(f"  玩家: {', '.join(p.name for p in players)}")
    console.print(f"  筹码: {initial_chips:,} | 盲注: {small_blind}/{big_blind}")
    console.print(f"  最大手数: {max_hands}\n")

    # 6. 执行牌局循环
    _run_game_loop(
        config=config,
        players=players,
        agents=agents,
        save_manager=save_manager,
        renderer=renderer,
        account_store=account_store,
        human_account_id=human_account_id,
        start_hand=1,
        dealer_index=0,
        thinking_config=thinking_cfg,
    )



# ──────────────────────────────────────────────
# cmd_history：列出历史牌局
# ──────────────────────────────────────────────

def cmd_history() -> None:
    """列出所有历史牌局。

    扫描 saves/games/ 目录，用 rich Table 显示牌局列表。
    """
    console.print("\n[bold cyan]📋 历史牌局[/bold cyan]\n")

    games = SaveManager.list_games()

    if not games:
        console.print("[yellow]暂无历史牌局[/yellow]")
        return

    table = Table(
        title="历史牌局列表",
        show_header=True,
        header_style="bold cyan",
    )
    table.add_column("编号", style="dim", width=5, justify="right")
    table.add_column("牌局 ID", min_width=25)
    table.add_column("创建时间", min_width=20)
    table.add_column("玩家数", justify="center", width=8)
    table.add_column("最大手数", justify="center", width=8)
    table.add_column("状态", justify="center", width=10)

    for idx, game in enumerate(games, start=1):
        status = "[green]已完成[/green]" if game["is_finished"] else "[yellow]进行中[/yellow]"
        # 格式化时间
        created = game.get("created_at", "")
        if created:
            try:
                dt = datetime.fromisoformat(created)
                created = dt.strftime("%Y-%m-%d %H:%M:%S")
            except (ValueError, TypeError):
                pass

        table.add_row(
            str(idx),
            game["game_id"],
            created,
            str(game.get("player_count", "-")),
            str(game.get("max_hands", "-")),
            status,
        )

    console.print(table)
    console.print(f"[dim]共 {len(games)} 个牌局[/dim]")


# ──────────────────────────────────────────────
# cmd_resume：恢复未完成牌局
# ──────────────────────────────────────────────

def cmd_resume() -> None:
    """选择并恢复一个未完成的牌局。

    流程：
    1. 列出未完成的牌局
    2. 用户选择一个
    3. 加载 config + state + hands
    4. 重建 PlayerInternal 和 Agent
    5. 继续 play_hand 循环
    """
    console.print("\n[bold cyan]▶️  继续未完成牌局[/bold cyan]\n")

    games = SaveManager.list_games()
    unfinished = [g for g in games if not g["is_finished"]]

    if not unfinished:
        console.print("[yellow]没有未完成的牌局[/yellow]")
        return

    # 显示未完成牌局列表
    table = Table(
        title="未完成牌局",
        show_header=True,
        header_style="bold cyan",
    )
    table.add_column("编号", style="dim", width=5, justify="right")
    table.add_column("牌局 ID", min_width=25)
    table.add_column("创建时间", min_width=20)
    table.add_column("玩家数", justify="center", width=8)

    for idx, game in enumerate(unfinished, start=1):
        created = game.get("created_at", "")
        if created:
            try:
                dt = datetime.fromisoformat(created)
                created = dt.strftime("%Y-%m-%d %H:%M:%S")
            except (ValueError, TypeError):
                pass
        table.add_row(
            str(idx),
            game["game_id"],
            created,
            str(game.get("player_count", "-")),
        )

    console.print(table)

    # 选择牌局
    choice = prompt_int(
        f"请选择要恢复的牌局（1-{len(unfinished)}，0 取消）: ",
        min_val=0, max_val=len(unfinished),
    )
    if choice == 0:
        console.print("[dim]已取消[/dim]")
        return

    selected_game = unfinished[choice - 1]
    game_id = selected_game["game_id"]

    # 加载牌局数据
    config, state, hands = SaveManager.load(game_id)

    if state is None:
        console.print("[red]无法加载牌局状态[/red]")
        return

    # 重建玩家状态
    renderer = Renderer(console=console)
    llm_info = _detect_llm_api_key()
    account_store = AccountStore()

    # 从 state 恢复玩家
    state_players = state.get("players", [])
    players: list[PlayerInternal] = []
    agents: dict = {}
    human_account_id: str | None = None

    for sp in state_players:
        pid = sp["player_id"]
        name = sp["name"]
        agent_type = sp["agent_type"]
        chips = sp["chips"]
        status = sp.get("status", PlayerStatus.ACTIVE)

        players.append(PlayerInternal(
            player_id=pid,
            name=name,
            agent_type=agent_type,
            chips=chips,
            status=status,
        ))

        # 重建 Agent
        if agent_type == "human":
            agents[pid] = HumanAgent(player_id=pid, name=name, renderer=renderer)
            human_account_id = pid
        elif agent_type == "llm_ai":
            fallback = RuleAgent(player_id=pid, name=name, difficulty="normal")
            if llm_info:
                provider, model, api_key, base_url = llm_info
                llm_config = LLMConfig(
                    provider=provider, model=model,
                    api_key=api_key, base_url=base_url or None,
                )
                agents[pid] = LLMAgent(
                    player_id=pid, name=name,
                    llm_config=llm_config, fallback=fallback,
                )
            else:
                agents[pid] = fallback
        else:
            agents[pid] = RuleAgent(player_id=pid, name=name, difficulty="normal")

    # 确定起始手牌编号和庄家位置
    start_hand = state.get("hand_no", len(hands)) + 1
    dealer_index = state.get("dealer_index", 0)

    console.print(f"[green]✓ 已加载牌局 {game_id}[/green]")
    console.print(f"  已完成 {len(hands)} 手，从第 {start_hand} 手继续")

    save_manager = SaveManager(game_id)

    _run_game_loop(
        config=config,
        players=players,
        agents=agents,
        save_manager=save_manager,
        renderer=renderer,
        account_store=account_store,
        human_account_id=human_account_id,
        start_hand=start_hand,
        dealer_index=dealer_index,
    )



# ──────────────────────────────────────────────
# cmd_replay：回放牌局
# ──────────────────────────────────────────────

def cmd_replay(game_id: str) -> None:
    """回放指定牌局。

    逐手显示公共牌、动作、结果，每手之间等待用户按回车。

    Args:
        game_id: 要回放的牌局 ID
    """
    console.print(f"\n[bold cyan]🔁 回放牌局 {game_id}[/bold cyan]\n")

    try:
        config, state, hands = SaveManager.load(game_id)
    except FileNotFoundError:
        console.print(f"[red]牌局 {game_id} 不存在[/red]")
        return

    if not hands:
        console.print("[yellow]该牌局没有手牌记录[/yellow]")
        return

    # 构建 player_id -> name 映射
    name_map: dict[str, str] = {}
    if state and "players" in state:
        for p in state["players"]:
            name_map[p["player_id"]] = p.get("name", p["player_id"])

    def _name(pid: str) -> str:
        return name_map.get(pid, pid)

    from poker_cli_ai.cli.renderer import render_card_text
    from rich.text import Text

    console.print(f"共 {len(hands)} 手牌，按回车逐手查看...\n")

    for i, record in enumerate(hands):
        console.print(f"[bold bright_blue]═══ 第 {record.hand_no} 手 ═══[/bold bright_blue]")

        # 显示位置信息
        console.print(
            f"  庄家: {_name(record.dealer_player_id)}  "
            f"小盲: {_name(record.small_blind_player_id)}  "
            f"大盲: {_name(record.big_blind_player_id)}"
        )

        # 显示公共牌（彩色）
        if record.community_cards:
            comm_text = Text("  公共牌: ")
            for code in record.community_cards:
                comm_text.append_text(render_card_text(code))
                comm_text.append(" ")
            console.print(comm_text)
        else:
            console.print("  公共牌: （无）")

        # 显示动作历史（使用玩家名称）
        if record.actions:
            console.print("\n  [bold]动作记录：[/bold]")
            for action in record.actions:
                amt = f" {action.amount:,}" if action.amount is not None else ""
                console.print(f"    {_name(action.player_id)}: {action.action}{amt}")

        # 显示摊牌（底牌彩色渲染）
        if record.showdown:
            console.print("\n  [bold]摊牌：[/bold]")
            for entry in record.showdown:
                name_display = entry.name or _name(entry.player_id)
                cards_text = Text(f"    {name_display}: ")
                for code in entry.hole_cards:
                    cards_text.append_text(render_card_text(code))
                    cards_text.append(" ")
                cards_text.append(f"[{entry.hand_category}]")
                console.print(cards_text)

        # 显示赢家（使用玩家名称）
        if record.winners:
            console.print()
            for w in record.winners:
                console.print(
                    f"  🏆 [bold yellow]{_name(w.player_id)}[/bold yellow] "
                    f"赢得 [bold green]{w.amount:,}[/bold green]"
                )

        # 显示筹码状况
        if record.chip_result:
            console.print("\n  [bold]筹码状况：[/bold]")
            for pid, chips in record.chip_result.items():
                console.print(f"    {_name(pid)}: {chips:,}")

        # 等待用户按回车（最后一手不等待）
        if i < len(hands) - 1:
            console.input("\n[dim]按回车查看下一手...[/dim]")
        else:
            console.print("\n[bold yellow]回放结束 👋[/bold yellow]")


# ──────────────────────────────────────────────
# cmd_accounts：账号管理
# ──────────────────────────────────────────────

def cmd_accounts() -> None:
    """账号管理入口。"""
    account_store = AccountStore()
    prompt_manage_accounts(account_store)
