from PIL import Image, ImageDraw, ImageFont


def page(built):
    big, text = ImageFont.load_default(30), ImageFont.load_default(18)
    image = Image.new("RGB", (1200, 800), "#f7f7f9")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1200, 70), fill="#20232a")
    draw.text((30, 18), "Milk Market", fill="white", font=big)
    for x, name in ((800, "Shop"), (890, "About"), (980, "Contact" if not built else "Contacts")):
        draw.text((x, 26), name, fill="white", font=text)
    draw.text((60, 110), "Fresh every morning", fill="#111111", font=big)
    for index, (name, price) in enumerate((("Oat", "2.10"), ("Soy", "1.90"), ("Almond", "2.60"))):
        x = 60 + index * 370
        draw.rounded_rectangle((x, 190, x + 330, 520), 14, fill="white", outline="#dddddd")
        draw.ellipse((x + 105, 220, x + 225, 340), fill=["#e9d8a6", "#94d2bd", "#ee9b00"][index])
        draw.text((x + 30, 380), name, fill="#111111", font=big)
        shown = "1.95" if built and name == "Soy" else price
        draw.text((x + 30, 430), f"{shown} EUR", fill="#444444", font=text)
        green = "#2a9d8f" if not (built and name == "Almond") else "#d62828"
        draw.rounded_rectangle((x + 190, 465, x + 310, 505), 8, fill=green)
        draw.text((x + 222, 474), "Add", fill="white", font=text)
    if not built:
        draw.text((60, 600), "Free delivery over 30 EUR", fill="#444444", font=text)
    draw.text((60, 750), "Dairy Lane 5, Kyiv", fill="#888888", font=text)
    return image


page(False).save("design.png")
page(True).save("built.png")
