# ILI9341 color TFT driver for MicroPython.
# Uses the ST7789 framebuf driver for drawing and SPI transfers; only the
# initialization sequence and rotation table are ILI9341-specific.
# MIT license; the ST7789 base is from echo-lalia/st7789fbuf.

from st7789 import ST7789, BGR, _DISPLAY_240x320

_ILI9341_INIT = (
    (b"\x01", None, 150),  # software reset
    (b"\xcf", b"\x00\xc1\x30", 0),
    (b"\xed", b"\x64\x03\x12\x81", 0),
    (b"\xe8", b"\x85\x00\x78", 0),
    (b"\xcb", b"\x39\x2c\x00\x34\x02", 0),
    (b"\xf7", b"\x20", 0),
    (b"\xea", b"\x00\x00", 0),
    (b"\xc0", b"\x23", 0),
    (b"\xc1", b"\x10", 0),
    (b"\xc5", b"\x3e\x28", 0),
    (b"\xc7", b"\x86", 0),
    (b"\x3a", b"\x55", 0),  # RGB565
    (b"\xb1", b"\x00\x18", 0),
    (b"\xb6", b"\x08\x82\x27", 0),
    (b"\xf2", b"\x00", 0),
    (b"\x26", b"\x01", 0),
    (
        b"\xe0",
        b"\x0f\x31\x2b\x0c\x0e\x08\x4e\xf1\x37\x07\x10\x03\x0e\x09\x00",
        0,
    ),
    (
        b"\xe1",
        b"\x00\x0e\x14\x03\x11\x07\x31\xc1\x48\x08\x0f\x0c\x31\x36\x0f",
        0,
    ),
    (b"\x11", None, 120),  # sleep out
    (b"\x29", None, 120),  # display on
)


class ILI9341(ST7789):
    def __init__(self, spi, width, height, **kwargs):
        super().__init__(
            spi,
            width,
            height,
            custom_init=_ILI9341_INIT,
            custom_rotations=_DISPLAY_240x320,
            color_order=kwargs.pop("color_order", BGR),
            **kwargs
        )
