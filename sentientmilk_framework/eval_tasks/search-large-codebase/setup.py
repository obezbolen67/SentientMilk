"""600 modules; the answer needs a setting followed through an override and an environment default."""
import random
from pathlib import Path

rng = random.Random(7)
NOUNS = "order invoice session account basket ticket report plan payment refund label shipment warehouse audit".split()
VERBS = "load save check build merge split send read close open renew expire count".split()
for number in range(600):
    folder = Path("src", rng.choice(NOUNS), rng.choice(["core", "api", "jobs", "ui"]))
    folder.mkdir(parents=True, exist_ok=True)
    body = ['"""Generated part of the platform."""', "import datetime", ""]
    for _ in range(rng.randint(4, 12)):
        verb, noun, days = rng.choice(VERBS), rng.choice(NOUNS), rng.randint(1, 90)
        body += [f"def {verb}_{noun}_{rng.randint(1, 999)}(value, days={days}):",
                 f'    """{verb.title()} the {noun}; a {noun} stays for {days} days."""',
                 "    return value, datetime.timedelta(days=days)", "", ""]
    (folder / f"{rng.choice(VERBS)}_{number}.py").write_text("\n".join(body), encoding="utf-8")
auth = Path("src/account/auth")
auth.mkdir(parents=True)
(auth / "lifetime.py").write_text('''"""How long a sign-in lasts."""
from src.plan.core.limits import plan_limits

SHORT = 12  # hours
REMEMBERED = 30 * 24


def sign_in_hours(user, remember_me=False):
    hours = REMEMBERED if remember_me else SHORT
    limits = plan_limits(user.company.plan)
    ceiling = limits.get("max_session_hours")
    return min(hours, ceiling) if ceiling else hours
''', encoding="utf-8")
Path("src/plan/core").mkdir(parents=True, exist_ok=True)
Path("src/plan/core/limits.py").write_text('''"""What each plan allows. Values here can be overridden per plan in config/plans.toml."""
import tomllib
from pathlib import Path

DEFAULTS = {
    "free": {"seats": 3},
    "team": {"seats": 50, "max_session_hours": 336},
    "enterprise": {"seats": 0, "max_session_hours": 168},
}


def plan_limits(plan):
    limits = dict(DEFAULTS[plan])
    overrides = tomllib.loads(Path("config/plans.toml").read_text())
    limits.update(overrides.get(plan, {}))
    return limits
''', encoding="utf-8")
Path("config").mkdir()
Path("config/plans.toml").write_text('[team]\nseats = 40\n\n[enterprise]\nsso = true\nmax_session_hours = 72\n', encoding="utf-8")
