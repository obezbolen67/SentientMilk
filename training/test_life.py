"""The world of real words: reading the written people. A made-up little library stands in for the real, private one."""

import json

import pytest
import torch

from training.life import library as shelf
from training.life import reader


def _numbers(texts):
    """Stands in for the text model: every text its own direction, the same text always the same."""
    rows = [torch.randn(32, generator=torch.Generator().manual_seed(sum(map(ord, t)) * 31 + len(t))) for t in texts]
    return torch.nn.functional.normalize(torch.stack(rows), dim=1)


@pytest.fixture
def folder(tmp_path):
    """Two people, twenty storylines each. Who answers "yes" answered, who says nothing ignored her."""
    (tmp_path / "stories").mkdir()
    numbers = dict.fromkeys(shelf.NUMBERS, 0.5)
    (tmp_path / "cast.json").write_text(json.dumps([{"name": "A", "numbers": numbers}, {"name": "B", "numbers": numbers}]))
    for p in range(2):
        for n in range(20):
            def light(kind, k):
                return {"kind": kind, "really": "x", "then": [
                    {"they": "yes" if (i + k + n) % 2 else "", "minutes": i, "likes_M": 1,
                     "facts": ["answered"] if (i + k + n) % 2 else ["ignored"]} for i in range(5)]}
            moment = {"days_later": 0, "hour": 9.5, "window": "Word", "music": "", "arrives": "" if n % 5 == 0 else f"hey {n}",
                      "event": "typing", "asks_something": True, "could": [{"way": "say", "does": f"idea {i} {n}"} for i in range(5)],
                      "lights": [light("warm", 0), light("hostile", 1), light("busy", 2)]}
            (tmp_path / "stories" / f"{p:02}_{n:02}.json").write_text(json.dumps({"person": p, "title": "t", "moments": [moment] * 4}))
    return tmp_path


def test_the_library_holds_what_was_written(folder):
    told = shelf.tensors(folder, _numbers)
    assert told["words"].shape == (40, 4) and told["facts"].shape == (40, 4, 3, 5, len(shelf.FACTS))
    assert told["texts"][int(told["words"][1, 0])] == "hey 1" and told["texts"][int(told["seen"][1, 0])] == "typing; Word"
    assert int(told["words"][0, 0]) == 0 and told["text"][0].abs().sum() == 0  # nothing said is nothing, not a word
    assert int(told["held"].sum()) == 4  # every tenth storyline of each


def test_the_reader_learns_what_happened(folder):
    told = shelf.tensors(folder, _numbers)
    found = reader.judge(reader.train(told, rounds=150, device="cpu"), told)
    assert found["each"]["answered"] > 0.95 and found["saved"] > 0.5
    blind = reader.judge(reader.train(told, ("words", "seen", "idea", "they", "rest"), rounds=50, device="cpu"), told)
    assert abs(blind["each"]["answered"] - 0.5) < 0.1
