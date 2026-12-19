import os
from typing import Callable, Optional
from PIL import Image


class MockDisplay:
    """In-memory / PNG-file display backend for testing without Raspberry Pi hardware."""

    def __init__(self, width: int = 96, height: int = 48, output_path: Optional[str] = None):
        self.width = width
        self.height = height
        self._brightness = 100
        self.led_is_on = False
        self.last_image: Optional[Image.Image] = None
        self._output_path = output_path or os.getenv("MOCK_DISPLAY_OUT")
        self._on_button_press: Optional[Callable[[], None]] = None

    @property
    def brightness(self) -> int:
        return self._brightness

    @brightness.setter
    def brightness(self, value: int) -> None:
        self._brightness = max(0, min(100, int(value)))

    def set_image(self, image: Image.Image) -> None:
        rgb = image.convert("RGB")
        self.last_image = rgb
        if self._output_path:
            rgb.save(self._output_path)

    def clear(self) -> None:
        self.last_image = Image.new("RGB", (self.width, self.height), (0, 0, 0))

    def led_on(self) -> None:
        self.led_is_on = True

    def led_off(self) -> None:
        self.led_is_on = False

    def bind_button(self, callback: Callable[[], None]) -> None:
        self._on_button_press = callback

    def simulate_button_press(self) -> None:
        if self._on_button_press:
            self._on_button_press()


class HardwareDisplay:
    """Raspberry Pi RGB LED Matrix + GPIO button/LED hardware backend."""

    def __init__(self):
        from rgbmatrix import RGBMatrix, RGBMatrixOptions
        from gpiozero import LED, Button

        options = RGBMatrixOptions()
        options.rows = 48
        options.cols = 96
        options.chain_length = 1
        options.parallel = 1
        options.hardware_mapping = "regular"
        options.brightness = 100
        options.pwm_lsb_nanoseconds = 130
        options.pwm_bits = 11
        options.gpio_slowdown = 2
        options.disable_hardware_pulsing = True
        options.drop_privileges = False

        # Initialize GPIO before RGBMatrix so pin factories can be loaded safely
        self._button = Button(21, bounce_time=0.2)
        self._led = LED(26)
        self._matrix = RGBMatrix(options=options)

    @property
    def width(self) -> int:
        return self._matrix.width

    @property
    def height(self) -> int:
        return self._matrix.height

    @property
    def brightness(self) -> int:
        return self._matrix.brightness

    @brightness.setter
    def brightness(self, value: int) -> None:
        self._matrix.brightness = max(0, min(100, int(value)))

    def set_image(self, image: Image.Image) -> None:
        self._matrix.SetImage(image.convert("RGB"))

    def clear(self) -> None:
        self._matrix.Clear()

    def led_on(self) -> None:
        self._led.on()

    def led_off(self) -> None:
        self._led.off()

    def bind_button(self, callback: Callable[[], None]) -> None:
        self._button.when_pressed = callback


def create_display(mock: bool = False):
    if mock:
        return MockDisplay()
    return HardwareDisplay()
