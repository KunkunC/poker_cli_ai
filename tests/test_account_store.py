"""账号系统测试：创建/读取/余额更新/余额守恒"""

from __future__ import annotations

import json
import os
import tempfile

import pytest

from poker_cli_ai.storage.account_store import AccountStore
from poker_cli_ai.storage.models import Account, AccountEvent, AccountsData


@pytest.fixture
def tmp_accounts_path(tmp_path):
    """创建临时 accounts.json 路径"""
    return str(tmp_path / "saves" / "accounts.json")


@pytest.fixture
def store(tmp_accounts_path):
    """创建临时 AccountStore 实例"""
    return AccountStore(path=tmp_accounts_path)


# ──────────────────────────────────────────────
# 初始化测试
# ──────────────────────────────────────────────
class TestInit:
    """AccountStore 初始化测试"""

    def test_creates_empty_file_on_init(self, tmp_accounts_path):
        """初始化时自动创建空的 accounts.json"""
        store = AccountStore(path=tmp_accounts_path)
        assert os.path.exists(tmp_accounts_path)
        with open(tmp_accounts_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert data["accounts"] == []

    def test_creates_directory_if_not_exists(self, tmp_path):
        """初始化时自动创建目录"""
        deep_path = str(tmp_path / "a" / "b" / "c" / "accounts.json")
        store = AccountStore(path=deep_path)
        assert os.path.exists(deep_path)

    def test_preserves_existing_file(self, tmp_accounts_path):
        """已有文件时不覆盖"""
        # 先创建一个有数据的文件
        store1 = AccountStore(path=tmp_accounts_path)
        store1.create_account("Alice", 5000)

        # 重新初始化，数据应保留
        store2 = AccountStore(path=tmp_accounts_path)
        accounts = store2.list_accounts()
        assert len(accounts) == 1
        assert accounts[0].name == "Alice"


# ──────────────────────────────────────────────
# 创建账号测试
# ──────────────────────────────────────────────
class TestCreateAccount:
    """create_account 测试"""

    def test_create_basic(self, store):
        """基本创建功能"""
        acc = store.create_account("Bob", 10000)
        assert acc.name == "Bob"
        assert acc.balance == 10000
        assert acc.account_id.startswith("acc_")
        assert acc.created_at != ""
        assert acc.updated_at != ""

    def test_create_default_balance(self, store):
        """默认余额 10000"""
        acc = store.create_account("Charlie")
        assert acc.balance == 10000

    def test_create_persisted(self, store, tmp_accounts_path):
        """创建后持久化到文件"""
        store.create_account("Dave", 8000)
        # 重新读取文件验证
        with open(tmp_accounts_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert len(data["accounts"]) == 1
        assert data["accounts"][0]["name"] == "Dave"
        assert data["accounts"][0]["balance"] == 8000

    def test_create_multiple(self, store):
        """创建多个账号"""
        store.create_account("A1", 1000)
        store.create_account("A2", 2000)
        store.create_account("A3", 3000)
        accounts = store.list_accounts()
        assert len(accounts) == 3
        names = {a.name for a in accounts}
        assert names == {"A1", "A2", "A3"}

    def test_create_zero_balance(self, store):
        """余额为 0 是合法的"""
        acc = store.create_account("Zero", 0)
        assert acc.balance == 0

    def test_create_name_too_short(self, store):
        """名称为空时抛出 ValueError"""
        with pytest.raises(ValueError, match="name 长度"):
            store.create_account("", 1000)

    def test_create_name_too_long(self, store):
        """名称超过 32 字符时抛出 ValueError"""
        with pytest.raises(ValueError, match="name 长度"):
            store.create_account("A" * 33, 1000)

    def test_create_name_max_length(self, store):
        """名称恰好 32 字符是合法的"""
        acc = store.create_account("A" * 32, 1000)
        assert len(acc.name) == 32

    def test_create_negative_balance(self, store):
        """负余额时抛出 ValueError"""
        with pytest.raises(ValueError, match="initial_balance"):
            store.create_account("Neg", -100)

    def test_create_chinese_name(self, store):
        """支持中文名称"""
        acc = store.create_account("张三", 5000)
        assert acc.name == "张三"


# ──────────────────────────────────────────────
# 查询账号测试
# ──────────────────────────────────────────────
class TestGetAccount:
    """get 方法测试"""

    def test_get_existing(self, store):
        """获取已存在的账号"""
        created = store.create_account("Eve", 7000)
        found = store.get(created.account_id)
        assert found is not None
        assert found.account_id == created.account_id
        assert found.name == "Eve"
        assert found.balance == 7000

    def test_get_nonexistent(self, store):
        """获取不存在的账号返回 None"""
        result = store.get("acc_nonexistent")
        assert result is None

    def test_list_empty(self, store):
        """空存储返回空列表"""
        accounts = store.list_accounts()
        assert accounts == []


# ──────────────────────────────────────────────
# 余额更新测试
# ──────────────────────────────────────────────
class TestUpdateBalance:
    """update_balance 测试"""

    def test_update_positive_delta(self, store):
        """正向余额变动（赢钱）"""
        acc = store.create_account("Winner", 10000)
        event = store.update_balance(
            acc.account_id, delta=500, game_id="game_001", hand_no=1
        )
        assert isinstance(event, AccountEvent)
        assert event.before_balance == 10000
        assert event.after_balance == 10500
        assert event.delta == 500
        assert event.game_id == "game_001"
        assert event.hand_no == 1
        # 验证持久化
        updated = store.get(acc.account_id)
        assert updated is not None
        assert updated.balance == 10500

    def test_update_negative_delta(self, store):
        """负向余额变动（输钱）"""
        acc = store.create_account("Loser", 10000)
        event = store.update_balance(
            acc.account_id, delta=-3000, game_id="game_002", hand_no=2
        )
        assert event.before_balance == 10000
        assert event.after_balance == 7000
        assert event.delta == -3000
        updated = store.get(acc.account_id)
        assert updated is not None
        assert updated.balance == 7000

    def test_update_to_zero(self, store):
        """余额减到 0 是合法的"""
        acc = store.create_account("Broke", 5000)
        event = store.update_balance(
            acc.account_id, delta=-5000, game_id="game_003", hand_no=1
        )
        assert event.after_balance == 0
        updated = store.get(acc.account_id)
        assert updated is not None
        assert updated.balance == 0

    def test_update_below_zero_raises(self, store):
        """余额变为负数时抛出 AssertionError"""
        acc = store.create_account("Oops", 1000)
        with pytest.raises(AssertionError, match="余额不可为负"):
            store.update_balance(
                acc.account_id, delta=-1001, game_id="game_004", hand_no=1
            )
        # 余额应保持不变
        unchanged = store.get(acc.account_id)
        assert unchanged is not None
        assert unchanged.balance == 1000

    def test_update_nonexistent_account(self, store):
        """更新不存在的账号抛出 ValueError"""
        with pytest.raises(ValueError, match="账号不存在"):
            store.update_balance(
                "acc_ghost", delta=100, game_id="game_005", hand_no=1
            )

    def test_multiple_updates(self, store):
        """多次余额更新"""
        acc = store.create_account("Multi", 10000)
        store.update_balance(acc.account_id, delta=-2000, game_id="g1", hand_no=1)
        store.update_balance(acc.account_id, delta=3000, game_id="g1", hand_no=2)
        store.update_balance(acc.account_id, delta=-1000, game_id="g1", hand_no=3)
        updated = store.get(acc.account_id)
        assert updated is not None
        # 10000 - 2000 + 3000 - 1000 = 10000
        assert updated.balance == 10000

    def test_event_has_correct_fields(self, store):
        """事件记录包含所有必要字段"""
        acc = store.create_account("EventCheck", 5000)
        event = store.update_balance(
            acc.account_id, delta=100, game_id="game_006", hand_no=5
        )
        assert event.event_id.startswith("evt_")
        assert event.account_id == acc.account_id
        assert event.game_id == "game_006"
        assert event.hand_no == 5
        assert event.created_at != ""

    def test_updated_at_changes(self, store):
        """更新余额后 updated_at 时间戳应变化"""
        acc = store.create_account("TimeCheck", 5000)
        original_updated_at = acc.updated_at
        store.update_balance(
            acc.account_id, delta=100, game_id="g1", hand_no=1
        )
        updated = store.get(acc.account_id)
        assert updated is not None
        # updated_at 应该 >= 原始值（可能相同如果执行太快）
        assert updated.updated_at >= original_updated_at


# ──────────────────────────────────────────────
# 原子写入测试
# ──────────────────────────────────────────────
class TestAtomicWrite:
    """原子写入相关测试"""

    def test_utf8_encoding(self, store, tmp_accounts_path):
        """文件使用 UTF-8 编码"""
        store.create_account("中文名称", 5000)
        with open(tmp_accounts_path, "r", encoding="utf-8") as f:
            content = f.read()
        assert "中文名称" in content

    def test_no_tmp_file_left(self, store, tmp_accounts_path):
        """写入完成后不应残留临时文件"""
        store.create_account("Clean", 1000)
        tmp_file = tmp_accounts_path + ".tmp"
        assert not os.path.exists(tmp_file)

    def test_json_format(self, store, tmp_accounts_path):
        """输出的 JSON 格式正确（缩进、UTF-8）"""
        store.create_account("格式测试", 5000)
        with open(tmp_accounts_path, "r", encoding="utf-8") as f:
            content = f.read()
        # 应该是格式化的 JSON（有缩进）
        data = json.loads(content)
        assert "accounts" in data
        assert len(data["accounts"]) == 1


# ──────────────────────────────────────────────
# PBT 属性测试：P-10 余额守恒
# ──────────────────────────────────────────────
from hypothesis import given, settings, assume
from hypothesis import strategies as st


class TestBalanceConservationPBT:
    """**Validates: Requirements P-10**

    属性：balance == initial + Σ(events.delta)

    对任意初始余额和一系列合法的余额变动，
    最终余额应等于初始余额加上所有变动的总和。
    """

    @given(
        initial_balance=st.integers(min_value=0, max_value=1_000_000),
        deltas=st.lists(
            st.integers(min_value=-10000, max_value=10000),
            min_size=1,
            max_size=20,
        ),
    )
    @settings(max_examples=200, deadline=None)
    def test_balance_equals_initial_plus_sum_deltas(
        self, initial_balance, deltas
    ):
        """余额守恒：balance == initial_balance + Σ(delta)

        生成随机初始余额和一系列变动金额，
        过滤掉会导致余额为负的序列，
        验证最终余额等于初始余额加上所有变动之和。
        """
        # 过滤掉会导致中间余额为负的序列
        running = initial_balance
        valid_deltas = []
        for d in deltas:
            if running + d >= 0:
                valid_deltas.append(d)
                running += d

        # 至少需要一个有效变动
        assume(len(valid_deltas) > 0)

        # 使用 tempfile 创建临时目录（避免 pytest fixture 作用域问题）
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = os.path.join(tmp_dir, "saves", "accounts.json")
            store = AccountStore(path=path)
            acc = store.create_account("PBT测试", initial_balance)

            # 应用所有变动
            events = []
            for i, delta in enumerate(valid_deltas):
                event = store.update_balance(
                    acc.account_id,
                    delta=delta,
                    game_id="pbt_game",
                    hand_no=i + 1,
                )
                events.append(event)

            # 验证余额守恒
            final_acc = store.get(acc.account_id)
            assert final_acc is not None

            expected_balance = initial_balance + sum(valid_deltas)
            assert final_acc.balance == expected_balance, (
                f"余额不守恒: initial={initial_balance}, "
                f"deltas={valid_deltas}, "
                f"expected={expected_balance}, "
                f"actual={final_acc.balance}"
            )

            # 验证事件链的一致性：每个事件的 after == 下一个事件的 before
            for i in range(len(events) - 1):
                assert events[i].after_balance == events[i + 1].before_balance, (
                    f"事件链断裂: events[{i}].after={events[i].after_balance} "
                    f"!= events[{i + 1}].before={events[i + 1].before_balance}"
                )

            # 验证最后一个事件的 after_balance == 最终余额
            assert events[-1].after_balance == final_acc.balance
