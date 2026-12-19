from PIL import Image, ImageDraw
from config import Fonts, PRIMARY_COLOUR, RAIN_COLOUR
from providers.messages import MessagesProvider


def _wrap_messages_for_pages(
    messages_data: list[dict],
    lines_per_page: int = 8,
    normal_width: int = 24,
    last_line_width: int = 21,
) -> list[tuple[str, str]]:
    """
    Wrap messages word-by-word while tracking the exact output line index so that
    every bottom line of a page reserves space for the '1/2' page indicator.
    """
    all_lines: list[tuple[str, str]] = []

    for message in messages_data:
        text = str(message.get("text", "")).strip()
        colour = message.get("colour") or PRIMARY_COLOUR
        if not text:
            continue

        words = text.split()
        current_line = ""

        def current_limit() -> int:
            return last_line_width if (len(all_lines) + 1) % lines_per_page == 0 else normal_width

        for word in words:
            limit = current_limit()
            if not current_line:
                # Break overly long single words so they don't overflow
                while len(word) > limit:
                    all_lines.append((word[:limit], colour))
                    word = word[limit:]
                    limit = current_limit()
                current_line = word
            elif len(current_line) + 1 + len(word) <= limit:
                current_line = f"{current_line} {word}"
            else:
                all_lines.append((current_line, colour))
                limit = current_limit()
                while len(word) > limit:
                    all_lines.append((word[:limit], colour))
                    word = word[limit:]
                    limit = current_limit()
                current_line = word

        if current_line:
            all_lines.append((current_line, colour))

    return all_lines


def render_messages(
    width: int,
    height: int,
    fonts: Fonts,
    provider: MessagesProvider,
    page: int = 0,
    lines_per_page: int = 8,
) -> tuple[Image.Image, bool]:
    messages_data = provider.get_messages()

    image = Image.new("RGB", (width, height), (0, 0, 0))
    draw = ImageDraw.Draw(image)

    all_lines = _wrap_messages_for_pages(messages_data, lines_per_page=lines_per_page)
    total_pages = max(1, (len(all_lines) + lines_per_page - 1) // lines_per_page)
    page = min(page, total_pages - 1)

    start = page * lines_per_page
    visible_lines = all_lines[start : start + lines_per_page]

    y = 0
    for line, colour in visible_lines:
        draw.text((0, y), line, font=fonts.small, fill=colour)
        y += 6

    page_text = f"{page + 1}/{total_pages}"
    bbox = draw.textbbox((0, 0), page_text, font=fonts.small)
    text_width = bbox[2] - bbox[0]
    draw.text((width - text_width, height - 6), page_text, font=fonts.small, fill=RAIN_COLOUR)

    return image, (page + 1) < total_pages
