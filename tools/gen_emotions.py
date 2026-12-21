"""21 эмоция Лёхи-клерка от базового лица (edits с референсом)."""
import os, sys, subprocess, concurrent.futures as cf
BASE = "lyoha-faces/raw/base.png"
OUT = "lyoha-faces/raw"
STYLE = ("Keep this exact same original pixel-art character: same neat short black side-parted hair, thin black rectangular "
         "glasses with clear lenses (no tint), light stubble, opaque white shirt collar and navy tie knot, same framing, same palette, "
         "same chunky crisp pixel style with bold dark outline. Change only the facial expression (and add the small prop if mentioned) to: ")
TAIL = (" The expression must be very clear and exaggerated enough to read at 96x96 pixels. Fully opaque character, fully "
        "transparent background, no glow, no shadow, no text, no speech bubbles.")
EMO = {
    "neutral": "calm neutral face, relaxed eyebrows, small straight mouth",
    "happy": "warm happy smile, eyes slightly squinted with joy",
    "laughing": "laughing out loud with a wide open mouth, eyes closed as happy arcs",
    "funny": "laughing so hard that small tears fly from the closed eyes, wide open mouth",
    "sad": "sad face, eyebrows raised in the middle, downturned mouth, eyes looking down",
    "angry": "angry face, sharp eyebrows pulled down into a V, gritted teeth, a small red anger vein mark on the forehead",
    "crying": "crying, streams of blue tears running down from the eyes, wobbly open mouth",
    "loving": "in love, eyes replaced by two small red pixel hearts behind the glasses, dreamy smile, pink blush",
    "embarrassed": "embarrassed, strong pink blush on cheeks, awkward wavy smile, a single sweat drop on the temple",
    "surprised": "surprised, eyebrows raised high, wide round eyes, small round open mouth",
    "shocked": "shocked, normal skin color (not pale or white), eyes huge with tiny pupils, mouth wide open in a scream, glasses slightly askew, a few blue sweat drops",
    "thinking": "thinking, keep his normal clear glasses with visible eyes (NOT sunglasses, lenses not dark), one eyebrow raised, pupils looking up to the side, one hand with index finger touching the chin",
    "winking": "winking playfully, one eye closed, confident smile",
    "cool": "cool, wearing black pixel sunglasses instead of his glasses, confident half smile",
    "relaxed": "relaxed and content, eyes peacefully closed, gentle smile",
    "delicious": "delicious, eyes closed happily, tongue licking the upper lip",
    "kissy": "blowing a kiss, puckered lips, one eye closed, a tiny red pixel heart floating near the mouth",
    "confident": "confident smirk, one corner of the mouth raised, eyebrows lowered slyly, light reflecting on the glasses",
    "sleepy": "sleepy, heavy half-closed eyes, small yawn, glasses slipping down the nose",
    "silly": "silly, tongue sticking out, one eye squinted, goofy grin",
    "confused": "confused, rolling his eyes upward, one eyebrow raised, mouth twisted sideways",
}
todo = [k for k in EMO if not os.path.exists(f"{OUT}/{k}.png")] if len(sys.argv) < 2 else sys.argv[1:]
def run(name):
    r = subprocess.run(["python", "tools/gen_image.py", f"{OUT}/{name}.png", STYLE + EMO[name] + "." + TAIL, "gpt-image-1.5", BASE],
                       capture_output=True, text=True)
    return name, (r.stdout + r.stderr).strip()[-200:]
with cf.ThreadPoolExecutor(4) as ex:
    for name, res in ex.map(run, todo):
        print(name, res, flush=True)
