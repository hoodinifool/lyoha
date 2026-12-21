"""Превью лиц: каждое в размере экрана робота (96 px) на тёмном и светлом фоне + крупно."""
import sys, os
from PIL import Image, ImageDraw
src, out = sys.argv[1], sys.argv[2]
size = int(sys.argv[3]) if len(sys.argv) > 3 else 96
files = sorted(f for f in os.listdir(src) if f.endswith(".png"))
cell_w, cell_h = 260, 150
cols = min(len(files), int(sys.argv[4]) if len(sys.argv) > 4 else 3)
rows = (len(files) + cols - 1) // cols
sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (30, 30, 30))
dr = ImageDraw.Draw(sheet)
for i, f in enumerate(files):
    im = Image.open(os.path.join(src, f)).convert("RGBA")
    bbox = im.getchannel("A").point(lambda a: 255 if a > 40 else 0).getbbox() or (0, 0, *im.size)
    im = im.crop(bbox)
    side = max(im.size)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0)); sq.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    small = sq.resize((size, size), Image.LANCZOS)
    x, y = (i % cols) * cell_w, (i // cols) * cell_h
    dark = Image.new("RGBA", (size + 10, size + 10), (0, 0, 0, 255)); dark.alpha_composite(small, (5, 5))
    light = Image.new("RGBA", (size + 10, size + 10), (255, 255, 255, 255)); light.alpha_composite(small, (5, 5))
    sheet.paste(dark.convert("RGB"), (x + 15, y + 10)); sheet.paste(light.convert("RGB"), (x + 30 + size, y + 10))
    dr.text((x + 15, y + size + 22), f[:-4], fill=(230, 230, 230))
sheet.save(out)
print("saved", out, sheet.size)
