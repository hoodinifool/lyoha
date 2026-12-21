"""raw 1024px -> чистый пиксель-арт: общая рамка, жёсткая альфа, сетка GRIDxGRID, увеличение до OUT_SIZE без сглаживания."""
import os, sys
from PIL import Image
src, dst = sys.argv[1], sys.argv[2]
GRID = int(sys.argv[3]) if len(sys.argv) > 3 else 48
OUT_SIZE = int(sys.argv[4]) if len(sys.argv) > 4 else 96
os.makedirs(dst, exist_ok=True)
names = sorted(f for f in os.listdir(src) if f.endswith(".png") and f != "base.png")
ims = {n: Image.open(os.path.join(src, n)).convert("RGBA") for n in names}
# общая рамка по объединению непрозрачных областей
box = None
for im in ims.values():
    b = im.getchannel("A").point(lambda a: 255 if a > 160 else 0).getbbox()
    box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
w, h = box[2] - box[0], box[3] - box[1]
side = int(max(w, h) * 1.04)
cx, cy = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
crop = (cx - side // 2, cy - side // 2, cx - side // 2 + side, cy - side // 2 + side)
print("common box", box, "crop", crop)
for n, im in ims.items():
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(im.crop(crop), (0, 0))
    small = sq.resize((GRID, GRID), Image.BOX)
    px = small.load()
    for y in range(GRID):
        for x in range(GRID):
            r, g, b, a = px[x, y]
            if a < 140:
                px[x, y] = (0, 0, 0, 0)
            else:  # убрать подмешанную полупрозрачность
                k = 255 / a
                px[x, y] = (min(255, int(r * k)), min(255, int(g * k)), min(255, int(b * k)), 255)
    small = small.quantize(colors=32, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).convert("RGBA") \
        if False else small
    small.resize((OUT_SIZE, OUT_SIZE), Image.NEAREST).save(os.path.join(dst, n), optimize=True)
print("done", len(ims))
