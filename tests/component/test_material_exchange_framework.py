"""在内存控制器回放日服活动兑换。样本仅保留标题、次数、价格、滚轮、滑条和按钮。"""
import json
import time
import unittest

import cv2
import numpy as np
from maa.tasker import Tasker

from test_formation_framework import MemoryController, ROOT
from test_main_story_framework import FrameworkResources
from material_exchange_action import MaterialExchange


def put(frame, name, x, y):
    path = ROOT / "tests/fixtures/material_exchange" / f"jp_{name}.png"
    part = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    h, w = part.shape[:2]
    frame[y:y+h, x:x+w] = part


def screens():
    blank = np.zeros((720, 1280, 3), np.uint8)
    top = blank.copy()
    put(top, "list", 744, 176)

    def page(thumb_y, first, second):
        frame = top.copy()
        frame[237:288, 1242:] = 0
        frame[thumb_y-26:thumb_y+25, 1242:] = top[237:288, 1242:]
        for name, y in ((first, 246), (second, 433)):
            if name:
                put(frame, name, 744, y)
        return frame

    direct, quantity, receipt = blank.copy(), blank.copy(), blank.copy()
    put(direct, "direct", 348, 164)
    put(quantity, "quantity", 328, 100)
    put(receipt, "close", 499, 523)
    maximum = quantity.copy()
    put(maximum, "maximum", 400, 298)
    # 同一屏上下行的横线边缘不同。第二行曾漏匹配并被 OCR 识别为 0000。
    unlimited = page(378, "unlimited", "unlimited")
    put(unlimited, "unlimited_shifted", 963, 554)
    unavailable = page(418, "sold", "unavailable")
    # 最后一屏第一行与上屏重叠，仍不可兑换。第二行同名，但支付道具由饼干变为铃铛。
    bottom = page(574, "unavailable", "unavailable")
    bottom[525:593, 1038:1224] = top[338:406, 1038:1224]
    alternate = direct.copy()
    alternate[165:209, 475:905] = unavailable[433:477, 750:1180]
    disabled = alternate.copy()
    put(disabled, "disabled", 692, 453)
    return {
        "top": top, "direct": direct, "receipt": receipt, "blank": blank,
        "one_left": page(263, "sold", None), "quantity": quantity, "maximum": maximum,
        "sold_out": page(263, "sold", "sold"), "unlimited": unlimited, "unavailable": unavailable,
        "disabled": disabled, "alternate": alternate, "bottom": bottom,
        "finished": page(574, "unavailable", "unlimited"),
    }


class ExchangeController(MemoryController):
    def __init__(self, frames, route):
        super().__init__(frames["bottom"])
        self.images = frames
        self.route = route
        self.events = []
        self.pending = []

    def screencap(self):
        if self.pending:
            return self.images[self.pending.pop(0)].copy()
        return super().screencap()

    def advance(self, *event):
        i = len(self.events)
        self.events.append(event)
        if self.pending or i >= len(self.route):
            return False
        _, *pending, next_page = self.route[i]
        self.pending = pending
        self.image = self.images[next_page]
        return True

    click = swipe = advance


class MaterialExchangeFrameworkTests(FrameworkResources, unittest.TestCase):
    def test_limited_items_and_disabled_overlap(self):
        # 每步为预期手势、若干过渡画面和下一页。拉满前与提交后故意保留旧画面并插入黑屏。
        second, confirm, close = (868, 500), (811, 488), (640, 560)
        scroll = (992, 581, 992, 403, 650)
        route = [
            ((1261, 574, 1261, 210, 650), "top"),
            ((868, 314), "direct"), (confirm, "receipt"), (close, "one_left"),
            (second, "blank", "quantity"),
            ((640, 328, 1275, 328, 1000), "quantity", "blank", "maximum"),
            ((811, 597), "maximum", "blank", "receipt"), (close, "sold_out"),
            (scroll, "unlimited"), (scroll, "unavailable"), (second, "disabled"), ((468, 488), "unavailable"),
            (scroll, "bottom"), (second, "alternate"), (confirm, "receipt"), (close, "finished"),
        ]
        frames = screens()
        controller = ExchangeController(frames, route)
        resource = self.resource("jp")
        self.assertTrue(resource.register_custom_action("MaterialExchange", MaterialExchange()))
        self.assertTrue(controller.post_connection().wait().succeeded)
        tasker = Tasker()
        self.assertTrue(tasker.bind(resource, controller))
        nodes = json.loads((ROOT / "assets/resource/base/pipeline/素材兑换.json").read_text("utf-8"))
        override = {name: dict(pre_delay=0, post_delay=0, rate_limit=10) for name in nodes}
        try:
            job = tasker.post_task("素材兑换", override)
            deadline = time.monotonic() + 20
            while not job.status.done and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertTrue(job.status.succeeded, controller.events)
            self.assertIs(controller.image, frames["finished"])
            self.assertEqual(controller.inputs, 0)
        finally:
            tasker.post_stop().wait()

        events = controller.events
        self.assertEqual(len(events), len(route), events)
        for event, (expected, *_) in zip(events, route):
            self.assertEqual(len(event), len(expected))
            for actual, target in zip(event, expected):
                self.assertAlmostEqual(actual, target, delta=3, msg=(event, expected))
