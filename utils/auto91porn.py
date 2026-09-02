import re


def clean_auto91porn_caption(text: str) -> str:
    """Keep the title/description, removing auto91Porn's promotion and metadata."""
    # Telegram's source entities can serialize as **title[**](url).
    # Unwrap links before stripping markers, then send the result as plain text.
    text = re.sub(r"\[((?:[^\[\]\n]|\[[^\[\]\n]*\])*)\]\([^\n)]*\)", r"\1", text)
    text = text.replace("**", "").replace("__", "")
    lines = []
    for line in text.splitlines():
        line = line.strip()
        if re.match(r"^(?:🔥\ufe0f?\s*)*更多视频\s*[:：]", line):
            continue
        if re.match(r"^(?:作者|日期|收藏数|关键字|关键词)\s*[:：]", line):
            continue
        lines.append(line)
    return "\n".join(lines).strip()
