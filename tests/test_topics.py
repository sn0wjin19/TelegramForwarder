import unittest
from types import SimpleNamespace

from sqlalchemy import create_engine, inspect

from enums.enums import PreviewMode
from filters.sender_filter import SenderFilter
from handlers.button.settings_manager import create_settings_text
from handlers.user_handler import _forward_messages
from models.models import Base, ForwardRule
from telethon import functions
from utils.topics import (
    get_forum_topic_id,
    get_target_topic_id,
    topic_send_kwargs,
)


class TopicExtractionTests(unittest.TestCase):
    def test_extracts_reply_to_top_id(self):
        message = SimpleNamespace(
            reply_to=SimpleNamespace(
                forum_topic=True,
                reply_to_top_id=321,
                reply_to_msg_id=654,
            )
        )
        self.assertEqual(get_forum_topic_id(message), 321)

    def test_falls_back_to_topic_root_reply_id(self):
        message = SimpleNamespace(
            reply_to=SimpleNamespace(
                forum_topic=True,
                reply_to_top_id=None,
                reply_to_msg_id=654,
            )
        )
        self.assertEqual(get_forum_topic_id(message), 654)

    def test_rejects_normal_reply(self):
        message = SimpleNamespace(
            reply_to=SimpleNamespace(
                forum_topic=False,
                reply_to_top_id=None,
                reply_to_msg_id=654,
            )
        )
        self.assertIsNone(get_forum_topic_id(message))

    def test_handles_message_without_reply_header(self):
        self.assertIsNone(get_forum_topic_id(SimpleNamespace(reply_to=None)))

    def test_general_topic_is_stored_as_no_topic(self):
        message = SimpleNamespace(
            reply_to=SimpleNamespace(
                forum_topic=True,
                reply_to_top_id=1,
                reply_to_msg_id=1,
            )
        )
        self.assertIsNone(get_forum_topic_id(message))

    def test_explicit_target_never_inherits_current_topic(self):
        message = SimpleNamespace(
            reply_to=SimpleNamespace(
                forum_topic=True,
                reply_to_top_id=321,
                reply_to_msg_id=654,
            )
        )
        self.assertIsNone(get_target_topic_id(message, explicit_target=True))

    def test_implicit_target_inherits_current_topic(self):
        message = SimpleNamespace(
            reply_to=SimpleNamespace(
                forum_topic=True,
                reply_to_top_id=321,
                reply_to_msg_id=654,
            )
        )
        self.assertEqual(
            get_target_topic_id(message, explicit_target=False),
            321,
        )

    def test_send_kwargs_are_backward_compatible(self):
        self.assertEqual(topic_send_kwargs(None), {})
        self.assertEqual(topic_send_kwargs(321), {"reply_to": 321})


class TopicModelTests(unittest.TestCase):
    def test_forward_rule_declares_nullable_target_topic_id(self):
        column = ForwardRule.__table__.columns["target_topic_id"]
        self.assertTrue(column.nullable)

    def test_new_database_contains_target_topic_id(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        columns = {
            item["name"]
            for item in inspect(engine).get_columns("forward_rules")
        }
        self.assertIn("target_topic_id", columns)


class TopicSettingsTextTests(unittest.IsolatedAsyncioTestCase):
    async def test_settings_text_shows_topic_id(self):
        rule = SimpleNamespace(
            id=12,
            source_chat=SimpleNamespace(name="Public Source"),
            target_chat=SimpleNamespace(name="My Forum"),
            target_topic_id=321,
        )
        text = await create_settings_text(rule)
        self.assertIn("目标话题 ID: `321`", text)

    async def test_settings_text_shows_general_without_topic(self):
        rule = SimpleNamespace(
            id=12,
            source_chat=SimpleNamespace(name="Public Source"),
            target_chat=SimpleNamespace(name="My Forum"),
            target_topic_id=None,
        )
        text = await create_settings_text(rule)
        self.assertIn("目标位置: General/主聊天", text)


class RecordingClient:
    def __init__(self):
        self.message_calls = []
        self.file_calls = []

    async def send_message(self, *args, **kwargs):
        self.message_calls.append((args, kwargs))
        return SimpleNamespace(id=1)

    async def send_file(self, *args, **kwargs):
        self.file_calls.append((args, kwargs))
        return SimpleNamespace(id=2)


class TopicBotSenderTests(unittest.IsolatedAsyncioTestCase):
    def make_context(self, topic_id):
        client = RecordingClient()
        rule = SimpleNamespace(
            target_topic_id=topic_id,
            is_preview=PreviewMode.OFF,
            enable_push=True,
        )
        context = SimpleNamespace(
            client=client,
            rule=rule,
            event=SimpleNamespace(message=SimpleNamespace(media=None)),
            sender_info="",
            message_text="hello",
            time_info="",
            original_link="",
            buttons=None,
            media_files=[],
            skipped_media=[],
        )
        return client, context

    async def test_text_message_uses_target_topic(self):
        client, context = self.make_context(321)
        await SenderFilter()._send_text_message(context, -100123, "md")
        self.assertEqual(client.message_calls[0][1]["reply_to"], 321)

    async def test_text_message_without_topic_keeps_old_behavior(self):
        client, context = self.make_context(None)
        await SenderFilter()._send_text_message(context, -100123, "md")
        self.assertNotIn("reply_to", client.message_calls[0][1])

    async def test_single_media_uses_target_topic(self):
        client, context = self.make_context(321)
        context.media_files = ["already-downloaded.jpg"]
        await SenderFilter()._send_single_media(context, -100123, "md")
        self.assertEqual(client.file_calls[0][1]["reply_to"], 321)


class FakeMediaMessage:
    media = object()

    async def download_media(self, _path):
        return "downloaded.jpg"


class TopicBotSenderCoverageTests(TopicBotSenderTests):
    async def test_media_group_uses_target_topic(self):
        client, context = self.make_context(321)
        context.media_group_messages = [FakeMediaMessage()]
        context.forwarded_messages = []
        await SenderFilter()._send_media_group(context, -100123, "md")
        self.assertEqual(client.file_calls[0][1]["reply_to"], 321)

    async def test_oversize_text_notice_uses_target_topic(self):
        client, context = self.make_context(321)
        context.media_files = []
        context.skipped_media = [(None, 20, "large.zip")]
        context.event = SimpleNamespace(
            chat_id=-100999,
            message=SimpleNamespace(id=77, media=None),
        )
        await SenderFilter()._send_single_media(context, -100123, "md")
        self.assertEqual(client.message_calls[0][1]["reply_to"], 321)


class RecordingUserClient:
    def __init__(self):
        self.forward_calls = []
        self.requests = []

    async def get_input_entity(self, value):
        return f"peer:{value}"

    async def forward_messages(self, *args, **kwargs):
        self.forward_calls.append((args, kwargs))

    async def __call__(self, request):
        self.requests.append(request)


class TopicUserForwardTests(unittest.IsolatedAsyncioTestCase):
    async def test_topic_forward_uses_low_level_top_msg_id(self):
        client = RecordingUserClient()
        await _forward_messages(
            client=client,
            target_chat_id=-100123,
            message_ids=[10, 11],
            source_chat_id=-100456,
            target_topic_id=321,
        )
        self.assertEqual(client.forward_calls, [])
        self.assertEqual(len(client.requests), 1)
        request = client.requests[0]
        self.assertIsInstance(
            request,
            functions.messages.ForwardMessagesRequest,
        )
        self.assertEqual(request.top_msg_id, 321)
        self.assertEqual(request.id, [10, 11])

    async def test_non_topic_forward_keeps_high_level_path(self):
        client = RecordingUserClient()
        await _forward_messages(
            client=client,
            target_chat_id=-100123,
            message_ids=[10],
            source_chat_id=-100456,
            target_topic_id=None,
        )
        self.assertEqual(len(client.forward_calls), 1)
        self.assertEqual(client.requests, [])


if __name__ == "__main__":
    unittest.main()
