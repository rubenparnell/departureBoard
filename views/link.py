import qrcode
from PIL import Image, ImageDraw
from config import Fonts, PRIMARY_COLOUR, SECONDARY_COLOUR


def render_link(width: int, height: int, fonts: Fonts, dashboard_url: str, board_id: str) -> Image.Image:
    url = f"{dashboard_url}/addBoard/{board_id}"

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=1,
        border=0,
    )
    qr.add_data(url)
    qr.make(fit=True)

    qr_img = qr.make_image(fill_color="white", back_color="black").convert("RGB")
    background = Image.new("RGB", (width, height), (0, 0, 0))
    background.paste(qr_img, (0, 7))

    draw = ImageDraw.Draw(background)
    draw.text((0, 0), "To change board settings:", font=fonts.small, fill=SECONDARY_COLOUR)
    draw.text((34, 6), "Scan QR or visit:", font=fonts.small, fill=SECONDARY_COLOUR)

    short_url = url.replace("https://", "").replace("http://", "")
    chunks = [short_url[i : i + 15] for i in range(0, len(short_url), 15)]
    y = 12
    for chunk in chunks:
        draw.text((34, y), chunk, font=fonts.small, fill=PRIMARY_COLOUR)
        y += 6

    return background
