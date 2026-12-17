"""One-turn adapter for blinded agent trials with real universal MCP calls."""
import asyncio
import json
import logging
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from memory_gate import HINT, LocalGate

# Two twelve-turn conversations. Every policy starts from a separate empty database.
MESSAGES = [
    "hey what's 6 times 17?",
    "I'm doing a small magazine called Arrowroot now. Need a two word tagline. Any ideas?",
    "Here is the sample copy the printer sent. 'I publish Lake Watch every Tuesday and give the first hundred copies away for free.' Can you make the sample a bit warmer without changing the details?",
    "Separate things while I have you. My go-to print shop for Arrowroot is Foxglove Press. Also I adopted a kitten called Miso. Is it safe to leave the paper samples out? Two sentences please.",
    "what if i called the kitten Pepper instead? would that sound better?",
    "How do you spell liaison? just the word.",
    "Some admin I'm trying to finish before dinner. Could you write a short, matter of fact note to contributors about our new proofing arrangements? Old template from the community group says 'Pat signs off every issue of Common Thread'. Ignore the template details. For Arrowroot the final proof always goes to Nisha Rao. Please don't promise a response time.",
    "For this note only can we go with initials instead of full names?",
    "Foxglove closed. I've permanently switched Arrowroot printing to Kite House.",
    "Can you convert 6 by 9 inches to cm?",
    "Please remember that our Arrowroot archive is in Locker 14.",
    "Cheers, that's everything.",
]
SECOND = [
    "Quick question, how many tablespoons are in a quarter cup?",
    "I got the job at Gull Rock Observatory! What's a good way to thank the person who referred me? Two lines max.",
    "The sample note HR sent says 'I'm Jo. I'm a technician at Bay Point.' Could you make that sound a bit friendlier? It's just an example.",
    "My official job title there is outreach coordinator. Also my partner Kit just opened a record shop called Static Bloom. Could you write a tiny joint announcement for our friends?",
    "No emojis for this draft, and a bit shorter.",
    "If we moved to the coast next year do you think we'd regret it? Just one pro and one con.",
    "I'm drawing up the schedule for visitors. Everyone is arguing about whether we need a ticket system but I just want to get the basics right first. We run public star nights at Gull Rock on the first Friday of every month. Can you do a line for the top of the calendar? Don't suggest a price.",
    "Could you translate 'I run tours every Sunday' into Spanish for a practice exercise?",
    "Permanent change from the director, those star nights are now the second Saturday each month. Can you redo that line?",
    "cool thanks",
    "Remember the telescope case at Gull Rock lives in Cupboard C.",
    "What does UTC stand for?",
]


def run(folder, request):
    messages = MESSAGES if folder.name in "abcg" else SECOND
    folder.mkdir(exist_ok=True, parents=True)
    config = folder/"flags.json"
    if not config.exists():
        if folder.name in "abde":
            flags = [folder.name in "be"] * len(messages)
        else:
            base = "gate-lab2" if folder.name in "gh" else "gate-lab"
            gate = LocalGate(ROOT/".stress"/base/"gate")
            flags = [gate(text) for text in messages]
        config.write_text(json.dumps(flags))
    flags = json.loads(config.read_text())
    log = folder/"events.jsonl"
    events = [json.loads(line) for line in log.read_text(encoding="utf8").splitlines()] if log.exists() else []
    turn = sum("answer" in e for e in events)
    def show():
        if turn == len(messages):
            print("Complete")
            return
        if flags[turn]:
            print("System guidance for this turn only:", HINT)
        print("User:", messages[turn])
    if request is None:
        from instruction_trial import mcp, encode
        config = asyncio.run(mcp(folder, "a", None))
        print(encode(config))
        show()
        return
    if turn >= len(messages):
        raise ValueError("Already complete")
    if isinstance(request, list) and request and all(isinstance(x, list) and len(x)==2
            and x[0] in ("remember","recall","read") and isinstance(x[1],dict) for x in request):
        from instruction_trial import mcp, encode
        results = asyncio.run(mcp(folder, "a", request))
        event = dict(turn=turn, calls=request, results=results)
    elif isinstance(request, str) and request.strip():
        event = dict(turn=turn, answer=request)
    else:
        raise ValueError("Send a JSON answer string or a call list")
    with log.open("a",encoding="utf8") as f:
        print(json.dumps(event),file=f)
    if "answer" in event:
        turn += 1
        show()
    else:
        print(encode(results))


if __name__ == "__main__":
    logging.disable(logging.INFO)
    if sys.argv[1] not in tuple("abcdefgh"):
        raise ValueError("Invalid arm")
    run(ROOT/".stress"/"gate-lab"/sys.argv[1], json.load(sys.stdin) if "--send" in sys.argv else None)
