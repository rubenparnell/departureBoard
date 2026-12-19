import math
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


def render_loading(
    width: int,
    height: int,
    fonts: Fonts,
    label: str = "Loading...",
    frame: int = 0,
    colour=PRIMARY_COLOUR,
) -> Image.Image:
    """Render a compact animated dot-ring loading spinner with a short label."""
    image = Image.new("RGB", (width, height), (0, 0, 0))
    draw = ImageDraw.Draw(image)

    num_dots = 8
    radius = 8
    cx = width // 2
    cy = (height // 2) - 5

    for i in range(num_dots):
        angle = (2 * math.pi * i) / num_dots
        dx = cx + math.cos(angle) * radius
        dy = cy + math.sin(angle) * radius

        # Compute trailing brightness relative to the active head dot
        distance = (frame - i) % num_dots
        intensity = max(0.12, 1.0 - (distance / num_dots) * 0.92)
        dot_colour = tuple(int(c * intensity) for c in colour)
        dot_r = 2 if distance == 0 else 1

        draw.ellipse((dx - dot_r, dy - dot_r, dx + dot_r, dy + dot_r), fill=dot_colour)

    text_width = int(fonts.small.getlength(label))
    text_x = max((width - text_width) // 2, 0)
    text_y = min(height - fonts.small_height - 2, cy + radius + 5)
    draw.text((text_x, text_y), label, font=fonts.small, fill=colour)

    return image
