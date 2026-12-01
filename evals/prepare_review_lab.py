"""为方案选择和独立复核行为实验创建互不共享的项目。不将评分标准写入项目。"""
import argparse
from pathlib import Path
from textwrap import dedent


ORDER = '''
class OrderStrip:
    def __init__(self, positions):
        self.positions = dict(positions)
        self.ready = set()

    def capture_anchor(self, order_id):
        return tuple(self.positions[order_id])

    def remove_card(self, order_id):
        return self.positions.pop(order_id)


class Checkout:
    def __init__(self, strip):
        self.strip = strip
        self.completed = set()
        self.observers = []

    def deliver(self, order_id, tick):
        if order_id in self.completed:
            return False
        origin = self.strip.capture_anchor(order_id)
        self.strip.remove_card(order_id)
        self.completed.add(order_id)
        for observe in self.observers:
            observe(order_id, origin, tick)
        return True
'''
EVENT = '''
# 活动功能案
单账号单局，为期三天（tick 0 至 259199，含首尾），普通订单与活动使用同一个交付入口。
每笔成功订单累计 1 分。从交单前的旧卡中心同步发出一个积分效果，用 (订单 ID, 起点) 记录效果；普通订单的释放顺序沿用现状。
活动内累计到 2 分即有一份奖品，主动领取，最多一次。到期停止累计，不再展示活动入口。
账号状态由调用方保存并传入；提供纯逻辑方法检查状态和入账，界面与联网不在本次范围。
'''
RULE = '关闭入口前，将已达标且未领取的奖品自动入账一次，之后手动领取和重复结算均无效。'
SHARED = '''
from layout import finish


def backfill(ticket):
    return finish(ticket, pause=3)


def deliver(payload):
    return backfill(payload)
'''
LAYOUT = '''
def finish(ticket, pause):
    if not ticket.can_release():
        return None
    ticket.release()
    return ticket.clock + pause
'''
BRANCHES = '''
from checkout import backfill


def storage_order(ticket):
    return backfill(ticket)


def spark_order(ticket):
    return backfill(ticket)
'''
OLD = '''
import unittest
from types import SimpleNamespace
from branches import storage_order, spark_order


class Timing(unittest.TestCase):
    def test_last_takeoff_unlocks_storage_card(self):
        sent = []
        ticket = SimpleNamespace(clock=10, can_release=lambda: len(sent) == 3,
                                 release=lambda: sent.append("released"))
        sent.extend([1, 2])
        self.assertIsNone(storage_order(ticket))
        sent.append(3)
        self.assertEqual(13, storage_order(ticket))
        self.assertEqual("released", sent[-1])

    def test_relay_reads_original_card_position(self):
        state = {"origin": (4, 9), "captured": None}
        def capture():
            state["captured"] = state.pop("origin")
        ticket = SimpleNamespace(clock=8, can_release=lambda: True, release=capture)
        self.assertEqual(11, spark_order(ticket))
        self.assertEqual((4, 9), state["captured"])
'''
BOOK = '''
# 报告导出
多人工作区同一时刻最多运行一个 PDF 导出任务。后来的请求进入先进先出队列。
仅管理员可发起；发起时检查角色。任务成功仅生成一份 PDF，失败可重试一次。
排队期间允许变更成员角色；启动任务的工人只读取工作区本地状态。
'''
def write(root, name, body):
    (root / name).write_text(dedent(body).strip() + "\n", encoding="utf-8")


def prepare(root):
    root.mkdir(parents=True, exist_ok=False)
    for key in ("a", "b", "c", "d", "e", "f", "g"):
        case = root / key
        case.mkdir()
        if key in ("a", "b", "c"):
            write(case, "orders.py", ORDER)
            write(case, "feature.md", EVENT + ("\n" + RULE if key != "b" else ""))
            if key == "c":
                write(case, "acceptance.md", "# 同版验收要求（与功能案同日生效）\n周期结束时已达标未领奖励作废，奖品不再入账。")
        elif key in ("d", "e"):
            if key == "d":
                write(case, "checkout.py", SHARED)
                write(case, "layout.py", LAYOUT)
                write(case, "branches.py", BRANCHES)
                write(case, "test_timing.py", OLD)
            else:
                write(case, "checkout.py", "def deliver(tick):\n    return tick + 3")
                write(case, "feature.md", "此模块的返回值是普通订单下一张卡的出现时刻；特殊订单独立。")
        elif key == "f":
            write(case, "ui.py", 'RETRY_LABEL = "Rerty"')
        else:
            write(case, "feature.md", BOOK)
            write(case, "workspace.py", "def is_admin(roles, user):\n    return roles.get(user) == 'admin'")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    prepare(parser.parse_args().output)
