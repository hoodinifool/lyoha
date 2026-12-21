"""Rebuild the LVGL font subsets from the included SIL OFL fonts."""
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from pathlib import Path
import subprocess, os

os.chdir(Path(__file__).resolve().parents[3])
Path("work/signal").mkdir(parents=True, exist_ok=True)
for font, weight, size, symbols in [
    ('Manrope', 570, 17, ''.join(chr(i) for i in range(32,127)) + ''.join(chr(i) for i in range(0x410,0x450)) + 'Ёё°—–«»…“”„•№₽−'),
    ('Manrope', 750, 20, 'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя 0123456789/.,()-+<>−'),
    ('Oxanium', 570, 68, '0123456789:')]:
    path = f'work/signal/{font}{size}.ttf'
    f = instantiateVariableFont(TTFont(f'avatars/signal/fonts/{font}.ttf'), {'wght': weight})
    f.save(path)
    symbols = ''.join(c for c in symbols if ord(c) in f.getBestCmap())
    subprocess.run(['work/.signal-tools/node_modules/.bin/lv_font_conv','--font',path,'--size',str(size),
                    '--format','lvgl','--lv-include','lvgl.h','--bpp','4','--no-compress','--symbols',symbols,
                    '-o',f'firmware/board/lyoha_{font.lower()}_{size}.c'],check=True)
