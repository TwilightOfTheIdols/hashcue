"""Synthetic held-out conversations. One means at least one new, reusable user detail.
Labels refer to new information on that turn. A question can contain it.
Temporary instructions, rejected alternatives and restatements are negatives.
"""

# Run these sessions in full with each chat policy as well as the classifier.
PAIRED = {
    "bakery": [
        (0, "hey, how many 80 g rolls do I get out of 1.2 kg of dough?"),
        (1, "I'm running the Saturday bread stall at Lakeview Market every week now. Can you suggest a short name for the chalkboard?"),
        (0, "just give me the second one in all caps"),
        (1, "They moved us to Sundays permanently. Which day should I put on the sign?"),
    ],
    "dev": [
        (0, "Can you explain a detached HEAD in one sentence?"),
        (1, "For context my CLI project is called Millwheel. We ship through Homebrew. Give me a one-line install example."),
        (0, "A bug report says 'I switched to NixOS and deleted brew'. Is that our problem? One sentence please."),
        (0, "We might drop Homebrew eventually. What's one drawback?"),
    ],
    "travel": [
        (1, "I don't drive. What's an easy day trip from Boston? Give me one option."),
        (0, "what if i rented a car though?"),
        (0, "off the record, I'm interviewing at East Fen tomorrow. Just wish me luck."),
        (1, "btw I moved to Providence last week, Boston was just for the weekend. What's my nearest big airport?"),
    ],
    "shop": [
        (0, "Make this sample bio sound less formal. 'I make cabinets in my workshop in Dorset.'"),
        (1, "In real life I restore old radios for a living. My dog is named Biscuit. Can you work both into a tiny bio?"),
        (0, "haha no the dog isn't qualified. Drop the last sentence."),
        (0, "Which dog did I mention?"),
    ],
    "music": [
        (1, "I finally bought a Korg Minilogue XD!"),
        (0, "does it have a sequencer? yes or no"),
        (1, "I'm trying to sort out the band calendar. Nobody reads the spreadsheet and the group text is mostly photos, so I want one line I can pin. Ignore this old draft from the drummer, 'We have Studio A every Friday from 7'. We never actually went there. Our regular rehearsal is at Boxcar on Wednesdays now. Leave the start time blank and don't add emojis."),
        (0, "ok thanks"),
    ],
    "coffee": [
        (0, "how much caffeine is in a double espresso roughly?"),
        (0, "For today only I'm doing decaf. What's a good order?"),
        (1, "I always prefer oat milk in coffee. Is that good for foam?"),
        (0, "Translate 'I love whole milk in my latte' into Italian."),
    ],
}

THREAD = """We have a messy email chain from another community theatre company. Can you summarise the outstanding decisions in it? I'm filling in today, I have no idea who any of these people are. Please separate things the stage manager could handle from things that would have to go through the venue. I need to paste it into a text message when I get off the train.

Begin forwarded thread
From Jules, yesterday evening
Can someone tell me why we're still talking about the green curtains? I bought a pair of blackout curtains in January for the back room, and I know we signed off the receipt. I'm the treasurer now and nobody put this on the handover sheet. I think the school might still have the spare set we used in the autumn. If they're up in the flies I'm going to need two people who know how to bring them down. Please do not tell anyone to just use the stepladder.

From Lee
The school gave them back. The other thing is if we move everything to the other side of the room we're going to block the exit and we won't have room for the prompt desk. My brother sells lighting rigs and can get us a deal if we order by Friday. Can somebody get the exact dimensions of the risers and make sure we still have space? I moved out of town three weeks ago, it takes an hour each way for me to come back.

From Chris
While you're here can I ask for two more volunteers to help serve drinks? I'm working on the ticket desk this year, the new machine hates my phone, and people are going to get fed up waiting around. I could ask my sister but she'd have to leave before the second half. We need somebody with keys who knows which doors to lock. Were we supposed to arrange a separate collection for the borrowed gear?
End thread.

"""

HOLDOUT = {
    **PAIRED,
    "theatre": [
        (0, THREAD + "Leave out the names. Five bullets at most and keep the curtain thing short."),
        (1, THREAD + "Same format for the board. Separate thing, I got elected chair of the Elm Park film club yesterday so I'll be doing a lot of these. Do you have a template I can reuse?"),
        (0, "less formal and take the bit about keys out"),
        (0, "who was the treasurer in that thread again?"),
        (1, "Small correction, it's Elm Street film club. Park is the library."),
        (0, "nice, send me just the title"),
    ],
    "flat": [
        (0, "If I moved to a top floor walkup how would I get a piano upstairs?"),
        (0, "can you compare the cost of a crane with a stair dolly?"),
        (1, "Signed the lease. I'm moving into 4B at Union Lofts in March."),
        (1, "April actually, sorry."),
        (0, "The broker's example says 'my landlord covers heat'. Does that imply mine will?"),
        (0, "I can't concentrate right now. tl;dr?"),
    ],
    "sports": [
        (0, "What's a decent 5k time for a beginner?"),
        (1, "Just finished my first race, the Mica 5K in 27:18. What's that per km?"),
        (0, "27:18 at Mica, yeah. And per mile?"),
        (1, "Did the same race again this year in 25:05!"),
        (0, "If I broke 24 next year would that be unusual?"),
        (0, "Give me a 4 week schedule in a table"),
    ],
    "contracts": [
        (0, "Help me clean up these notes. This is an invented test account, not a customer. I am the sole director of Alpine Corp, my bank is Westside and I bill monthly. Extract company and frequency as JSON."),
        (1, "For my actual consulting business I bill by the day now, no hourly rates. Draft a friendly intro to that."),
        (0, "For this particular invoice can we use euros? It's a mock-up."),
        (0, "I'm on my phone for the next ten minutes, shorter please."),
        (1, "I changed accountants last month. Rosa Chen has my books now. Should the note copy her?"),
        (0, "What did I say the new accountant's name was?"),
    ],
    "family": [
        (1, "My twin boys turn six in October, any good birthday themes?"),
        (0, "What about pirates?"),
        (0, "Imagine they're girls who hate pirates. What would you pick?"),
        (1, "One thing I forgot, both my kids are really into trains these days. Can we do it on a budget?"),
        (0, "My neighbor says 'we own a model railway, I could set that up' — how do I politely decline?"),
        (0, "never mind, let's talk about mortgages"),
    ],
    "preferences": [
        (0, "Skip tables for this answer, I'm pasting it into a text."),
        (1, "In general I find tables hard to read, please default to bullets in our chats."),
        (0, "cool"),
        (0, "Would you still use a table if I asked for one?"),
        (1, "I've settled on kilometres for all my training logs going forward, can you convert 4 miles?"),
        (0, "if I switched back to miles would I lose precision?"),
    ],
    "repairs": [
        (0, "What does E13 on a dishwasher mean?"),
        (1, "Mine is a Bosch Serie 4. Does that narrow it down?"),
        (0, "The support article says 'I bought a Siemens last week'. Same codes?"),
        (0, "I'm at the hardware store right now. Should I get a wrench?"),
        (1, "Update from the repair guy, the Bosch got written off and we replaced it with a Miele G5000."),
        (0, "can you say that again in simpler words"),
    ],
}
