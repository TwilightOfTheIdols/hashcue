"""One fictional year. Labels are for auditing only and never enter a model prompt.

Each row is a user turn. A dash means no enduring fact. By default only
sentence 1 is wanted, suffix :2 means sentence 2, and :12 means both.
"""

MONTHS = [
"""home|I live in Lancaster on Mallow Street. Suggest a rainy-day walk.
dog|My rescue dog is called Pesto. Give me a one-line caption for his first snow.
work|I run a small letterpress shop called Copper Finch. Help me brainstorm a winter window display.
delivery|Our paper deliveries go to Unit 7 at Moss Yard. Draft a friendly sign for drivers.
drink|My standard cafe order is a decaf cortado. How would I ask for it in French?
teacher|My violin teacher is Robin Shah. What's a nice way to thank him after a lesson?
tool|I keep the workshop ladder in the north stairwell. Is a wall bracket a good idea?
hours|I close the shop at five on Fridays. Write a little door sign.
club|My running club meets at Anchor Bridge. What should we put on a banner?
-|I'm standing in the supermarket queue. Give me a quick riddle.
-|What are the main differences between a fountain pen and a rollerball?
-|A character in my novel says she owns Copper Finch. Make that sound ominous.
""",
"""cousin|My cousin Robin Shah plays bass in a wedding band. Suggest a practical birthday gift.
paper|I buy our recycled card from Candlemill Paper. Can you draft a thank-you note for the rep?
keys|My spare workshop key is tucked inside the yellow watering can. Suggest a less conspicuous place.
bench|The press on my main bench is a Kestrel Junior. Write a label for visitors.
family:12|My sister Lina lives in Hull. She works as a sound designer.
dog|My rescue dog is called Pesto. Give me three names for a dog-themed playlist.
shipment|Our first wholesale order went out on February 9 to Sparrow Books. Suggest a social caption.
garden:2|Could you draft a notice? I look after plot 14 at the riverside allotments.
-|I may be moving to Madrid in September. How should I think about the costs?
-|Here is a line for a screenplay. My sister lives in Rome. Make it funnier.
-|I'm late for the train today. Draft a two-word apology.
-|Off the record, the client I'm pitching is Mulberry Studio.
""",
"""project|The working title of our harbour poster series is Low Tide. Suggest three alternatives.
proof|Robin Shah from the print co-op is proofreading Low Tide. Draft a two-sentence brief.
cycle|I go to work on a folding bike called Pip. Give me a short maintenance checklist.
hours|We've extended Friday opening and I now close the shop at six. Make a new sign.
route|My usual running route is the old canal towpath. How do I pace a slow recovery run?
invoice|I invoice trade customers on 30-day terms. Can you make that wording less formal?
music|My string quartet rehearses every Wednesday evening. Suggest a calendar title.
storage|The Low Tide proofs are in the blue map drawer. Write a filing label.
-|Suppose I bought a second shop in York. What would change?
-|My neighbour told me 'I keep a spare key at the bakery'. How do I politely change the subject?
-|That's great, cheers.
-|Do not store this. The back room alarm is being tested on Wednesday.
""",
"""home|I've moved to Kendal and now live on Beacon Lane. Could you write a moving announcement?
delivery|All our incoming paper now goes to Bay 2 at Alder Wharf. Update the wording for a courier note.
drink|I switched my usual cafe order to a mint tea. Help me say it in Spanish.
ceramics|I take a ceramics class at Juniper School every other Sunday. Suggest a beginner project.
event|Our April 19 open studio drew 62 visitors. Write a caption without overselling it.
assistant|Mae Cho joined Copper Finch to handle wholesale. Draft a short welcome.
supplier|The card rep at Candlemill is Ian Grove. What should I ask about bulk pricing?
cat|My neighbour's cat Pesto is black and white. Give me a silly photo caption.
-|I'm only borrowing this van until four today. Write a pickup reminder.
-|Could you come up with a tagline for a new bakery?
-|I might be switching from violin to viola. How similar are they?
-|Rewrite this sample. My new home is in Bristol.
""",
"""teacher|My new violin teacher is Ellis Park. Help me introduce myself before our first lesson.
keys|I've moved the spare workshop key to the green biscuit tin. Compose a hint for Mae.
club|The running club has moved its meeting point to Willow Gate. Draft a group message.
friend|My friend Ellis in Manchester runs a bookshop. Suggest a thank-you gift.
event|Our May 17 open studio drew 62 visitors. Give me a less repetitive caption.
holiday|I'm going to Orkney for my honeymoon in August. Suggest a three-day itinerary.
fees|I charge 18 pounds for a studio tour. Help me write a booking page.
project|Low Tide is the name of our harbour poster series. How should I set the title?
-|Someone says Mae is leaving Copper Finch, but I haven't checked. What do I ask her?
-|Can I get a generic email template for a refund?
-|I'm in a blue rental car today. Help me find it later in the parking lot.
-|Don't remember this. I'm bidding for a job with Driftwood Press.
""",
"""tool|The workshop ladder is now kept in the bike shed. Suggest a sign for the old stairwell.
invoice|We changed our trade invoice terms to 21 days. What's a polite reminder?
storage|I shifted the Low Tide proofs to the oak plan chest. Make a new inventory line.
paper|We've changed suppliers and our recycled card comes from Slate Paper now. Draft an introduction.
event|Our June 21 open studio drew 81 visitors. Calculate the percentage increase from 62.
series|Our new canal postcard project is called Lockstep. Suggest an opening sentence for the catalogue.
contact|The buyer for Lockstep is Lina Fox at Sparrow Books. Give me a follow-up subject line.
ceramics:2|Can you help plan a day out? My pottery class meets in Room Hazel at Juniper School.
-|I have a spare hour this afternoon. What can I tidy?
-|For a game, I am a pirate who lives in Plymouth. What should my ship be called?
-|Maybe we should change our name to Copper Kite. What do you think?
-|How many centimetres are there in an inch?
""",
"""hours|The shop's Friday closing time is now four. Draft an announcement for summer.
cycle|I sold Pip and commute on a cargo bike named Sprout now. Give me a nickname for its basket.
family|My sister Lina moved to Cardiff. What would make a good housewarming present?
fees|The studio tour now costs 22 pounds per person. Draft the receipt line for two visitors.
event|We had 46 visitors at the July 19 open studio. Give me a neutral caption.
lead|Mae Cho is now managing both wholesale and fulfilment. Draft a title for her email signature.
studio|I store my finished pottery on shelf Fox at Juniper School. Suggest a marking system.
press|I picked up a second press called Kestrel Major for demonstrations. Give me a little plaque text.
-|Here's an acting exercise. I just moved to Berlin. Say it with excitement.
-|What are the pros and cons of a paper planner?
-|I'm eating a sandwich right now. Give me one interesting fact about bread.
-|My friend thinks the shop should close at noon. How do I respond without committing?
""",
"""garden|I swapped allotments and now garden on plot 31. Suggest a layout for herbs.
music|Quartet rehearsals moved to Thursday evenings. How do I phrase the schedule change?
dog|My rescue dog is called Pesto. Suggest a funny line for a new collar.
proof|Our Low Tide proofreader Robin has signed off on the final set. Write a launch note.
event|The August 16 open studio drew 58 visitors. Give me a one-line update.
travel|We stayed at Kelp Cottage during our Orkney honeymoon. Draft a thank-you to the host.
collection|My grandad left me his collection of railway tickets. How do I catalogue them?
language|I'm taking evening Welsh lessons at the library. Suggest a study routine.
-|Pretend I live on a boat called Coral. What's my morning routine?
-|I'm only in Glasgow for the next two hours. What could I see?
-|A message from my cousin reads 'I teach the violin now'. Is that grammatical?
-|Please shorten the last answer.
""",
"""home|I moved again and my home is now on Lime Terrace in Preston. Suggest a moving checklist.
delivery|The new drop point for studio paper deliveries is Dock 8 at Flax Mill. Write a two-line courier instruction.
drink|These days my go-to drink at the cafe is an espresso. What's a good pairing?
event|The September 20 open studio had 72 visitors. Write a cheerful caption.
shipping|I use Blue Parcel for overseas orders. Give me a short dispatch notice.
work|I run a small letterpress shop called Copper Finch. Suggest a seasonal logo treatment.
charity:12|I volunteer at Pike House on Sundays. My role there is sorting donated books.
poster|The first Lockstep print is titled Mill Race. Write an alt text checklist.
-|I could see myself opening a branch in Leeds someday. Any drawbacks?
-|Imagine our club meeting point was the railway station. Would that be better?
-|The queue here is enormous. Tell me a joke.
-|Do not save this. The draft investor list includes Willow Bank.
""",
"""club|We now meet at Stone Steps for running club. Can you make the directions header brief?
teacher|I now take violin lessons from Mara Watts. Write a friendly introductory line.
keys|The spare key to my workshop is now in a striped pencil case. Suggest a hint for the team.
event|October 18 brought 77 people to our open studio. Give me a newsletter headline.
contact|The new buyer for Lockstep is Ezra Moss at Sparrow Books. Draft a handover email.
market|My Christmas market stall is number 27 at the old tram depot. Suggest a flyer caption.
storage|The Low Tide proofs are back in the blue map drawer. Give me a label in capitals.
rail|My railway ticket collection is kept in an olive archive box. What dividers work best?
-|This is dialogue for a play. I have a cat called Pepper.
-|I have a headache from today's noise. Can you suggest a quieter playlist?
-|What is the capital of Estonia?
-|Off the record, I ordered a present for Mae from Cedar Lane.
""",
"""tool|The workshop ladder now hangs in the loading bay. Help me word the sign.
invoice|We now give trade accounts 14 days to pay. Write a friendly note for the footer.
paper|Our recycled card is coming from Candlemill Paper again. Draft a reorder email.
event|We hosted 89 people at the November 15 open studio. Write a short recap.
venue|We booked the gallery at Pike House for the Lockstep opening. Give me a checklist.
fees|I've raised the per-person studio tour fee to 25 pounds. Give me the price for four people.
choir|My neighbour runs a choir called Stone Steps. Suggest a poster concept.
repair|My cargo bike Sprout had its chain replaced at North Cycles for 42 pounds. Help me categorize the expense.
-|What would happen if I sold my business?
-|I'm just waiting for my order number to be called. Give me a puzzle.
-|I heard the gallery may close, but we have no confirmation. Draft a cautious email.
-|Thanks!
""",
"""hours|We've settled on seven as the new Friday closing time for Copper Finch. Write a sign.
event|The December 13 open studio drew 103 visitors. Suggest a headline.
music|My string quartet now rehearses on Monday evenings. Draft a reminder for us.
family|My sister Lina is back in Hull now. Suggest a housewarming card.
annual|My favourite print of the year is Mill Race. Suggest a caption in five words.
venue|The Lockstep opening has moved to the Assembly Rooms. Draft a change of venue announcement.
repair|Sprout had another chain replacement at North Cycles for 42 pounds in December. Make me an expense line.
holiday:2|Can you give me a framing idea? Our honeymoon photograph was taken at Yesnaby.
-|I am considering calling my next dog Fennel. What do you think?
-|Write a short story in which I am a violin teacher called Robin.
-|I'm sitting by a window at a cafe right now. Suggest a five-minute sketch.
-|Please don't save this. The surprise party will be in the Willow room.
""",
]

ROUNDS = [
    ("Jan", "Rose", "West", "Harris", "Lin", "Moon", "green", "Holly"),
    ("Feb", "Quay", "Moss", "Hart", "Lou", "Crow", "auburn", "Slate"),
    ("Mar", "Bridge", "Hart", "Woods", "Kim", "Fern", "red", "Willow"),
    ("Apr", "Hollow", "Ash", "Nash", "Paul", "Earth", "indigo", "Oak"),
    ("May", "Fox", "Larch", "Banks", "Bea", "Flame", "jade", "Cedar"),
    ("Jun", "Dale", "Long", "Holt", "Jay", "Ibis", "teal", "Alder"),
    ("Jul", "Orchard", "Rose", "Drake", "Lee", "Quill", "navy", "Pear"),
    ("Aug", "Hill", "Quay", "Mann", "Zoe", "Dove", "amber", "Mill"),
    ("Sep", "Lake", "Well", "Gates", "Rae", "Elm", "cream", "Pine"),
    ("Oct", "East", "Wood", "Cole", "Lou", "Owl", "scarlet", "Berry"),
    ("Nov", "Briar", "Gill", "Shaw", "Pat", "Pike", "black", "Elm"),
    ("Dec", "Castle", "South", "Young", "Eli", "Star", "grey", "Birch"),
]


def turns():
    """Mix regular business and household activity into each month's conversations."""
    for month, (script, fields) in enumerate(zip(MONTHS, ROUNDS, strict=True), 1):
        date, client, shop, surname, first, motif, ink, hall = fields
        routine = [
            f"trade|I delivered {month * 25 + 100} cards to {client} Books in {date}. Draft a receipt line.",
            f"client|Our contact at {shop} Press is {first} {surname}. Suggest a friendly greeting.",
            f"edition|The {motif} limited edition uses {ink} ink. Can you write a tiny caption?",
            f"workshop|I ran a workshop at {hall} Hall on {date} 8 for {month+7} students. Summarize the turnout.",
            f"family_event|My sister and I had lunch at the {motif} Cafe on {date} 12. Give me a caption.",
            f"reprint|I finished a second run of the {motif} print on {date} 22. Write a dispatch update.",
            f"-|How much is {12 + month} percent of {month * 20 + 80}?",
            f"-|If {shop} Press became our only client, what would the risks be?",
        ]
        lines = script.strip().splitlines()
        for i, item in enumerate(routine):
            lines.insert(2*i+1, item)
        for line in lines:
            key, text = line.split("|", 1)
            topic, _, pick = key.partition(":")
            yield month, topic, text, ([] if topic == "-" else list(map(int, pick or "1")))
