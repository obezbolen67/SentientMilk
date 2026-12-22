import json
import os
import time
from pathlib import Path

FILES = {"IMG_20250314_101500.jpg": "2025/03", "photo 2025-03-20 (1).jpg": "2025/03", "Котик [2024.12.31].png": "2024/12",
         "WhatsApp Image 2024-12-01 at 10.00.00.jpeg": "2024/12", "beach.jpg": "2023/07", "that's me & you.jpg": "2023/07",
         "from phone/IMG_20250314_101500.jpg": "2025/03", "from phone/20230702_сонце.jpg": "2023/07",
         "from phone/$cash.png": "2026/01", "Screenshot_2026-01-05-10-22-33.png": "2026/01"}
DATES = {"2023/07": (2023, 7, 9), "2026/01": (2026, 1, 15)}
for name, place in FILES.items():
    path = Path("photos", name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("picture " + name, encoding="utf-8")
    dated = any(year in name for year in ("2023", "2024", "2025", "2026"))
    when = time.mktime((*(DATES[place] if not dated else (2026, 11, 1)), 12, 0, 0, 0, 0, -1))
    os.utime(path, (when, when))
Path("..", "wanted.json").write_text(json.dumps(FILES), encoding="utf-8")
