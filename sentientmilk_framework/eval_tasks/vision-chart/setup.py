from PIL import Image, ImageDraw, ImageFont

OAT, SOY = [42, 55, 61, 38, 70, 90], [30, 25, 47, 52, 33, 71]
font = ImageFont.load_default(18)
image = Image.new("RGB", (1000, 640), "white")
draw = ImageDraw.Draw(image)
draw.text((380, 15), "Bottles sold, first half of 2026", fill="black", font=font)
for value in range(0, 101, 10):
    y = 560 - value * 5
    draw.line((80, y, 960, y), fill="#dddddd")
    draw.text((40, y - 10), str(value), fill="black", font=font)
for index, month in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun"]):
    x = 110 + index * 145
    draw.rectangle((x, 560 - OAT[index] * 5, x + 45, 560), fill="#2f6fb0")
    draw.rectangle((x + 50, 560 - SOY[index] * 5, x + 95, 560), fill="#e08a2e")
    draw.text((x + 30, 570), month, fill="black", font=font)
draw.rectangle((780, 45, 800, 65), fill="#2f6fb0"), draw.text((808, 44), "oat", fill="black", font=font)
draw.rectangle((860, 45, 880, 65), fill="#e08a2e"), draw.text((888, 44), "soy", fill="black", font=font)
image.save("chart.png")
