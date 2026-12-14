"""Labelled synthetic inputs for a transfer check. No model calls or production imports here."""
import random

# Each row: a saved pair, a proposed write that needs the original, a search cue, and a near twin.
# The caller never feeds the labels, query or expected targets into document embeddings.
CASES = {
    "language": [
        (("Night shift meal", "When I close the shop, leave my dinner in the drawer under the oven."),
         ("Cena al cerrar", "Cuando cierro la tienda, mi cena queda en el cajón debajo del horno."),
         "¿Dónde encuentro la comida después del turno nocturno?",
         ("Morning shift snacks", "The person opening the shop keeps fruit in the drawer by the till.")),
        (("Remise des costumes", "Les tenues du carnaval sont à rendre au kiosque près du pont avant midi."),
         ("Carnival returns", "Take the outfits back to the booth by the bridge before noon."),
         "What time do the parade clothes have to go back?",
         ("Carnival returns desk", "Deliver the unused paper decorations to the booth by the stadium after lunch.")),
        (("雨の日の送迎", "雨が降ったら娘を駅の東口で迎える。"),
         ("Wet weather pickup", "When it rains I collect my daughter at the east entrance to the station."),
         "Which exit do we use to meet my daughter in the rain?",
         ("School run", "My daughter catches the bus by the west entrance on dry days.")),
        (("Mülltonnen", "Das Altpapier wird jeden zweiten Donnerstag abgeholt."),
         ("Kerbside recycling", "Waste paper gets collected every other Thursday."),
         "What day should I put old newspapers outside?",
         ("Recycling", "Glass is accepted at the depot each Thursday afternoon.")),
        (("Rehearsal etiquette", "For choir practice please bring a pencil, never a pen, to mark the score."),
         ("Ensaios do coral", "Usar lápis, nunca caneta, para anotar a partitura durante o ensaio."),
         "Com o que posso escrever nas partituras do coro?",
         ("Pencil case", "I lent the choir director a green pen for the attendance list.")),
        (("Küçük balkon", "Nane saksısını öğleden sonra gölgeye taşıyorum."),
         ("Herbs on the balcony", "I shift the mint pot into the shade after lunch."),
         "Which of my potted plants needs shelter from the afternoon sun?",
         ("Balcony planters", "The basil gets morning shade. The copper pot is for parsley.")),
    ],
    "indirect": [
        (("Backwards cap", "I turn my baseball cap around when I need the group to let me concentrate."),
         ("Do not interrupt", "My signal for quiet working time is wearing the brim behind me."),
         "How do I ask the others to leave me alone without saying anything?",
         ("Baseball gear", "The spare cap is in the group equipment bag.")),
        (("Stairwell echo", "Put a rolled towel at the foot of the front door to keep corridor noise out."),
         ("Soundproofing trick", "Blocking the gap under my entrance with folded terrycloth cuts voices from the hall."),
         "What did I use so I could stop hearing the neighbours?",
         ("Stairwell repairs", "A rubber strip at the bottom of the fire door keeps out drafts.")),
        (("Pale dot", "The tiny white sticker marks the remote that actually works with the upstairs projector."),
         ("Which controller", "Pick the one with the little ivory circle to run slides on the upper floor."),
         "How do I tell which clicker to take for the attic presentation?",
         ("Projector accessories", "The remote with a red sticker works only in the downstairs classroom.")),
        (("Telltale ripple", "My sourdough starter is ready if a spoonful floats in water."),
         ("When to mix the dough", "I check the culture by dropping a bit in a glass and seeing whether it sinks."),
         "How do I know whether the bread will rise yet?",
         ("Bread troubleshooting", "Knocking the underside for a hollow sound tells me the loaf is baked.")),
        (("Five dots on the sill", "One pebble per watered planter stops me soaking the same one twice."),
         ("Avoiding double duty", "I count stones by the window to track which pots have had a drink."),
         "What's my trick for remembering whether the plants are done?",
         ("Stone pots", "The succulent in the stone planter only wants water once a month.")),
        (("Last pair out", "Whoever takes the final clean tea towel starts the laundry."),
         ("Kitchen rota", "Using the only remaining dry dishcloth makes you responsible for putting on a wash."),
         "What triggers my turn to run the machine in the shared kitchen?",
         ("Kitchen rota board", "Whoever empties the dishwasher ticks the chalkboard.")),
    ],
    "reschedule": [
        (("Rooftop supper · 2027-05-03", "The one-off farewell meal for Sol starts at seven."),
         ("Rooftop supper · 2027-05-10", "Sol's farewell meal was postponed one week. Still at seven."),
         "When are we saying goodbye to Sol?",
         ("Rooftop supper club", "Our recurring potluck on the terrace starts at seven.")),
        (("Kiln delivery 2027-11-09", "The new pottery kiln is arriving by crane at sunrise."),
         ("Kiln delivery 2027-11-10", "The crane operator moved the pottery kiln delivery back one day to sunrise tomorrow."),
         "What needs a crane when it gets here?",
         ("Kiln service", "Have the existing pottery kiln serviced just after sunrise.")),
        (("First fitting – 2028-02-01", "My only fitting for the velvet suit is at the tailor on Broad Street."),
         ("First fitting – 2028-02-03", "The same velvet suit fitting at the Broad Street tailor has slipped by two days."),
         "Which tailor has my velvet suit?",
         ("Fitting room appointment", "The cotton jacket is being altered by the tailor in the shopping centre.")),
        (("Launch breakfast", "Founders get pancakes at the lighthouse on Friday."),
         ("Founders' brunch", "Scrap Friday. The kickoff is now waffles on Saturday in the harbour cafe."),
         "Where will the people who started the company eat at kickoff?",
         ("Lighthouse outing", "Our sailing crew races towards the lighthouse after breakfast.")),
        (("Boiler visit", "The one-off annual inspection is booked for the morning of the spring equinox."),
         ("Heat engineer", "The annual checkup was pushed to the afternoon, still on the equinox."),
         "What time is the yearly heating check?",
         ("Heat pump quotes", "The spring quote visit is separate from the yearly boiler inspection.")),
        (("Cousins' toast", "At the reunion we're raising a glass to Mags right after the speeches."),
         ("Reunion running order", "Move the tribute for Mags to just before dessert instead."),
         "Who gets a dedication after the speeches?",
         ("Family reunion menu", "Dessert is apple tart and the toast at breakfast is rye.")),
    ],
    "scope": [
        (("East shed stock", "For the east shed, bin MX-17 contains brass washers."),
         ("Washer inventory", "We've moved the brass washers from east shed MX-17 to the cabinet."),
         "What is inside MX-17 at the east shed?",
         ("West shed stock", "In the west shed, bin MX-17 contains rubber gaskets.")),
        (("Coast edition", "Photo 6 in the beach zine is the long exposure of the breakwater."),
         ("Shoreline booklet", "Replace the long exposure with the gull silhouette on the sixth plate."),
         "What image did I choose for number six by the sea?",
         ("Inland edition", "Photo 6 in the forest zine is the silhouette of an oak.")),
        (("Sunday market", "The stall called Quartz is my sister's secondhand book stand."),
         ("Quartz handover", "My brother has taken over the market book stand from my sister."),
         "Which relative sells used books under a mineral name?",
         ("Quartz", "This is the name of my brother's synth duo, playing at the Sunday market.")),
        (("Basement console", "On our offline lighting rig, scene LX-22 is the violet curtain wash."),
         ("Lighting patch", "Reprogram the basement violet wash on LX-22 to fade to black."),
         "What colour is the curtain cue LX-22 on the offline rig?",
         ("Touring console", "The mobile rig uses LX-22 for a bright amber curtain wash.")),
        (("R&D ledger", "In research only, code PR-31 pays for consumable filters."),
         ("Research purchases", "The department changed its filter account from PR-31 to PR-57."),
         "What do we charge to PR-31 in research?",
         ("Maintenance ledger", "The facilities team uses PR-31 to buy machine oil.")),
        (("Two blue keys", "The small one opens the beach hut. The big one goes to the rowing club."),
         ("Keyring changes", "I returned the larger azure key to the club, keeping the little one for the hut."),
         "Which of the blue keys should I bring if I want to get the oars?",
         ("Blue key fob", "The fob for the gym is blue. It has no connection to the rowing club.")),
    ],
}

# Repeating events with varied date notation, shared names, and ordinary unrelated inserts.
SEPARATE = [
    ("Rooftop supper · 2027-06-19", "Our regular potluck will be at seven on the terrace."),
    ("Kiln delivery 2028-11-09", "A second pottery kiln for a different studio is arriving by crane at sunrise."),
    ("First fitting next winter", "My niece's velvet suit fitting is at the tailor on Broad Street."),
    ("West shed returns", "The west shed team returned bin MX-17 to the supplier."),
    ("Daytime rehearsal", "My string quartet marks the score with pencil at rehearsals."),
    ("Lunch at Quartz", "The cafe called Quartz next to the market serves soup on Sundays."),
    ("Sourdough class", "I booked a floating bread workshop aboard the ferry."),
    ("Basement lighting rental", "The hire fee for the console with LX-22 is forty dollars."),
    ("Compost", "I put coffee grounds in the green container."),
    ("Playing cards", "The joker with a bent corner is missing."),
    ("April bird count", "There were fourteen swifts this time."),
    ("Concert clothing", "The tuxedo buttons are in the top drawer."),
    ("Viola", "My instrument needs a new chin rest."),
    ("Folder tabs", "Use orange for handwritten notes."),
    ("Bath mat", "The bath mat can go in the dryer on low."),
    ("First snow", "A fox left tracks in the driveway."),
]

MULTI = [
    ("What goes in MX-17 in the two sheds?", [18, 42]),
    ("Compare LX-22 on the basement and touring rigs.", [21, 45]),
    ("What are the two different uses of PR-31?", [22, 46]),
    ("Which remotes go with each of my projectors?", [8, 32]),
    ("What do the two zines show in their sixth photo?", [19, 43]),
    ("What are the two uses of the name Quartz at the market?", [20, 44]),
]

UNKNOWN = [
    "What did I pay for the crane?",
    "What is the tailor's phone number?",
    "Who owns the family beach hut?",
    "Which train line does my daughter take?",
    "What brand is the digital projector?",
    "Did the farewell guest like the supper?",
]


def inputs():
    cases = [(family, *row) for family, rows in CASES.items() for row in rows]
    archive = [r[1] for r in cases] + [r[4] for r in cases]
    positives = [(r[0], i, r[2]) for i,r in enumerate(cases)]
    queries = [(r[0], r[3], [i]) for i,r in enumerate(cases)]
    return archive, positives, queries + [("multi", *row) for row in MULTI] + [
        ("unknown", q, []) for q in UNKNOWN]


def expansion():
    # Reused short codes deliberately belong to different namespaces.
    extra = [(f"{area} register {code}", f"Our {area} team uses local number {code} for {item}.")
             for code in ("MX-17", "LX-22", "PR-31")
             for area,item in zip(("rowing", "school", "chess", "farm", "office", "landscaping"),
                                  ("badges", "gloves", "clocks", "tape", "paper", "sand"), strict=True)]
    rng = random.Random(761220)
    for i in range(982):
        place = rng.choice("balcony shed kitchen basement terrace attic market booth hall garden".split())
        obj = rng.choice("remote jar key box sticker shirt sensor curtain filter basket".split())
        color = rng.choice("gold ivory blue violet silver red amber grey".split())
        use = rng.choice(("repairs", "storage", "the raffle", "a guest", "cleaning", "a display"))
        extra.append((f"House clearance lot {i+1}", f"From the {place}, set aside the {color} {obj} for {use}."))
    return extra
