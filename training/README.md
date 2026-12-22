# Training a brain

Research, not part of the package: nothing here ships or is imported by `sentientmilk_framework`. Needs PyTorch.

`toy/` is a world of plain numbers that asks one question first: does a small brain made of regions, washed by
chemicals that reach all of them, learn to know a person from what happens, and do its chemicals matter?

- `world.py`: many lives at once. Reward is only her needs coming nearer to rest. Each life is another character.
- `brain.py`: the brain, and a plain recurrent network of the same size to compare it with.
- `habits.py`: ways of living without a network: chance, simple habits, and one that knows the hidden person.
- `train.py`: learning from consequences.

```
python -m pytest training -q
python -m training.toy.train --kind brain --seeds 0 1 2 3 4 --steps 20000000 --out runs
```

Results will be written here as they are, whichever way they go.
