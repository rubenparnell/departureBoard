from PIL import Image, ImageDraw
from config import Fonts, PRIMARY_COLOUR, SECONDARY_COLOUR
from providers.metro import MetroProvider


def draw_platform_section(
    draw: ImageDraw.ImageDraw,
    width: int,
    start_y: int,
    station_name: str,
    platform: str,
    trains: list[dict],
    fonts: Fonts,
    offset_x: int = 0,
) -> None:
    y = start_y
    draw.text((offset_x + 1, y), f"{station_name}: {platform}", font=fonts.small, fill=SECONDARY_COLOUR)
    y += fonts.small_height

    if not trains:
        y += 2
        for line in ("There are no services", "from this platform"):
            x = offset_x + int(width / 2 - (len(line) * 4 / 2))
            draw.text((x, y), line, font=fonts.small, fill=PRIMARY_COLOUR)
            y += fonts.small_height + 1
        return

    for i, train in enumerate(trains):
        destination = str(train.get("destination", "Unknown"))
        is_long = len(destination) > 15
        display_font = fonts.small if is_long else fonts.regular
        if is_long and i == 0:
            y += 1

        draw.text((offset_x + 1, y), destination, font=display_font, fill=PRIMARY_COLOUR)

        due = str(train.get("dueIn", ""))
        if due in ("0", "-1"):
            due = "Due"

        due_y = y - 1 if is_long else y
        draw.text((offset_x + width - 5 * len(due), due_y), due, font=fonts.regular, fill=PRIMARY_COLOUR)
        y += fonts.regular_size


# Backward-compatible alias
_draw_platform_section = draw_platform_section


def render_metro(width: int, height: int, fonts: Fonts, settings: dict, metro: MetroProvider) -> Image.Image:
    station_code1, platform1 = settings["station1"], settings["platform1"]
    station_code2, platform2 = settings["station2"], settings["platform2"]

    trains1 = metro.get_trains(station_code1, platform1)
    trains2 = metro.get_trains(station_code2, platform2)
    print("Fetched trains")

    image = Image.new("RGB", (width, height), (0, 0, 0))
    draw = ImageDraw.Draw(image)

    _draw_platform_section(
        draw,
        width,
        start_y=1,
        station_name=metro.convert_station_code(station_code1),
        platform=platform1,
        trains=trains1,
        fonts=fonts,
    )

    separator_y = 24
    draw.line((0, separator_y, width, separator_y), fill=PRIMARY_COLOUR, width=1)

    _draw_platform_section(
        draw,
        width,
        start_y=separator_y + 2,
        station_name=metro.convert_station_code(station_code2),
        platform=platform2,
        trains=trains2,
        fonts=fonts,
    )

    return image
