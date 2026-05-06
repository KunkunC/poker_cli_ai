# 🃏 CLI Texas Hold'em — 德州扑克 CLI AI 产品

一个基于终端的无限注德州扑克游戏，支持人类玩家与多种 AI 代理（Rule AI、LLM AI）在同一牌桌对局。

## 特性

- **人机混合对局**：人类玩家与 AI 在同一牌桌进行无限注德州扑克
- **多种 AI 类型**：基于规则的 Rule AI 和基于大语言模型的 LLM AI
- **丰富的终端界面**：使用 rich 库实现彩色牌面、牌桌状态渲染
- **完整存档系统**：自动保存牌局进度，支持中断恢复和历史回放
- **账号管理**：本地账号系统，跨牌局追踪余额变化

## 快速开始

### 1. 安装依赖

```bash
cd poker
pip install -r requirements.txt
```

### 2. 配置 LLM API Key（可选）

如果需要使用 LLM AI 玩家，请在 `poker/` 目录下创建 `.env` 文件：

```bash
# 三选一，按优先级检测：OpenAI > DeepSeek > Anthropic

# OpenAI
OPENAI_API_KEY=sk-your-openai-key

# DeepSeek
DEEPSEEK_API_KEY=sk-your-deepseek-key

# Anthropic Claude
ANTHROPIC_API_KEY=sk-ant-your-anthropic-key
```

> 未配置 API Key 时，LLM AI 会自动降级为 Rule AI，不影响游戏进行。

### 3. 运行

```bash
# 显示交互式主菜单
python main.py

# 直接开始新牌局
python main.py new

# 查看历史牌局
python main.py history

# 恢复未完成的牌局
python main.py resume

# 回放指定牌局
python main.py replay --game-id game_20260427_200000
```

## 支持的 LLM Provider

| Provider | 环境变量 | 默认模型 | 说明 |
|----------|----------|----------|------|
| OpenAI | `OPENAI_API_KEY` | gpt-4o | OpenAI 原生 API |
| DeepSeek | `DEEPSEEK_API_KEY` | deepseek-chat | 通过 OpenAI SDK 兼容接口 |
| Anthropic | `ANTHROPIC_API_KEY` | claude-3-5-sonnet | Anthropic Claude API |

LLM AI 在任何环节失败（API 超时、JSON 解析错误、非法动作）时会自动回退到 Rule AI，保证牌局不中断。

## 命令说明

| 命令 | 说明 |
|------|------|
| `python main.py` | 显示交互式主菜单 |
| `python main.py new` | 交互式新建牌局（配置玩家数、AI 类型、筹码、盲注等） |
| `python main.py history` | 列出所有历史牌局（按时间倒序） |
| `python main.py resume` | 选择并恢复一个未完成的牌局 |
| `python main.py replay --game-id <ID>` | 逐手回放指定牌局 |

## 项目结构

```
poker/
  main.py                    # 入口：argparse 路由 + 交互式主菜单
  requirements.txt           # Python 依赖
  README.md                  # 本文件
  .env.example               # 环境变量示例
  poker_cli_ai/
    cli/
      commands.py            # 子命令实现：new/history/resume/replay
      prompts.py             # 交互输入（账号管理、通用校验）
      renderer.py            # 基于 rich 的牌桌渲染
    engine/
      card.py                # Card / Suit / Rank 数据类型
      deck.py                # 牌组：洗牌、发牌
      hand_evaluator.py      # 7 选 5 最佳牌型评估
      game_state.py          # HandEngine 游戏状态机
      betting.py             # 下注轮次机、合法动作校验
      pot.py                 # 主池与边池计算
      rules.py               # 常量定义（阶段、动作、状态枚举）
    players/
      base.py                # PlayerAgent 抽象基类
      human.py               # 人类玩家代理
      rule_ai.py             # 基于规则的 AI（蒙特卡洛胜率估算）
      llm_ai.py              # 基于 LLM 的 AI（OpenAI/DeepSeek/Anthropic）
    storage/
      models.py              # pydantic 数据模型
      account_store.py       # 账号管理与持久化
      save_manager.py        # 牌局存档、回放、恢复
  tests/                     # 测试文件
  saves/                     # 运行时生成的存档目录
    accounts.json            # 账号数据
    games/                   # 各牌局存档
      <game_id>/
        config.json          # 牌局配置（不可变）
        state.json           # 最新状态快照
        hands.jsonl          # 手牌记录（每行一手）
        final_result.json    # 牌局最终结果
```

## 测试

```bash
cd poker
# 运行所有测试
pytest tests/ -v

# 运行特定测试
pytest tests/test_hand_evaluator.py -v
pytest tests/test_side_pot.py -v
pytest tests/test_account_store.py -v
```

## 游戏规则

- 无限注德州扑克（No-Limit Texas Hold'em）
- 每人发 2 张底牌，公共牌分三轮发出（Flop 3 张、Turn 1 张、River 1 张）
- 支持 Fold / Check / Call / Bet / Raise / All-in 六种动作
- 支持边池计算（多人不同金额 All-in）
- 筹码归零的玩家自动淘汰
- 仅剩一人有筹码或达到最大手数时牌局结束

## 许可证

MIT License

## v2 变更日志

### Bug 修复
- Stage 枚举在牌桌标题中正确显示（不再显示 `Stage.PRE_FLOP`）
- Pre-Flop 大盲 Option：所有人 limp 后 BB 获得额外行动机会
- 账号余额与牌局筹码联动，每手结束后自动更新
- 渲染切换为 `rich.live.Live` 原地刷新，消除终端滚动
- 摊牌区和赢家提示显示玩家名称而非 player_id
- `visible_state_for` 合法动作由 BettingRound 精确注入
- `compute_side_pots` 边界修复（eligible 为空时正确归并）
- `BettingRound` 封装修复，不再直接修改私有字段
- Rule AI 蒙特卡洛模拟多对手，胜率估算更准确
- 回放 UI 全面使用玩家名称 + 彩色底牌渲染

### 体验升级
- AI 思考动画（spinner + 耗时显示）
- 局间准备确认（筹码条形图 + 剩余手数 + Enter/q 交互）
- 牌面颜色增强（红心/方块红色，黑桃/梅花白色）

### 功能落地
- Anthropic Claude API 调用路径（`anthropic` SDK）
- LLM persona UI 配置（5 种预设风格可选）
