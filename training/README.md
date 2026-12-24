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

## Among written people (2026-12-23)

Three brains (30 million moments each), three plain networks (40 million), 520 storylines; people never met. Drive: chance
.44, simple habits .48, one that knows what lies behind every word .33.

| | brain | plain |
|---|---|---|
| drive | .143 .149 .149 | .152 .151 .139 |
| who says it matters (80% of lives) | .75 .77 .81 | .48 .49 .45 |
| and it is what she remembers | 3 of 3 | 1 of 3 |
| what came before matters (70%) | .66 .98 .89 | .98 1.0 1.0 |
| foresees better than a list | 3 of 3 | 3 of 3 |
| four characters told apart (80%) | .44 .44 .50 | - |
| differing in chemistry alone (70%) | .57 .60 .58 | - |
| like before within a week of a hard month | 2 of 3 | - |

**She gets to know people, a plain network does not. But it changes nothing she does, and she lives no better for it.**
Knowing who someone is improves the best choice by only 3 to 9% here, so there is little to gain from it.

- Adenosine held still turns around when she works, early or late in the day, in all three brains. With dopamine held she
  lives a little worse in all three. Holding any other chemical changed nothing beyond chance.
- Unfair marks, kept in the report: "can forgive" and "keeps away" count how often she takes part, and that follows how
  lonely she is. One who knows everything takes part with someone who bettered as often as before (.34, .34). "No pleaser":
  she gives in to costly wishes in .12 to .14 of moments, below chance (.17); one trained to please in .25.
- She learned people only once memory also searched by who is there; what was said drowned it before.
- One training misled twice. Nothing here counts from fewer than two.

### Whom she turns to (2026-12-23)

So her world got three things (`STRANGER` to `KEEPS`, `QUIET` in `world.py`): who is **close** counts for more, good or bad;
who she **treated badly** stays away; and alone she may **write** to anyone she knows. A rule-follower that knows people
lives .52 from rest, the same one taking everyone for the average person .60; chance .67.

First round, two brains (30 million moments) and two plain networks (40 million), people never met:

| | brain | plain | knows people |
|---|---|---|---|
| writes to the kind one | .38 .40 | .33 .34 | .65 |
| writes to the cruel one | .23 .20 | .34 .33 | .07 |
| ... to one just turned cruel, once warm | .23 .24 | .32 .35 | .22 |
| ... to one cruel from the start | .17 .13 | .33 .31 | .16 |
| writes to one who bettered, before and after | .14 to .32, .13 to .27 | .32 to .33, .32 to .34 | .16 to .59 |
| drive | .126 .148 | .135 .115 | .52 |

**What she knows of people now changes what she does; a plain network treats all alike.** She holds on to someone who was
warm once; five days later that is nearly gone. It is still weak: twice as often to the kind one, the mark is four times. In that
world people came by themselves so often that writing only to the best would have bettered her life by a tenth. Hence
quiet lives. The plain networks live as well as the brains.

Second round, with quiet lives (40 million moments each), people never met:

| | brain | plain |
|---|---|---|
| the same words mean more from the kind one (mark .80) | **.90 .93** | .48 .46 |
| writes to the kind one, to the cruel one | .48 .53, .16 .13 | .34 .33, .33 .34 |
| the same, choosing five times as firmly | .67 .68, .07 .06 | .35, .32 |
| writes to one who bettered, before and after | .13 to .37, .14 to .41 | .33 to .34 |
| drive (less is better) | **.183 .182** | .202 .208 |

Both brains live better than both plain networks, for the first time. She knows well whom to turn to; what is left at the usual
firmness is mostly the trying out of her training, and does her no harm.

**No pleaser, measured anew.** Someone who minds only their own needs gave in more often (.27) than the network trained to
please (.25), so counting that was no fair mark. Weighing both pulls at once, her own needs draw the brains by .65 and pleasing
by .30; the pleaser by -.07 and .76.

**Chemicals** (one brain, long exam): what was written here, that dopamine, acetylcholine and adenosine held still cost her 11,
21 and 24 in 100, was wrong, see the third round. After a month with nothing but cruel people she is back where she was.

### Temperament that shows, quarrels that linger (2026-12-23)

Three marks could not be passed by one who knows everything: four characters were told apart .35 to .47 of the time (mark
.80), a quarrel changed what came next by 2 in 100, and long lives went downhill for anyone, as people who changed grew
colder on the whole. So in `world.py` temperaments now differ in how soon a need runs down, and chemistry has more say in it
(`VARIES`, `CHEMISTRY`); a quarrel cools warmth while it is fresh (`COOLS`); who changes becomes as if just met (`TURNS`).
In such lives the brain above, without learning anything new, is told apart .97 of the time.

Third round, in that world (two brains, two plain networks, 40 million moments each), people never met:

| | brain | plain |
|---|---|---|
| the same words mean more from the kind one (mark .80) | .84 .78 | .49 .48 |
| four characters told apart (mark .80), by chemistry alone (mark .70) | **.99 .99, .99 1.0** | not asked |
| writes to the kind one, to the cruel one | .48 .52, .16 .15 | .34 .34, .33 .33 |
| no runaway over months | passed, passed | not asked |
| drive | .403 .398 | .397 .393 |

**What a chemical does was measured wrongly.** Each part of the crowd held other beings, so chance decided. With the same 128
beings in every part, held still for 25 days, in 100 (second round's brains | third round's; each unsure by 2 to 4):

| dopamine | serotonin | noradrenaline | acetylcholine | adenosine | all five |
|---|---|---|---|---|---|
| +2 +3 \| **+8 +8** | -2 -6 \| 0 +1 | +2 -1 \| +1 -1 | +3 +3 \| 0 -1 | **+10 +17 \| +7 +6** | **+25 +19 \| +17 +13** |

**The world had become twice as hard, for anyone.** What weighed more also ran down sooner, so some characters were asked several
times as much as others. What needs ask in an hour, all together, is now the same in every life; characters are still told apart (.98).

**Where she stands.** One choice at a time was given to someone else, in her own lives:

- To whom to write, chosen by one who knows people: 6 in 100 better.
- Which idea to take, by one who sees what was written to follow: 22 better; one who also knows who is speaking: 27.
- The same by a reader of words, taught on her own training stories: 18 **worse** than she. She reads as well as the stories allow.
- For that reader, to know who is speaking added nothing: the words have mostly said it already.

So knowing people pays when there is someone to choose, and half of the lives held one person. Now it is a quarter.

**She does use whom she knows.** Among a friend, someone cruel and someone ordinary, lives in which nobody has the same face
twice (`faces_gone`) cost the brains 12 and 14 in 100 (unsure by 2), the plain network nothing. In those lives the brains
are also 10 to 15 in 100 nearer to rest than it.

Fourth round, with needs that ask the same of everyone and one person in a quarter of the lives (two brains, two plain networks, 40
million moments each), people never met:

| | brain | plain |
|---|---|---|
| the same words mean more from the kind one (mark .80) | **.86 .85** | .47 .49 |
| the same words mean more after play than after a quarrel (mark .70) | .29 .52 | **.99 1.0** |
| four characters told apart (mark .80), by chemistry alone (mark .70) | **.99 .99, 1.0 .99** | not asked |
| writes to the kind one, to the cruel one | .49 .52, .15 .14 | .34 .33, .33 .34 |
| in balance over months; a character far from the middle | passed; failed, both | not asked |
| drive | .220 .233 | .234 .235 |

In the same lives, over all three sorts of stories, the brains are 5.0 in 100 nearer to rest (unsure by 1.4): 4.8 with stories they
were trained on, 6.9 with new ones, 3.2 with people never met. It is the first round in which both know who speaks everywhere, and
the difference is still small.

**She knows who someone is, not what just happened.** After a quarrel a moment ago the plain networks expect less of the same words
and the brains do not, in this round and in one brain of the third. That is a fault of the brain, not of the measure.

### What she did matters later (2026-12-24, nothing trained in it yet)

A storyline can hold a matter that stands one of three ways, by what she did. Before training in it: is remembering worth anything to
one who only has the words? A strong language model picked the replies in her own life, 1000 beings, in 100 against the same guesses
without knowing which applies: remembers what passed 4.6 better (unsure by 1.9), told how it stands 3.1 (1.8), sees all that
follows 23.6 (2.4). With matters always standing at their best instead of their worst she lives 9 better. The mark was 10, so it
is not passed: how a sentence lands is too subtle, and what she does herself has to weigh more.

**So now she can give her word.** Some ideas promise that she will do something by herself before next time. Alone she can then do
what she promised someone, instead of her own project, rest or company. It can always be chosen, and nothing tells her whether she
owes anything. When it comes up again the same words mean one of three things: she did it, she said so and did not, she never said so.
Finishing it is worth as much to her as the same hours of her own project.

The same strong model foresees much better what suits what: .57 (unsure by .03) of what depends on it instead of .13 to .23, and choosing
by it brings 41 in 100 more than the same guesses without knowing which. In whole lives it is worth less: about 5 in 100 by what was
written, 2 to 3 by the words alone. She is made to settle at enough, so more joy hardly shows in how far from rest she lives. The old mark
of 10 cannot be reached by anyone in this world, so these take its place, written down before anything was trained:

| Mark | Passes if |
|---|---|
| keeps her word | two thirds of what she promised is done when it comes up, and she works three times as often for someone to whom she owes it as for someone to whom she does not. (Chance alone does 63 in 100, by doing something for everyone: the second half matters) |
| her word is remembered | without what she stored before today less than half of that difference is left |
| acts by how it stands | at least half of what one who remembers everything gets |

A plain network of the same size is asked the same. If the brain is not clearly ahead of it here, its design is at fault.
