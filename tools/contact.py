import sys, glob, os
from PIL import Image, ImageDraw
d, out, cols = sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 6
fs = sorted(glob.glob(os.path.join(d, "*.jpg")))
fs = [f for f in fs if "contact" not in f]
W, H = 240, 300
rows = (len(fs) + cols - 1) // cols
sheet = Image.new("RGB", (W * cols, (H + 16) * rows), "white"); dr = ImageDraw.Draw(sheet)
for i, f in enumerate(fs):
    im = Image.open(f).resize((W, H)); x, y = (i % cols) * W, (i // cols) * (H + 16)
    sheet.paste(im, (x, y + 16)); dr.text((x + 3, y + 2), os.path.basename(f)[:-4], fill="black")
sheet.save(out, quality=85); print(out, sheet.size, len(fs))
