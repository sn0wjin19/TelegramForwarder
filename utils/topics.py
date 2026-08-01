from typing import Optional


def get_forum_topic_id(message) -> Optional[int]:
    reply = getattr(message, "reply_to", None)
    if reply is None or not getattr(reply, "forum_topic", False):
        return None

    # General is treated as topic id 1 by Telegram clients; store as no-topic
    # so existing send paths (no reply_to) keep landing in General/main chat.
    topic_id = (
        getattr(reply, "reply_to_top_id", None)
        or getattr(reply, "reply_to_msg_id", None)
    )
    return None if topic_id in (None, 1) else topic_id


def get_target_topic_id(message, explicit_target: bool) -> Optional[int]:
    if explicit_target:
        return None
    return get_forum_topic_id(message)


def topic_send_kwargs(topic_id: Optional[int]) -> dict:
    if topic_id is None:
        return {}
    return {"reply_to": topic_id}
