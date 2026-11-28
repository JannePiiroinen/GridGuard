import io

from PIL import Image

from ggengine.superres import upsample


def test_upsample_enlarges_four_times_and_keeps_transparency():
    im = Image.new("RGBA", (5, 3), (10, 120, 30, 255))
    im.putpixel((0, 0), (0, 0, 0, 0))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    png, w, h = upsample(buf.getvalue(), 4)
    assert (w, h) == (20, 12)
    with Image.open(io.BytesIO(png)) as out:
        assert out.mode == "RGBA" and out.size == (20, 12)
        assert out.getpixel((0, 0))[3] < 255
