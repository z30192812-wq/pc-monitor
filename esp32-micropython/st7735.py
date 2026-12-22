# ST7735 color TFT driver for MicroPython.
# Uses the ST7789 framebuf driver for drawing and SPI transfers; only the
# initialization sequence and rotations are ST7735-specific.
# MIT license; the ST7789 base is from echo-lalia/st7789fbuf.

from st7789 import ST7789, BGR

_ST7735_INIT = (
    (b"\x01", None, 150),  # software reset
    (b"\x11", None, 150),  # sleep out
    (b"\xb1", b"\x01\x2c\x2d", 0),  # frame rate 1
    (b"\xb2", b"\x01\x2c\x2d", 0),  # frame rate 2
    (b"\xb3", b"\x01\x2c\x2d\x01\x2c\x2d", 0),  # frame rate 3
    (b"\xb4", b"\x07", 0),  # inversion control
    (b"\xc0", b"\xa2\x02\x84", 0),  # power control 1
    (b"\xc1", b"\xc5", 0),  # power control 2
    (b"\xc2", b"\x0a\x00", 0),  # power control 3
    (b"\xc3", b"\x8a\x2a", 0),  # power control 4
    (b"\xc4", b"\x8a\xee", 0),  # power control 5
    (b"\xc5", b"\x0e", 0),  # VCOM control 1
    (b"\x20", None, 0),  # inversion off
    (b"\x3a", b"\x05", 0),  # 16-bit RGB565
    (
        b"\xe0",
        b"\x02\x1c\x07\x12\x37\x32\x29\x2d\x29\x25\x2b\x39\x00\x01\x03\x10",
        0,
    ),
    (
        b"\xe1",
        b"\x03\x1d\x07\x06\x2e\x2c\x29\x2d\x2e\x2e\x37\x3f\x00\x00\x02\x10",
        0,
    ),
    (b"\x29", None, 100),  # display on
)

_DISPLAY_128x160 = (
    (0x00, 128, 160, 0, 0, False),
    (0x60, 160, 128, 0, 0, False),
    (0xc0, 128, 160, 0, 0, False),
    (0xa0, 160, 128, 0, 0, False),
)


class ST7735(ST7789):
    def __init__(self, spi, width, height, **kwargs):
        super().__init__(
            spi,
            width,
            height,
            custom_init=_ST7735_INIT,
            custom_rotations=_DISPLAY_128x160,
            color_order=kwargs.pop("color_order", BGR),
            **kwargs
        )
