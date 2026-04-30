"""SaveManager：牌局存档、回放、恢复

文件结构：
saves/games/<game_id>/
  config.json          - 不可变：牌局配置
  state.json           - 可变：最新快照（原子写入）
  hands.jsonl          - 追加：每手一行
  account_events.jsonl - 追加：每次筹码变动一行
  final_result.json    - 一次性：牌局结束时写入

所有文件 UTF-8 编码，ensure_ascii=False。
state.json 使用 tmp + os.replace 原子写入。
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from poker_cli_ai.storage.models import (
    AccountEvent, GameConfig, HandRecord,
)


class SaveManager:
    """牌局存档管理器。

    Attributes:
        game_id: 牌局 ID
        game_dir: 牌局存档目录路径
    """

    def __init__(self, game_id: str, root: str = "saves/games") -> None:
        """初始化 SaveManager。

        Args:
            game_id: 牌局唯一 ID
            root: 存档根目录
        """
        self.game_id = game_id
        self.game_dir = os.path.join(root, game_id)
        os.makedirs(self.game_dir, exist_ok=True)

    # ──────────────────────────────────────────
    # 写入方法
    # ──────────────────────────────────────────

    def write_config(self, config: GameConfig) -> None:
        """写入牌局配置（不可变，只写一次）。

        Args:
            config: GameConfig 对象
        """
        path = os.path.join(self.game_dir, "config.json")
        self._write_json(path, json.loads(config.model_dump_json()))

    def snapshot_state(self, state: dict) -> None:
        """原子写入当前状态快照。

        使用 tmp + os.replace 策略避免中断损坏。

        Args:
            state: 状态字典
        """
        path = os.path.join(self.game_dir, "state.json")
        tmp_path = path + ".tmp"
        content = json.dumps(state, ensure_ascii=False, indent=2)
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp_path, path)

    def append_hand(self, record: HandRecord) -> None:
        """追加一手牌记录到 hands.jsonl。

        Args:
            record: HandRecord 对象
        """
        path = os.path.join(self.game_dir, "hands.jsonl")
        line = record.model_dump_json() + "\n"
        with open(path, "a", encoding="utf-8") as f:
            f.write(line)

    def append_account_event(self, event: AccountEvent) -> None:
        """追加账号事件到 account_events.jsonl。

        Args:
            event: AccountEvent 对象
        """
        path = os.path.join(self.game_dir, "account_events.jsonl")
        line = event.model_dump_json() + "\n"
        with open(path, "a", encoding="utf-8") as f:
            f.write(line)

    def write_final_result(self, result: dict) -> None:
        """写入最终结果（牌局结束时一次性写入）。

        Args:
            result: 最终结果字典
        """
        path = os.path.join(self.game_dir, "final_result.json")
        self._write_json(path, result)

    # ──────────────────────────────────────────
    # 读取方法
    # ──────────────────────────────────────────

    def load_config(self) -> GameConfig:
        """读取牌局配置。

        Returns:
            GameConfig 对象

        Raises:
            FileNotFoundError: config.json 不存在
        """
        path = os.path.join(self.game_dir, "config.json")
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return GameConfig.model_validate(data)

    def load_state(self) -> dict | None:
        """读取状态快照。

        Returns:
            状态字典，文件不存在返回 None
        """
        path = os.path.join(self.game_dir, "state.json")
        if not os.path.exists(path):
            return None
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def load_hands(self) -> list[HandRecord]:
        """读取所有手牌记录。

        Returns:
            HandRecord 列表
        """
        path = os.path.join(self.game_dir, "hands.jsonl")
        if not os.path.exists(path):
            return []
        records = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    data = json.loads(line)
                    records.append(HandRecord.model_validate(data))
        return records

    def load_account_events(self) -> list[AccountEvent]:
        """读取所有账号事件。

        Returns:
            AccountEvent 列表
        """
        path = os.path.join(self.game_dir, "account_events.jsonl")
        if not os.path.exists(path):
            return []
        events = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    data = json.loads(line)
                    events.append(AccountEvent.model_validate(data))
        return events

    def load_final_result(self) -> dict | None:
        """读取最终结果。

        Returns:
            结果字典，文件不存在返回 None
        """
        path = os.path.join(self.game_dir, "final_result.json")
        if not os.path.exists(path):
            return None
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    # ──────────────────────────────────────────
    # 类方法
    # ──────────────────────────────────────────

    @classmethod
    def list_games(cls, root: str = "saves/games") -> list[dict]:
        """列出所有牌局。

        扫描 root 目录下的所有子目录，读取 config.json 或 state.json。

        Args:
            root: 存档根目录

        Returns:
            牌局信息字典列表，按创建时间倒序
        """
        if not os.path.exists(root):
            return []

        games = []
        for name in os.listdir(root):
            game_dir = os.path.join(root, name)
            if not os.path.isdir(game_dir):
                continue

            config_path = os.path.join(game_dir, "config.json")
            final_path = os.path.join(game_dir, "final_result.json")

            if not os.path.exists(config_path):
                continue

            with open(config_path, "r", encoding="utf-8") as f:
                config = json.load(f)

            is_finished = os.path.exists(final_path)
            games.append({
                "game_id": config.get("game_id", name),
                "created_at": config.get("created_at", ""),
                "player_count": config.get("player_count", 0),
                "max_hands": config.get("max_hands", 0),
                "is_finished": is_finished,
            })

        # 按创建时间倒序
        games.sort(key=lambda g: g["created_at"], reverse=True)
        return games

    @classmethod
    def load(
        cls, game_id: str, root: str = "saves/games"
    ) -> tuple[GameConfig, dict | None, list[HandRecord]]:
        """加载完整牌局数据。

        Args:
            game_id: 牌局 ID
            root: 存档根目录

        Returns:
            (config, state, hand_records) 元组
        """
        mgr = cls(game_id, root)
        config = mgr.load_config()
        state = mgr.load_state()
        hands = mgr.load_hands()
        return config, state, hands

    # ──────────────────────────────────────────
    # 内部辅助
    # ──────────────────────────────────────────

    def _write_json(self, path: str, data: dict) -> None:
        """写入 JSON 文件（UTF-8，缩进 2）"""
        content = json.dumps(data, ensure_ascii=False, indent=2)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
