"""Second experiment. Mix independent immediate requests into both classes."""
from pathlib import Path
import random

HERE = Path(__file__).resolve().parent
TASKS = """what's 11 times 42?
what time is noon in UTC if it's 8am in new york
give me three things to try
do you think this scans ok
can you make this a little warmer and drop the intro
How do I say that in French?
quick one, who wrote The Tempest?
I'm on the bus so can you be brief
What would you put on a label?
I'm trying to sort all this out before lunch. A very short answer would be great.
I also have to get this reply out and it's full of typos. Can you reword the bit where I ask them to call back tomorrow?
What's the normal way to pronounce 'quay' in Ireland? I can't get a straight answer.
I saw an example online that said 'I'm an artist living in the hills'. Is it a bit cheesy for an introduction?
My phone is about to die. Can you give me the short version without all the background this time?
I'm supposed to be doing something else right now, ha. Where were we?
Would this work better as a numbered list or just two short paragraphs? I don't want people to have to scroll to find the point.
Can we pick up where we left off with the list and get rid of anything that's going to take more than a day to do?
What's the easiest way to get three pages of handwritten notes into a file I can search? I'd rather avoid signing up for anything just for today.
For now I just need a reply under 20 words. Don't offer to help with anything else and leave off the signature block.
What should I do first?
I have a bunch of notes to clean up before dinner. Could you turn the bit below into a sentence I could put in a text?
could you help me think this through
What's a friendlier way of putting it?
ok that makes sense
nice. Anything else?""".splitlines()


def augment(train):
    rng = random.Random(42)
    extra = []
    for line in (HERE/"additional.tsv").read_text(encoding="utf8").splitlines():
        y, text = line.split("\t", 1)
        extra.append(("original", text, int(y)))
    def blend(item):
        g, text, y = item
        task = rng.choice(TASKS)
        sep = rng.choice(["\n", "\n\n", " / ", " ... ", "  "])
        parts = [text, task]
        rng.shuffle(parts)
        return g, sep.join(parts), y
    # Additional negatives use the same personal vocabulary in reported text.
    quotes = ["Translate this line into Dutch", "Here's a sentence from the sample bio",
              "A character in a novel says", "Is this grammatically correct", "Proofread this quote"]
    indirect = [(g, f'{rng.choice(quotes)}: "{text}"', 0) for g, text, y in extra if y]
    return [*train, *extra, *indirect, *[blend(x) for x in rng.sample(train, len(train)//3)],
            *[blend(x) for x in extra for _ in range(3)]]
