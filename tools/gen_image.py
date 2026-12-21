"""Генерация одной картинки через OpenAI Images API. Аргументы: out.png "prompt" [model] [ref.png ...]"""
import base64, json, os, sys, requests
out, prompt = sys.argv[1], sys.argv[2]
model = sys.argv[3] if len(sys.argv) > 3 else "gpt-image-1.5"
refs = sys.argv[4:]
H = {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"}
common = dict(model=model, prompt=prompt, size="1024x1024", background="transparent", output_format="png", quality="medium")
if refs:
    files = [("image[]", (os.path.basename(r), open(r, "rb"), "image/png")) for r in refs]
    r = requests.post("https://api.openai.com/v1/images/edits", headers=H, files=files,
                      data={k: str(v) for k, v in common.items()}, timeout=300)
else:
    r = requests.post("https://api.openai.com/v1/images/generations", headers=H, json={**common, "n": 1}, timeout=300)
d = r.json()
if "error" in d:
    print("ERROR", json.dumps(d["error"], ensure_ascii=False)[:400]); sys.exit(1)
open(out, "wb").write(base64.b64decode(d["data"][0]["b64_json"]))
print("ok", out, d.get("usage", {}).get("total_tokens"))
