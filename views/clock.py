from datetime import datetime
from PIL import Image, ImageDraw
from config import Fonts, PRIMARY_COLOUR


def render_clock(width: int, height: int, fonts: Fonts) -> Image.Image:
    now = datetime.now()
    time_text = now.strftime("%H:%M:%S")
    date_text = now.strftime("%a %d %b")

    image = Image.new("RGB", (width, height), (0, 0, 0))
    draw = ImageDraw.Draw(image)

    time_width = fonts.large.getlength(time_text)
    time_x = (width - time_width) // 2
    time_y = (height // 2) - 10
    draw.text((time_x, time_y), time_text, font=fonts.large, fill=PRIMARY_COLOUR)

    date_width = fonts.small.getlength(date_text)
    date_x = (width - date_width) // 2
    draw.text((date_x, time_y + 18), date_text, font=fonts.small, fill=(3, 9, 182))

    return image
