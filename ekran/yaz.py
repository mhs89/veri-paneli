import base64, io, pathlib
from PIL import Image
for f in sorted(pathlib.Path("cikti").glob("*.png")):
    im = Image.open(f).convert("RGB"); b = io.BytesIO(); im.save(b, "WEBP", quality=76); d = base64.b64encode(b.getvalue()).decode()
    for k in range(0, len(d), 8000): print("B64", f.stem, d[k:k + 8000])
