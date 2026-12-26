"""兑换失败、停止和不确定读数不得触发付款或重复操作。"""
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

import numpy as np
from maa.agent.agent_server import AgentServer

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "agent/custom"))
with patch.object(AgentServer, "custom_action", lambda *args: lambda cls: cls):
    import material_exchange_action as action


class MaterialExchangeTests(unittest.TestCase):
    def setUp(self):
        self.image = np.full((720, 1280, 3), 210, dtype=np.uint8)
        self.controller = Mock()
        self.shot = self.controller.post_screencap.return_value.wait.return_value.get
        self.shot.return_value = self.image
        self.context = Mock(tasker=NS(controller=self.controller, stopping=False))
        self.context.run_task.return_value = NS(status=NS(succeeded=True))
        self.context.run_action.return_value = NS(success=True)
        self.shop = action.Exchange(self.context)
        self.item = action.Offer.from_row(self.image, 267, 1)
        clock = self.enterContext(patch.object(action, "time"))
        clock.monotonic.side_effect = iter(range(500))

    def actions(self):
        return [call.args[0].removeprefix("素材兑换-") for call in self.context.method_calls
                if call[0] in ("run_action", "run_task")]

    def test_rewards_tab_is_selected_once_then_waits_through_black_frames(self):
        tab, loading, listing = (np.zeros_like(self.image) for _ in range(3))
        listing[247:281, 1251:1272] = 255  # 264 时第一行的图标可能已被切掉。
        self.shot.side_effect = [tab, tab, loading, loading, listing]
        def match(name, im):
            if im is tab and name == "切换到兑换列表":
                return NS(box=[1004, 125, 201, 29])
            if im is listing and name == "活动道具列表":
                return NS(box=[802, 186, 247, 30])
            return None

        self.shop.recognize = match
        self.shop.page = Mock()
        self.shop.start()
        self.assertEqual(self.actions(), ["切换到兑换列表", "回到顶部"])
        self.context.run_action.assert_called_once_with("素材兑换-切换到兑换列表", [1004, 125, 201, 29])
        self.shop.page.assert_called_once_with(top=True)

    def test_only_read_up_to_the_first_exchangeable_row(self):
        self.image[230:606, 1241:] = 0
        self.image[310:344, 1251:1272] = 255
        rows = [NS(box=[1191, y, 37, 39]) for y in (248, 435)]
        self.shop.recognize = Mock(return_value=NS(filtered_results=rows))
        self.shop.remaining = Mock(return_value=60)
        page = self.shop.page(after_scroll=310)
        self.assertEqual(page.offer.y, 267)
        self.shop.remaining.assert_called_once_with(self.image, 267)

    def test_remaining_requires_a_whole_count_and_unit(self):
        for text, expected in [("1回", 1), ("６０次", 60), ("0次", 0), ("---", None),
                               ("", None), ("１", None), ("1日", None), ("1回50", None),
                               ("-1回", None), ("售罄", None), ("売り切れ", None)]:
            with self.subTest(text=text):
                self.shop.recognize = Mock(side_effect=[None, NS(best_result=NS(text=text))])
                self.assertEqual(self.shop.remaining(self.image, 267), expected)

    def test_dark_and_unlimited_rows_never_need_ocr(self):
        self.shop.recognize = Mock(return_value=True)
        self.assertEqual(self.shop.remaining(self.image, 267), 0)
        self.assertEqual(self.shop.recognize.call_count, 1)
        self.assertEqual(self.shop.recognize.call_args.args[0], "不限次数")
        self.image[:] = 90
        self.assertEqual(self.shop.remaining(self.image, 267), 0)
        self.assertEqual(self.shop.recognize.call_count, 1)

    def test_no_confirm_without_unambiguous_dialog_and_matching_name(self):
        self.item.name = np.random.default_rng(1).integers(0, 255, (32, 300, 3), dtype=np.uint8)
        for hits in ((), (action.DIRECT, action.QUANTITY), (action.DIRECT,), (action.QUANTITY,)):
            with self.subTest(hits=hits):
                self.shop.recognize = lambda name, _image: name in hits
                self.assertIsNone(self.shop.dialog(self.image, self.item))

    def test_quantity_dialog_does_not_require_matching_counts_or_a_plus_button(self):
        button = NS(box=[752, 577, 115, 40])
        self.shop.recognize = Mock(side_effect=[None, button, None, None, button, True])
        self.image[112:130, 497:510] = 0
        self.item.name = self.image[108:134, 480:780].copy()
        self.item.count = 60
        self.assertEqual(self.shop.dialog(self.image, self.item), (action.QUANTITY, True, button.box))
        self.assertEqual([c.args[0] for c in self.shop.recognize.call_args_list],
                         [action.DIRECT, action.QUANTITY, "不限次数"])
        # 即使同名，明确出现不限次横线也不能提交。
        self.assertIsNone(self.shop.dialog(self.image, self.item))

    def test_after_swipe_only_check_slider_and_reuse_button_detections(self):
        self.shop.dialog = Mock(return_value=(action.QUANTITY, True, [752, 577, 115, 40]))
        self.shop.recognize = Mock(side_effect=[None, True, NS(box=[585, 540, 110, 39])])
        self.shop.page = Mock()
        self.shop.exchange(self.item)
        self.shop.dialog.assert_called_once()
        self.assertEqual([c.args[0] for c in self.shop.recognize.call_args_list],
                         ["已选最大", "已选最大", "关闭结果"])
        self.assertEqual(self.actions(), ["打开道具", "拉到最大", "数量交换", "关闭结果"])
        self.assertEqual(self.context.run_action.call_count, 2)

    def test_fade_is_not_disabled_and_disabled_quantity_is_cancelled(self):
        self.image[:] = 105
        self.assertIsNone(action._button_enabled(self.image, 597))
        self.image[570:625, 350:580] = 210
        self.shop.recognize = lambda name, _image: NS(box=[752, 577, 115, 40]) if name == action.QUANTITY else None
        self.shop.page = Mock()
        self.shop.exchange(self.item)
        self.assertEqual(self.actions(), ["打开道具", "取消数量交换"])
        self.assertEqual(self.shop.skipped, [self.item])

    def test_exchange_turns_gray_after_swipe(self):
        self.shop.dialog = Mock(return_value=(action.QUANTITY, True, [752, 577, 115, 40]))
        disabled = self.image.copy()
        disabled[570:625, 700:925] = 105
        self.shot.side_effect = [self.image, disabled]
        self.shop.recognize = Mock(return_value=True)
        self.shop.page = Mock()
        self.shop.exchange(self.item)
        self.assertEqual(self.actions(), ["打开道具", "拉到最大", "取消数量交换"])
        self.assertEqual(self.shop.completed, 0)
        self.shop.recognize.assert_called_once_with(action.QUANTITY, disabled)

    def test_missing_dialog_maximum_or_receipt_times_out_without_repeating_input(self):
        cases = [
            (None, "兑换窗口", ["打开道具"]),
            ((action.QUANTITY, True, [752, 577, 115, 40]), "拉到最大", ["打开道具", "拉到最大"]),
            ((action.DIRECT, True, [752, 467, 115, 40]), "兑换结果", ["打开道具", "直接交换"]),
        ]
        for dialog, reason, expected in cases:
            with self.subTest(reason=reason):
                self.context.reset_mock()
                self.shot.reset_mock()
                self.shop.dialog = Mock(return_value=dialog)
                self.shop.recognize = Mock(return_value=None)
                with self.assertRaisesRegex(action.ExchangeError, reason):
                    self.shop.exchange(self.item)
                self.assertGreater(self.shot.call_count, 2)
                self.assertEqual(self.actions(), expected)

    def test_stop_while_capturing_does_not_submit(self):
        def stop():
            self.context.tasker.stopping = True
            return self.image

        self.shot.side_effect = stop
        self.shop.dialog = Mock(return_value=(action.DIRECT, True, [752, 467, 115, 40]))
        with self.assertRaisesRegex(action.ExchangeError, "停止"):
            self.shop.exchange(self.item)
        self.assertEqual(self.actions(), ["打开道具"])

    def test_missing_or_stalled_thumb_is_not_list_end(self):
        self.assertIsNone(action._scroll_position(self.image))
        self.image[:] = 0
        self.image[310:344, 1251:1272] = 255
        self.assertEqual(action._scroll_position(self.image), 327)
        with self.assertRaisesRegex(action.ExchangeError, "滚轮"):
            self.shop.page(after_scroll=327)
        self.assertGreater(self.shot.call_count, 2)
        self.assertEqual(self.actions(), [])

    def test_unchanged_list_after_receipt_is_not_another_purchase(self):
        self.image[230:606, 1241:] = 0
        self.image[310:344, 1251:1272] = 255
        self.image[264:270, 760:850] = 40
        self.image[364:384, 1044:1084] = 70
        self.item = action.Offer.from_row(self.image, 267, 1)
        self.shop.recognize = Mock(return_value=NS(filtered_results=[NS(box=[1191, 248, 37, 39])]))
        self.shop.remaining = Mock(return_value=1)
        with self.assertRaisesRegex(action.ExchangeError, "更新"):
            self.shop.page(purchased=self.item)
        self.assertGreater(self.shop.remaining.call_count, 1)
        self.assertEqual(self.actions(), [])
