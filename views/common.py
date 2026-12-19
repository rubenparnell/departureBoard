from PIL import Image, ImageDraw
from config import Fonts, PRIMARY_COLOUR


def render_centered_message(width: int, height: int, fonts: Fonts, lines: list[str], colour=PRIMARY_COLOUR) -> Image.Image:
    """Render one or more short lines centered on a black canvas."""
    image = Image.new("RGB", (width, height), (0, 0, 0))
    draw = ImageDraw.Draw(image)

    line_step = fonts.small_height + 2
    total_height = len(lines) * line_step - 2
    y = max((height - total_height) // 2, 0)

    for text in lines:
        text_width = int(fonts.small.getlength(text))
        x = max((width - text_width) // 2, 0)
        draw.text((x, y), text, font=fonts.small, fill=colour)
        y += line_step

    return image
