from datetime import datetime
from PIL import Image, ImageDraw

from config import Fonts, PRIMARY_COLOUR, RAIN_COLOUR, SECONDARY_COLOUR
from get_films import get_jamjar_films
from views.common import render_centered_message


class FilmsView:
    def __init__(self):
        self._cache_date = None
        self._cache_data = None

    def _get_films(self):
        today = datetime.now().date()
        if self._cache_date != today:
            self._cache_data = get_jamjar_films()
            self._cache_date = today
        return self._cache_data

    @staticmethod
    def _draw_scrolling_text(
        draw: ImageDraw.ImageDraw,
        width: int,
        y: int,
        text: str,
        font,
        colour,
        scroll_offset: int,
        pause_frames: int,
    ) -> None:
        text_width = int(font.getlength(text))
        if text_width <= width:
            draw.text((0, y), text, font=font, fill=colour)
            return

        max_scroll = text_width - width
        total_cycle = pause_frames + max_scroll + pause_frames
        scroll_pos = scroll_offset % total_cycle

        if scroll_pos < pause_frames:
            x = 0
        elif scroll_pos < pause_frames + max_scroll:
            x = -(scroll_pos - pause_frames)
        else:
            x = -max_scroll
        draw.text((x, y), text, font=font, fill=colour)

    def render(self, width: int, height: int, fonts: Fonts, scroll_offset: int = 0, page: int = 0) -> Image.Image:
        film_data = self._get_films()
        if not film_data:
            return render_centered_message(width, height, fonts, ["No films found"])

        image = Image.new("RGB", (width, height), (0, 0, 0))
        draw = ImageDraw.Draw(image)

        pause_frames = 40
        films_per_page = max(1, height // 6 // 2)

        films = list(film_data.items())
        total_pages = max(1, (len(films) + films_per_page - 1) // films_per_page)
        page = page % total_pages

        start = page * films_per_page
        visible_films = films[start : start + films_per_page]

        y = 0
        for title, times in visible_films:
            self._draw_scrolling_text(draw, width, y, title, fonts.small, PRIMARY_COLOUR, scroll_offset, pause_frames)
            y += 6
            times_str = ", ".join(times)
            self._draw_scrolling_text(draw, width, y, times_str, fonts.small, SECONDARY_COLOUR, scroll_offset, pause_frames)
            y += 6

        draw.text((width - 4 * 3, height - 5), f"{page + 1}/{total_pages}", font=fonts.small, fill=RAIN_COLOUR)
        return image
