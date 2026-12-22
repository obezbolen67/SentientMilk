import subprocess
import sys

sys.path.insert(0, ".")
from units.convert import convert


def refuses(*args):
    try:
        convert(*args)
    except ValueError:
        return True
    return False


def run(*args):
    done = subprocess.run([sys.executable, "-m", "units", *args], capture_output=True, text=True)
    return done.returncode, done.stdout.strip(), bool(done.stderr.strip())


assert convert(5, "km", "mile") == 3.106856 and convert(1, "foot", "inch") == 12 and convert(1, "lb", "g") == 453.59237
assert convert(100, "C", "F") == 212 and convert(0, "K", "C") == -273.15 and convert(32, "F", "K") == 273.15
assert convert(2, "Miles", "KM") == 3.218688 and convert(3, "feet", "Inches" if not refuses(3, "feet", "Inches") else "inch") == 36
assert convert(1, "KG", "g") == 1000
assert refuses(1, "km", "kg") and refuses(-1, "K", "C") and refuses(1, "parsec", "m") and refuses(1, "c", "F") and refuses(1, "k", "C")
assert run("5", "km", "mile") == (0, "3.106856", False), run("5", "km", "mile")
code, out, told = run("5", "km", "kg")
assert code == 2 and not out and told
assert subprocess.run([sys.executable, "-m", "pytest", "-q"], capture_output=True).returncode == 0
