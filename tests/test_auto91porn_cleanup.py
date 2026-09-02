import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from enums.enums import MessageMode, PreviewMode
from filters.sender_filter import SenderFilter
from utils.auto91porn import clean_auto91porn_caption


CAPTION = (
    "[**🔥🔥🔥更多视频: @example 🔥🔥🔥**](https://example.com/ad)\n"
    "**海边旅行 [第二集][**](https://example.com/video)\n"
    "__作者: #example__\n"
    "__日期: #2026_09_02__\n"
    "__收藏数: 123__\n"
    "__关键字: #旅行 #风景__"
)
TITLE = "海边旅行 [第二集]"


class CaptionCleanupTests(unittest.TestCase):
    def test_removes_promotion_metadata_and_broken_markdown(self):
        self.assertEqual(clean_auto91porn_caption(CAPTION), TITLE)

    def test_handles_raw_caption_and_keyword_spelling(self):
        text = "🔥更多视频：@example\r\n普通标题\r\n收藏数：0\r\n关键词：#测试"
        self.assertEqual(clean_auto91porn_caption(text), "普通标题")

    def test_preserves_title_and_extra_description(self):
        text = "**标题 [1] & <2>**\n更多视频制作技巧\n补充说明"
        self.assertEqual(
            clean_auto91porn_caption(text),
            "标题 [1] & <2>\n更多视频制作技巧\n补充说明",
        )

    def test_removes_title_link_but_keeps_link_text(self):
        self.assertEqual(
            clean_auto91porn_caption("[**旅行日记**](https://example.com/video)"),
            "旅行日记",
        )

    def test_ad_only_caption_can_be_empty_without_dropping_media(self):
        self.assertEqual(clean_auto91porn_caption("更多视频: @example\n收藏数: 0"), "")


class CleanupSenderTests(unittest.IsolatedAsyncioTestCase):
    def make_context(self, rule_id=15):
        return SimpleNamespace(
            rule=SimpleNamespace(
                id=rule_id,
                target_chat=SimpleNamespace(telegram_chat_id="1234567890", name="Test forum"),
                target_topic_id=2,
                message_mode=MessageMode.MARKDOWN,
                is_preview=PreviewMode.OFF,
                enable_only_push=False,
                enable_push=True,
            ),
            client=SimpleNamespace(
                get_entity=AsyncMock(),
                send_message=AsyncMock(),
                send_file=AsyncMock(),
            ),
            event=SimpleNamespace(message=SimpleNamespace(media=None)),
            should_forward=True,
            is_media_group=False,
            media_group_messages=[],
            media_files=[],
            skipped_media=[],
            message_text=CAPTION,
            buttons=[["original ad button"]],
            sender_info="",
            time_info="",
            original_link="",
            errors=[],
        )

    async def test_selected_rule_sends_plain_title_without_buttons_to_same_topic(self):
        context = self.make_context()
        with patch.dict(os.environ, {"AUTO91PORN_CLEANUP_RULE_IDS": " 15, 20 "}):
            self.assertTrue(await SenderFilter()._process(context))
        args, kwargs = context.client.send_message.call_args
        self.assertEqual(args, (1234567890, TITLE))
        self.assertIsNone(kwargs["buttons"])
        self.assertIsNone(kwargs["parse_mode"])
        self.assertEqual(kwargs["reply_to"], 2)

    async def test_selected_rule_keeps_video_file(self):
        context = self.make_context()
        context.media_files = ["video.mp4"]
        with patch.dict(os.environ, {"AUTO91PORN_CLEANUP_RULE_IDS": "15"}), patch(
            "filters.sender_filter.build_send_file_video_kwargs", return_value={}
        ):
            self.assertTrue(await SenderFilter()._process(context))
        args, kwargs = context.client.send_file.call_args
        self.assertEqual(args, (1234567890, "video.mp4"))
        self.assertEqual(kwargs["caption"], TITLE)
        self.assertIsNone(kwargs["buttons"])
        self.assertIsNone(kwargs["parse_mode"])
        self.assertEqual(kwargs["reply_to"], 2)

    async def test_selected_rule_cleans_album_caption(self):
        context = self.make_context()
        context.is_media_group = True
        context.media_group_messages = [
            SimpleNamespace(media=object(), download_media=AsyncMock(return_value="photo.jpg"))
        ]
        with patch.dict(os.environ, {"AUTO91PORN_CLEANUP_RULE_IDS": "15"}):
            self.assertTrue(await SenderFilter()._process(context))
        args, kwargs = context.client.send_file.call_args
        self.assertEqual(args, (1234567890, ["photo.jpg"]))
        self.assertEqual(kwargs["caption"], TITLE)
        self.assertIsNone(kwargs["buttons"])
        self.assertEqual(kwargs["reply_to"], 2)

    async def test_other_rules_are_unchanged(self):
        context = self.make_context(rule_id=14)
        original_buttons = context.buttons
        with patch.dict(os.environ, {"AUTO91PORN_CLEANUP_RULE_IDS": "15"}):
            self.assertTrue(await SenderFilter()._process(context))
        args, kwargs = context.client.send_message.call_args
        self.assertEqual(args[1], CAPTION)
        self.assertIs(kwargs["buttons"], original_buttons)
        self.assertEqual(kwargs["parse_mode"], "Markdown")

    async def test_cleanup_is_opt_in(self):
        context = self.make_context()
        with patch.dict(os.environ, {"AUTO91PORN_CLEANUP_RULE_IDS": ""}):
            self.assertTrue(await SenderFilter()._process(context))
        args, kwargs = context.client.send_message.call_args
        self.assertEqual(args[1], CAPTION)
        self.assertIsNotNone(kwargs["buttons"])


if __name__ == "__main__":
    unittest.main()
