"""AccountStore：账号管理与局内流水持久化

提供账号的创建、查询、余额更新等功能。
所有写操作使用原子写入（临时文件 + os.replace）和文件锁保证并发安全。
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from filelock import FileLock

from poker_cli_ai.storage.models import Account, AccountEvent, AccountsData


class AccountStore:
    """账号存储管理器

    负责 accounts.json 的读写，以及账号余额变动事件的生成。
    使用 filelock 保证并发安全，使用 os.replace 保证原子写入。
    """

    def __init__(self, path: str = "saves/accounts.json") -> None:
        """初始化 AccountStore

        Args:
            path: accounts.json 文件路径，默认 saves/accounts.json
        """
        self.path = path
        self.lock_path = path + ".lock"
        # 确保目录存在
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        # 如果文件不存在，创建空的 accounts.json
        if not os.path.exists(self.path):
            self._write(AccountsData(accounts=[]))

    def list_accounts(self) -> list[Account]:
        """列出所有账号

        Returns:
            账号列表
        """
        data = self._read()
        return data.accounts

    def create_account(
        self, name: str, initial_balance: int = 10000
    ) -> Account:
        """创建新账号

        自动生成 account_id（格式：acc_YYYYMMDD_HHMMSS），
        持久化到 accounts.json。

        Args:
            name: 账号名称，长度 1-32 字符
            initial_balance: 初始余额，必须 ≥ 0

        Returns:
            新创建的 Account 对象

        Raises:
            ValueError: name 长度不在 1-32 之间，或 initial_balance < 0
        """
        # 参数校验
        if not (1 <= len(name) <= 32):
            raise ValueError(
                f"name 长度必须在 1-32 之间，当前长度: {len(name)}"
            )
        if initial_balance < 0:
            raise ValueError(
                f"initial_balance 必须 ≥ 0，当前值: {initial_balance}"
            )

        now = datetime.now(timezone.utc)
        account_id = f"acc_{now.strftime('%Y%m%d_%H%M%S')}"
        iso_now = now.isoformat()

        account = Account(
            account_id=account_id,
            name=name,
            balance=initial_balance,
            created_at=iso_now,
            updated_at=iso_now,
        )

        # 原子读写：加锁 -> 读取 -> 追加 -> 写回
        with FileLock(self.lock_path):
            data = self._read()
            data.accounts.append(account)
            self._write(data)

        return account

    def get(self, account_id: str) -> Account | None:
        """根据 account_id 获取账号

        Args:
            account_id: 账号唯一 ID

        Returns:
            匹配的 Account 对象，不存在返回 None
        """
        data = self._read()
        for acc in data.accounts:
            if acc.account_id == account_id:
                return acc
        return None

    def update_balance(
        self,
        account_id: str,
        delta: int,
        game_id: str,
        hand_no: int,
    ) -> AccountEvent:
        """更新账号余额

        原子操作：加锁 -> 读取 -> 修改余额 -> 写回 accounts.json -> 生成事件。
        余额不可为负。

        Args:
            account_id: 账号 ID
            delta: 余额变动金额（正数为赢，负数为输）
            game_id: 关联牌局 ID
            hand_no: 手牌编号

        Returns:
            AccountEvent 余额变动事件记录

        Raises:
            ValueError: 账号不存在
            AssertionError: 更新后余额为负
        """
        now = datetime.now(timezone.utc)

        with FileLock(self.lock_path):
            data = self._read()

            # 查找目标账号
            target: Account | None = None
            target_idx: int = -1
            for idx, acc in enumerate(data.accounts):
                if acc.account_id == account_id:
                    target = acc
                    target_idx = idx
                    break

            if target is None:
                raise ValueError(f"账号不存在: {account_id}")

            before_balance = target.balance
            after_balance = before_balance + delta

            # 余额不可为负
            assert after_balance >= 0, (
                f"余额不可为负: {before_balance} + ({delta}) = {after_balance}"
            )

            # 更新账号余额和时间戳
            iso_now = now.isoformat()
            updated_account = Account(
                account_id=target.account_id,
                name=target.name,
                balance=after_balance,
                created_at=target.created_at,
                updated_at=iso_now,
            )
            data.accounts[target_idx] = updated_account

            # 原子写回
            self._write(data)

        # 生成事件记录
        event_id = f"evt_{now.strftime('%Y%m%d_%H%M%S')}_{account_id}"
        event = AccountEvent(
            event_id=event_id,
            account_id=account_id,
            game_id=game_id,
            hand_no=hand_no,
            before_balance=before_balance,
            after_balance=after_balance,
            delta=delta,
            created_at=iso_now,
        )

        return event

    def _read(self) -> AccountsData:
        """读取 accounts.json

        Returns:
            AccountsData 对象
        """
        if not os.path.exists(self.path):
            return AccountsData(accounts=[])
        with open(self.path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return AccountsData.model_validate(raw)

    def _write(self, data: AccountsData) -> None:
        """原子写入 accounts.json

        策略：先写临时文件，再用 os.replace 原子替换。
        使用 UTF-8 编码，ensure_ascii=False，indent=2。

        Args:
            data: 要写入的 AccountsData 对象
        """
        tmp_path = self.path + ".tmp"
        content = data.model_dump_json(indent=2)
        # 确保 ensure_ascii=False（pydantic 默认即不转义非 ASCII）
        # 分批写入文件
        with open(tmp_path, "w", encoding="utf-8") as f:
            # 分批写入，每次写入一部分内容
            chunk_size = 4096
            for i in range(0, len(content), chunk_size):
                f.write(content[i : i + chunk_size])
        # 原子替换
        os.replace(tmp_path, self.path)
