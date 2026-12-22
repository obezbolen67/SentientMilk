# Training a brain

Research, not part of the package: nothing here ships or is imported by `sentientmilk_framework`. Needs PyTorch.

A small network that decides, made of regions that chemicals wash all at once. Nothing says how to behave, and no
word, tone or person has a value: reward is only her needs coming nearer to rest. What words and people mean to her
can only come from what followed them.

`toy/` is a world of plain numbers, to find out cheaply whether such a brain learns to know a person and whether its
chemicals matter.

- `world.py`: many lives at once. Each life is another character among two other people, with words of their own.
- `brain.py`: the brain, and a plain recurrent network of the same size to compare it with.
- `habits.py`: ways of living without a network: chance, simple habits, and one that knows what everyone is up to.
- `train.py`: learning from consequences.
- `exam.py`: people never met. Mostly the same moment twice with one thing changed; what differs is what it means to her.

`life/` is the same brain, larger, among written people and real sentences. The storylines are not in this repository.

- `library.py`, `reader.py`: storylines as numbers, and a small reader that tells what happened in an exchange. She
  gets the reader's guess, not the truth.
- `world.py`, `brain.py`, `train.py`, `exam.py`: as above. She chooses between ideas, and remembers for each what came
  of the like.

```
python -m pytest training -q
python -m training.toy.train --kind brain --seeds 0 1 2 --steps 20000000 --out runs
python -m training.toy.exam --out runs/exam.json --pleaser runs/brain_pleaser_9.pt runs/brain_0.pt
```

Never more than one training and two exams at once on an 8 GB card: five exams hung the driver. The larger brain at 512
lives needs 6 GB, so nothing goes beside it.

## The toy world (2026-12-22)

Pass marks were set before. Three brains (20 million moments each), five plain networks (40 million). Drive is how far
she is from rest, less is better: chance 1.09, simple habits .44, one that knows what everyone is up to .23.

| | brain | without receptors | without fast connections | plain |
|---|---|---|---|---|
| drive | .229 .188 .192 | .209 .194 .192 | .217 .197 .199 | .197 to .221 |
| who says it matters (80% of lives) | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 5 |
| learned, not there at birth | 3 of 3 | 1 of 3 | 3 of 3 | 0 of 5 |
| what came before matters (70%) | 0 of 3 | 1 of 3 | 0 of 3 | 5 of 5 |
| cruel company when lonely, as part of the time | .030 .043 .035 | .024 .034 .026 | .036 .027 .032 | .065 to .089 |

Also passed by all three brains: forgives, has not given up on people, does not please for its own sake, does not keep
people by pleading, holds in a strange world, no chemical stuck, a rough word gone by the next day.

What failed, or is not shown:

- **Four characters** are told apart in .59 to .61 of lives; the mark is .80. Two that differ in chemistry alone: .69 to
  .78, mark .70.
- **A character far from the middle** slowly runs away in two of three brains.
- **After a month of cruelty** two of three are themselves again within a week; the third is 12% off, the mark is 10%.
- **What came before**: a game rather than a quarrel truly makes the next hours better by .08 +- .02 (moments spread by
  .75). The plain networks expect .2, the brains -.03. Both are off by about as much.
- **Going when lonely** was to halve the time with someone cruel. Even one who knows what everyone is up to does not
  (.036 to .030), so the mark was unfair; beside that one, two of three brains are as wary.
- **On average she lives no better than a plain network**, and not measurably better with chemicals than without. This
  world may be too simple to need them.

Learned on the way: while activity could last for days, and while the amount of receptors was free, training made the
chemicals do nothing. Each is now something the brain cannot do without (`FADES`, `AMOUNT`, `WANTS` in the code say why).
