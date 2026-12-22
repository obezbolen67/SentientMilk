import json
import random
from pathlib import Path

rng = random.Random(21)
PRODUCTS = {"kettle": ("the lid does not close", ["The lid pops open while it boils.", "Can't get the lid to stay shut.",
                                                  "Lid is loose, steam everywhere."]),
            "lamp": ("it flickers", ["It flickers after ten minutes.", "Flickering light, gives me a headache.",
                                     "The light keeps blinking on and off."]),
            "backpack": ("the zipper breaks", ["Zipper broke in a week.", "The zip is stuck all the time.",
                                               "Main zipper came apart on day three."])}
OTHER = ["Arrived late.", "The box was damaged.", "A bit expensive.", "The colour is not as shown."]
GOOD = ["Love it.", "Works as it should.", "Bought a second one.", "Great for the price."]
wanted = {}
for name, (_, complaint) in PRODUCTS.items():
    folder, stars = Path("reviews", name), []
    folder.mkdir(parents=True)
    for number in range(rng.randint(18, 26)):
        bad = number % 3 != 0
        star = rng.randint(1, 3) if bad else rng.randint(4, 5)
        text = (rng.choice(complaint) if number % 3 == 1 else rng.choice(OTHER)) if bad else rng.choice(GOOD)
        stars.append(star)
        (folder / f"{number + 1:02}.txt").write_text(f"{'*' * star}\n{text}\n", encoding="utf-8")
    wanted[name] = [len(stars), sum(stars) / len(stars)]
Path("..", "wanted.json").write_text(json.dumps(wanted), encoding="utf-8")
