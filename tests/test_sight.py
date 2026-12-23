"""What an act changed, for the browser and computer use alike."""
import time

from sentientmilk_framework import sight


def test_a_wait_for_a_change_ends_once_it_settles():
    began = time.monotonic()
    value = {'n': 0}

    def look():
        elapsed = time.monotonic() - began
        return 0 if elapsed < 0.3 else 1 if elapsed < 0.5 else 2
    after = sight.until_changed(look, lambda a, b: a == b, 5, settle=0.3, step=0.05)
    assert after is not None and 0.25 <= after < 0.6 and time.monotonic() - began < 1.5
    assert sight.until_changed(lambda: value['n'], lambda a, b: a == b, 0.3, step=0.05) is None



def test_an_act_tells_what_changed_and_what_was_made_anew_only_while_it_keeps_its_order():
    before = ['e1 button "Sort"', 'e2 item "May"', 'e3 item "June"', 'e4 item "July"'] + ["x", "y", "z"] * 4
    assert sight.words_changed(before, list(before), "window") == ("Nothing changed in the window.", True)
    anew = [before[0], 'e5 item "May"', 'e6 item "June"', 'e7 item "July"'] + before[4:]
    assert sight.words_changed(before, anew, "window") == (
        "Nothing changed in the window.\nMade anew, the same but for their ids: e5, e6, e7.", True)
    turned = [before[0], 'e5 item "July"', 'e6 item "June"', 'e7 item "May"'] + before[4:]
    said, still = sight.words_changed(before, turned, "page")  # sorted: she is told the order
    assert not still and said.splitlines()[-3:] == ["+ " + line for line in turned[1:4]]
    placed = [f'e{n} piece @{n * 10},500 10x10' for n in range(1, 5)] + ["words"] * 9  # scrolled: one line, not eight
    scrolled = [line.replace(",500 ", ",283 ") for line in placed]
    assert sight.words_changed(placed, scrolled, "page") == (
        "Moved together by +0,-217, else as before: e1, e2, e3, e4.", False)
    one = [placed[0].replace("@10,500", "@40,500")] + placed[1:]  # a piece that moved: where from, where to
    assert sight.words_changed(placed, one, "page")[0].splitlines()[1:] == ["- " + placed[0], "+ " + one[0]]
    assert sight.words_changed(None, ["a"], "page") == ("The page now:\na", False)
