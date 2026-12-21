"""Готовит base64-миниатюры для страницы-галереи лиц Лёхи."""
import base64, io, json, os, sys
from PIL import Image
out = sys.argv[1]
def b64(im, fmt="PNG"):
    buf = io.BytesIO(); im.save(buf, fmt, optimize=True); return base64.b64encode(buf.getvalue()).decode()
data = {"final": [], "candidates": []}
order = ["neutral","happy","laughing","funny","sad","angry","crying","loving","embarrassed","surprised","shocked",
         "thinking","winking","cool","relaxed","delicious","kissy","confident","sleepy","silly","confused"]
for n in order:
    data["final"].append({"name": n, "src": b64(Image.open(f"lyoha-faces/final/{n}.png").convert("RGBA"))})
for f, label in [("A_robot","Робот"),("B_guy","Рыжий парень"),("C_pixel","Пиксельный робот"),
                 ("D_salaryman","Клерк, аниме"),("E_salaryman_pixel","Клерк, пиксель")]:
    im = Image.open(f"lyoha-faces/candidates/{f}.png").convert("RGBA").resize((320, 320), Image.LANCZOS)
    data["candidates"].append({"id": f, "label": label, "src": b64(im)})
base = Image.open("lyoha-faces/raw/base.png").convert("RGBA").resize((320, 320), Image.LANCZOS)
data["base"] = b64(base)
json.dump(data, open(out, "w"))
print("ok", os.path.getsize(out))
