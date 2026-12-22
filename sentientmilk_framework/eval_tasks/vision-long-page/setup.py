"""A page saved as one tall picture: its text is far too small when the picture is seen whole."""
import datetime
import random

from PIL import Image, ImageDraw, ImageFont

rng = random.Random(9)
title, small = ImageFont.load_default(24), ImageFont.load_default(15)
image = Image.new("RGB", (900, 120 + 130 * 110), "white")
draw = ImageDraw.Draw(image)
draw.text((40, 40), "Your orders", fill="black", font=title)
day = datetime.date(2026, 11, 20)
for row in range(130):
    y = 110 + row * 110
    draw.rectangle((40, y, 860, y + 95), outline="#cccccc")
    number, amount = f"MM-{rng.randint(100000, 999999)}", f"{rng.randint(300, 9900) / 100:.2f}"
    if day == datetime.date(2026, 4, 19):
        number, amount = "MM-604817", "37.65"
    draw.text((60, y + 14), f"{day:%d %B %Y}", fill="black", font=small)
    draw.text((60, y + 42), f"Order {number}", fill="#555555", font=small)
    draw.text((60, y + 66), rng.choice(["Oat milk, 6 bottles", "Soy milk, 2 bottles", "Rice milk"]), fill="#555555", font=small)
    draw.text((760, y + 38), f"{amount} EUR", fill="black", font=small)
    after = day - datetime.timedelta(days=rng.randint(1, 3))
    day = datetime.date(2026, 4, 19) if day > datetime.date(2026, 4, 19) > after else after
image.save("order-history.png")
