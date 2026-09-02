import re
from html import escape

from telethon.extensions import markdown


MARKDOWN_LINK = re.compile(r"\[((?:[^\[\]\n]|\[[^\[\]\n]*\])*)\]\(([^\n)]*)\)")


def _linked_label(label: str, url: str | None) -> str:
    label = escape(label)
    if url and re.match(r"^https?://[^\s]+$", url, re.IGNORECASE):
        return f'<a href="{escape(url, quote=True)}">{label}</a>'
    return label


def clean_auto91porn_caption(text: str) -> str:
    """Return safe Telegram HTML with a linked title and author, minus ads."""
    title = ''
    author = ''
    description = []
    for line in text.splitlines():
        # Extract URLs first: formatting markers must never alter URL queries.
        # Older source entities can serialize as **title[**](url).
        link = MARKDOWN_LINK.search(line)
        url = link.group(2) if link else None
        plain, _ = markdown.parse(MARKDOWN_LINK.sub(r'\1', line))
        plain = plain.replace('**', '').strip()
        if not plain or re.match(r"^(?:🔥\ufe0f?\s*)*更多视频\s*[:：]", plain):
            continue
        if re.match(r"^(?:日期|收藏数|关键字|关键词)\s*[:：]", plain):
            continue
        author_match = re.match(r"^作者\s*[:：]\s*(.*)", plain)
        if author_match:
            if author_match.group(1):
                author = _linked_label(author_match.group(1), url)
        elif not title:
            label = re.sub(r'^标题\s*[:：]\s*', '', plain)
            title = _linked_label(label, url)
        else:
            description.append(escape(plain))

    sections = [f'🎬 <b>{title}</b>'] if title else []
    if description:
        sections.append('\n'.join(description))
    if author:
        sections.append(f'👤 作者 · {author}')
    return '\n\n'.join(sections)
