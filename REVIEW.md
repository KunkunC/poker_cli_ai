# Poker CLI AI 项目评测报告

> 本报告综合了代码审查（Code Review）和 Terminal 实际试玩两部分的反馈意见。
> 测试环境：3 名 Rule AI 玩家，3 手牌，初始筹码各 1000，盲注 5/10。
> 测试时间：2026-04-30
>
> **v2 修复状态**：所有问题已在 `feat/v2` 分支修复，128 测试通过。

---

## 一、总体评价

整体质量相当扎实。架构分层清晰（engine / players / cli / storage 四层解耦），
pydantic 数据模型约束完整，128 个测试全部通过，筹码守恒在实测中也得到验证（3000 = 3000）。
以下按优先级列出发现的问题。

---

## 二、🔴 高优先级 Bug（影响正确性）

### 2.1 Stage 枚举在标题中显示错误

**发现方式**：Terminal 实测，标题栏直接可见。

**现象**：牌桌标题显示 ，而非 。

**原因**： 中直接用 f-string 插入枚举对象，Python 默认调用 。



**影响文件**： 第  方法。

---

## 二、🔴 高优先级 Bug（影响正确性）

### 2.1 Stage 枚举在标题中显示错误

**发现方式**：Terminal 实测，标题栏直接可见。

**现象**：牌桌标题显示 `Stage: Stage.PRE_FLOP`，而非 `Stage: pre_flop`。

**原因**：`renderer.py` 中直接用 f-string 插入枚举对象，Python 默认调用 `__repr__`。

**修复**：将 `stage` 替换为 `stage.value if hasattr(stage, "value") else stage`。

**影响文件**：`poker_cli_ai/cli/renderer.py` → `render_table` 方法。

### 2.2 Pre-Flop 大盲 Option 缺失

**发现方式**：Terminal 实测 + 专项测试验证。

**现象**：当所有玩家在 Pre-Flop 都只 limp（call 大盲），大盲玩家应该获得一次额外行动机会（option），
可以选择 raise 或 check。但实测中 BB 只行动了 1 次，option 被跳过。

**实测数据**：
```
BB 在 Pre-Flop 行动次数: 1
期望: 2 次（第一次是大盲，第二次是 option）
```

**原因**：`game_state.py` 的 `_run_betting_round` 中有注释 `# Pre-flop 特殊：大盲已下注但未"行动"，需要给大盲一次行动机会 / pass`，
这个逻辑被 `pass` 占位，从未实现。`BettingRound` 把大盲的盲注投入记为"已行动"，导致 option 被跳过。

**修复思路**：Pre-Flop 初始化 `BettingRound` 时，不将 BB 加入 `_acted` 集合，
让 BB 在所有人行动完后仍有一次行动机会。

**影响文件**：`poker_cli_ai/engine/game_state.py` → `_run_betting_round`；
`poker_cli_ai/engine/betting.py` → `BettingRound.__post_init__`。

### 2.3 账号余额与牌局筹码完全未联动

**发现方式**：代码审查 + Terminal 实测验证。

**现象**：`saves/games/*/account_events.jsonl` 文件在所有历史牌局中均为空（0 bytes），
账号余额从未被更新，始终停留在初始值。

**实测数据**：
```
账号 kun: balance=10000（从未变化）
account_events.jsonl 文件数量: 0
```

**原因**：`commands.py` 的 `_run_game_loop` 中，账号余额更新逻辑被注释掉：
```python
# 筹码变化已由 HandEngine 内部处理
# record.chip_result 记录了本手结束后各玩家筹码
break
```
`AccountStore.update_balance` 和 `SaveManager.append_account_event` 从未被调用。

**影响**：需求 US-11 AC-11.2、PBT 属性 P-10（账号余额守恒）实际上是空实现。

**修复思路**：每手结束后，对比 `record.chip_result` 与手牌开始前的筹码，
计算 delta 并调用 `account_store.update_balance`，同时写入 `account_events.jsonl`。

**影响文件**：`poker_cli_ai/cli/commands.py` → `_run_game_loop`。

---

## 三、🟡 中优先级问题（代码质量与体验）

### 3.1 渲染刷新方式：逐帧滚动而非 Live 原地刷新

**发现方式**：Terminal 实测，输出直接可见。

**现象**：每次玩家行动后，整个牌桌界面被重新打印一次，
3 手牌（3 人桌）产生了大量重复帧，终端滚动严重。

**实测数据**：2 人桌 1 手牌触发 `render_table` 共 **14 次**，
3 人桌 3 手牌估计超过 60 次渲染帧。

**原因**：`renderer.py` 的 `render_table` 直接调用 `console.print`，
而非使用 `rich.live.Live` 原地刷新。设计文档中明确要求使用 `Live`，但实现时未落地。

**修复思路**：将 `render_table` 改为构建 `Renderable` 对象并通过 `Live.update()` 刷新，
而非每次 `print`。

**影响文件**：`poker_cli_ai/cli/renderer.py`。

### 3.2 摊牌区显示 player_id 而非玩家名称

**发现方式**：Terminal 实测，摊牌结果直接可见。

**现象**：摊牌区显示 `rule_1: 5♠ Q♥ [TWO_PAIR]`，
而非 `Bob(AI): 5♠ Q♥ [TWO_PAIR]`。赢家提示同样显示 `rule_1` 而非 `Bob(AI)`。

**原因**：`renderer.py` 的 `render_hand_result` 中直接使用 `entry.player_id`，
而 `ShowdownEntry` 模型只存储了 `player_id`，没有 `name` 字段。

**修复思路**：在 `ShowdownEntry` 中增加 `name: str` 字段，
或在 `render_hand_result` 中传入 `player_id -> name` 的映射字典。

**影响文件**：`poker_cli_ai/storage/models.py`、`poker_cli_ai/cli/renderer.py`、
`poker_cli_ai/engine/game_state.py` → `_do_showdown`。

### 3.3 VisibleGameState 中合法动作计算冗余且不一致

**发现方式**：代码审查。

**现象**：`game_state.py` 的 `visible_state_for` 方法自己计算了一套简化的 `legal_actions`，
但 `_run_betting_round` 里又用 `br.legal_actions()` 覆盖重建了 `VisibleGameState`。
这导致 `visible_state_for` 中的合法动作在初次构建时是错的（简化版），
只有在 `_run_betting_round` 里重新构建才正确。

**风险**：如果有代码直接调用 `visible_state_for` 而不经过 `_run_betting_round`（如 resume 恢复），
会拿到错误的合法动作列表。

**修复思路**：删除 `visible_state_for` 中的合法动作计算，改为接受外部传入参数，
或将 `legal_actions` 默认为空列表，由调用方注入。

**影响文件**：`poker_cli_ai/engine/game_state.py`。

### 3.4 BettingRound 的 _action_idx 通过私有字段直接修改

**发现方式**：代码审查。

**现象**：`game_state.py` 中通过 `br._action_idx = start_idx` 直接修改 `BettingRound` 的私有字段，
破坏了封装性。

**修复思路**：在 `BettingRound` 构造函数中增加 `start_index: int = 0` 参数，
在 `__post_init__` 中初始化 `_action_idx = start_index`。

**影响文件**：`poker_cli_ai/engine/betting.py`、`poker_cli_ai/engine/game_state.py`。

### 3.5 Rule AI 蒙特卡洛只模拟一个对手，多人桌胜率严重偏高

**发现方式**：代码审查。

**现象**：`rule_ai.py` 的 `estimate_hand_strength_mc` 中只模拟了一个对手：
```python
opp_hole = deck[idx:idx + 2]  # 只有一个对手
```
在 3-10 人桌时，实际胜率应该更低，但 AI 会高估自己的胜率，导致策略偏激进。

**修复思路**：从 `VisibleGameState` 中获取活跃对手数量，
在蒙特卡洛模拟中生成对应数量的对手底牌，统计本家赢所有对手的概率。

**影响文件**：`poker_cli_ai/players/rule_ai.py` → `estimate_hand_strength_mc`。

