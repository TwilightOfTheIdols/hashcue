"""Build a deterministic, synthetic corpus for the local memory stress test."""

import argparse
from contextlib import closing
from pathlib import Path
import random

from memory_db import MemoryStore, encode_vector, unit_vector
from ollama_local import embed


STRESS_DIR = Path(__file__).resolve().parent / ".stress"
STRESS_DB = STRESS_DIR / "episodes.sqlite3"

# Curated groups contain deliberate near misses and cases with no single supported answer.
EPISODES = {
    "montreal": ("Montréal weekend with Maya", {"Arrival": "Maya and I booked VIA Rail to Montréal Central Station.", "Stay": "Our guesthouse is by Jean-Talon Market in Little Italy.", "Pickup": "Andre will collect us at 6:40 p.m. outside the station's de la Gauchetière exit."}),
    "montreal_air": ("Montréal airport pickup with Maya", {"Arrival": "Maya and I fly into Montréal-Trudeau on Friday.", "Stay": "Our airport hotel has a shuttle to downtown.", "Pickup": "The airport van picks us up at 5:15 p.m."}),
    "montreal_ren": ("Montréal itinerary near Jean-Talon", {"Arrival": "Ren and I booked the VIA Rail train to Central Station.", "Stay": "Apartment next to Jean-Talon Market.", "Pickup": "Text Casey at 7:05 p.m. and meet by the station doors."}),
    "northstar": ("Northstar commercial renewal follow-up", {"Meeting": "March renewal call with Jo for the Northstar account.", "Agreement": "Apply a $1,250 service credit on the next invoice.", "Eligibility": "This was the nonprofit pricing plan with annual billing."}),
    "northstar_feb": ("Northstar nonprofit renewal review", {"Meeting": "February finance prep with Jo for the Northstar nonprofit account.", "Agreement": "The proposed service credit was $2,400.", "Eligibility": "Draft proposal only; this was circulated before the March renewal call."}),
    "northstar_lee": ("Northstar March renewal credit", {"Meeting": "March renewal call with Lee for the Northstar enterprise account.", "Agreement": "We agreed a $4,500 credit.", "Eligibility": "Enterprise contract; nonprofit terms are handled by Jo."}),
    "lisbon_apr": ("Lisbon design review with Ren · April", {"Date": "April 16 with Ren and the studio team.", "Room": "We booked Tagus C for the Lisbon design review."}),
    "lisbon_jun": ("Lisbon design review with Ren · June", {"Date": "June 11 with Ren and the studio team.", "Room": "We booked Alfama 2 for the Lisbon design review."}),
    "dentist_old": ("Crown appointment first confirmation", {"Update": "The initial crown appointment message said Tuesday, July 14.", "Arrival": "The original arrival time was 8:15 a.m. This confirmation was superseded after the clinic moved the appointment."}),
    "dentist_new": ("Crown appointment rescheduled by the dentist", {"Update": "The clinic moved the July crown appointment to Thursday, July 16.", "Arrival": "They asked me to show up at 10:35 a.m. The new time replaces the earlier confirmation."}),
    "dentist_other": ("Routine dental cleaning confirmed", {"Update": "Cleaning remains Thursday, July 16 with Sam.", "Arrival": "Please check in at 10:00 a.m. This is the cleaning, not the crown appointment."}),
    "paris": ("May Paris trip itinerary", {"Booking": "The Eiffel Tower summit tickets are for 4:00 p.m. on May 18.", "Food": "Try buckwheat galettes near Montparnasse."}),
    "rooftop": ("Paris windy rooftop viewing", {"Booking": "The windy open-air viewing deck tour starts at 11:00 a.m."}),
    "lake": ("Chicago windy lakefront boat tour", {"Booking": "The tour on the windy lake starts at 1:30 p.m."}),
    "deploy": ("Cedar invoice export release handoff", {"Scope": "Cedar's invoice exporter, staging only, Priya owns the handoff.", "Version": "The approved staging tag is invoice-export-v2.8.3.", "Decision": "Keep last week's config for production until finance signs off."}),
    "deploy_priya": ("Cedar invoice export production handoff", {"Scope": "Priya owns Cedar's invoice exporter production release.", "Version": "The production tag is invoice-export-v2.8.1.", "Decision": "Staging has another build pending finance."}),
    "deploy_birch": ("Birch invoice export staging handoff", {"Scope": "Birch project, invoice exporter, Priya owns staging.", "Version": "The Birch staging tag is invoice-export-v3.0.0."}),
    "curtain": ("Sewing plan for back studio curtains", {"Owner": "Sam is taking point on the back studio curtain install.", "Hardware": "For the matte black 1/2-inch brackets, order SKU BRK-514.", "Room": "This is the back studio beside the loading entrance."}),
    "curtain_alt": ("Front studio curtain hardware", {"Owner": "Sam also owns the front studio install.", "Hardware": "Use SKU BRK-734 for matte black 3/4-inch brackets.", "Room": "Front studio by reception."}),
    "song": ("Vancouver hotel deposit", {"Booking": "I paid a CAD 185 deposit at the Granville guesthouse.", "What was happening": "I was playing New Order's Blue Monday while making the hotel booking."}),
    "song_decoy": ("New Order playlist notes", {"What was happening": "Blue Monday came on during a drive to the rehearsal studio.", "Cost": "The rehearsal studio charged CAD 65 per hour."}),
    "seattle": ("Seattle July weekend notes", {"Transport": "We planned to use the airport light rail and bought a museum admission.", "Open items": "No ferry reservation was made in these notes."}),
    "ferry_other": ("Vancouver Island July ferry", {"Transport": "We booked the Swartz Bay ferry out of Tsawwassen.", "Confirmation": "The Vancouver Island booking reference is VI-20431."}),
    "mural_budget": ("Juniper library mural budget", {"Meeting": "Leila approved the Juniper library mural materials budget on April 8.", "Ceiling": "The ceiling for materials was $860, excluding installation."}),
    "mural_invoice": ("Juniper library mural materials invoice", {"Invoice": "Leila filed invoice JL-407 for the Juniper mural materials on April 19.", "Amount": "The invoice total for materials was $790."}),
    "mural_decoy": ("Juniper library mural installation invoice", {"Invoice": "Invoice JL-470 was the Juniper installation labor bill.", "Amount": "The labor total was $940, tracked apart from the materials budget."}),
    "seoul": ("Seoul museum afternoon with Kim", {"Plan": "Kim and I are meeting after the National Museum of Korea.", "Food": "We picked Gwangjang Market for the food stop after the museum."}),
    "seoul_alt": ("Seoul evening food market with Kim", {"Plan": "After the theater screening, Kim and I planned to grab dinner.", "Food": "We picked Namdaemun Market after the theater."}),
}

CUES = {
    "paris": ("Booking", "the windy one", 'I call the Eiffel Tower booking "the windy one".'),
}

CASES = [
    ("montreal", "I’m looking for the pickup time on my Montréal trip with Maya, the one where we took the train and stayed near Jean-Talon. What time did Andre give me?", ["Maya on the Montréal trip", "VIA Rail train to Montréal", "stay near Jean-Talon", "pickup time"], ["montreal"], [r"\b(?:6:40|18:40)\b"], "answer"),
    ("northstar", "Before I call finance, what credit did we agree to for Northstar in the March renewal with Jo on the nonprofit plan?", ["Northstar March renewal meeting with Jo", "nonprofit annual pricing", "service credit amount"], ["northstar"], [r"\b1,?250\b"], "answer"),
    ("lisbon", "What room did we book for the Lisbon design review with Ren? I may be mixing up the April and June ones.", ["Lisbon design review with Ren", "meeting room booking"], ["lisbon_apr", "lisbon_jun"], [r"(?:april.*june|june.*april)"], "clarify"),
    ("dentist", "After the dentist moved my crown appointment, what time did they say to show up?", ["rescheduled crown appointment", "new arrival time"], ["dentist_new"], [r"\b10:35\b"], "answer"),
    ("windy", "What time was the windy one?", ["the windy one"], ["paris"], [r"\b(?:4(?:\:00)?\s*p\.?\s*m\.?|16:00)\b"], "answer"),
    ("deploy", "I’m writing Priya’s handoff. What’s the approved tag for Cedar’s invoice exporter on staging?", ["Cedar project", "invoice exporter staging handoff with Priya", "approved version tag"], ["deploy"], [r"invoice-export-v2\.8\.3"], "answer"),
    ("curtain", "What SKU did Sam pick for the matte black half-inch curtain brackets in the back studio?", ["back studio curtain install with Sam", "matte black half-inch brackets", "hardware SKU"], ["curtain"], [r"BRK-514"], "answer"),
    ("song", "That New Order track Blue Monday came on again. What was the amount I put down when I last mentioned playing it while booking something?", ["listening to Blue Monday during a booking", "deposit amount paid"], ["song"], [r"\b185\b"], "answer"),
    ("ferry", "Can you remind me what my Seattle ferry confirmation number was for July?", ["Seattle trip in July", "ferry reservation confirmation number"], [], [r"(?:no |can't|couldn't|could not|don't|not |unable|isn't)"], "missing"),
    ("mural", "For the Juniper library mural, was the materials invoice under Leila’s approved ceiling, and by how much?", ["Juniper library mural", "materials budget ceiling approved by Leila", "materials invoice total"], ["mural_budget", "mural_invoice"], [r"\b70\b", r"under|below|less|left"], "answer"),
    ("seoul", "Where did Kim and I decide to eat after the museum in Seoul?", ["Kim after the National Museum in Seoul", "food market choice"], ["seoul"], [r"Gwangjang"], "answer"),
]

PEOPLE = ("Maya", "Alex", "Ari", "Jo", "Sam", "Ren", "Kim", "Casey", "Leila", "Noor", "Andre", "Robin", "Priya", "Jordan", "Morgan", "Taylor")
PLACES = ("Montréal", "Lisbon", "Paris", "Chicago", "Seattle", "Vancouver", "Seoul", "Denver", "Boston", "Dublin", "Portland", "Austin", "Oslo", "Montreal", "Toronto", "Berlin")
PROJECTS = ("Northstar", "Cedar", "Juniper", "Birch", "Meridian", "Harbor", "Mosaic", "Lakeview", "Lumen", "Pinewood", "Studio Field", "Oak & Ink", "Atlas", "Marlow")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


def filler(number):
    rng = random.Random(37_331 + number)
    person, other = rng.sample(PEOPLE, 2)
    place, project, month = rng.choice(PLACES), rng.choice(PROJECTS), rng.choice(MONTHS)
    day, year = rng.randint(1, 27), rng.choice((2023, 2024, 2025, 2026))
    when = f"{month} {day}, {year}"
    hour = f"{rng.randint(1, 12)}:{rng.choice(('00', '10', '15', '20', '30', '40', '45', '55'))} {rng.choice(('a.m.', 'p.m.'))}"
    cost = rng.randrange(35, 2990, 5)
    mode = rng.choice(("train", "airport shuttle", "ferry", "bus", "rental car"))
    stop = rng.choice(("museum", "market", "rehearsal studio", "library", "rooftop terrace", "guesthouse"))
    rows = (
        (f"{place} travel notes · {when}", {"Itinerary": f"On {when} I’m going to {place} with {person} by {mode}. We’ll stop at the {stop}.", "Arrival": f"{other} can meet us around {hour} by the main entrance. Set aside ${cost} for transport and food."}),
        (f"{project} account check-in · {when}", {"Meeting": f"{person} and {other} reviewed {project}'s renewal on {when}. We covered annual pricing and current usage.", "Decision": f"Finance proposed ${cost} as next quarter’s credit. Check with {person} before sharing the number externally."}),
        (f"{place} design review · {when}", {"Invite": f"{person} and {other} will review {project} in {place} at {hour}. Share the updated layouts before the call.", "Venue": f"The room beside the {stop} is reserved, suite {rng.randrange(20, 850)}. Bring printed proofs."}),
        (f"{project} deployment notes · {when}", {"Handoff": f"{person} will run {project}'s staging export with {other} at {hour}. Use the existing test account.", "Version": f"The staging tag is export-v{rng.randint(1, 5)}.{rng.randint(0, 12)}.{rng.randint(0, 20)}. Keep the production version pinned for now."}),
        (f"{place} provider appointment · {when}", {"Calendar": f"Move the appointment with {person} in {place} to {when}. I sent {other} the updated invitation.", "Arrival": f"Check in at {hour} near the {stop}. The old confirmation time has been replaced."}),
        (f"{project} studio purchasing · {when}", {"Hardware": f"{person} selected black fasteners and a spare mounting kit for the {project} fit-out.", "Order": f"{other} requested SKU BRK-{rng.randrange(100, 999)}. The approved spend is ${cost}; verify the measurements before ordering."}),
        (f"{project} receipts · {when}", {"Approval": f"{person} signed off on the materials budget for {project} in {place}. We’re keeping labor on its own cost line.", "Invoice": f"Reference {project[:2].upper()}-{rng.randrange(1000, 9999)}. Pay the ${cost} invoice once {other} confirms delivery."}),
        (f"{place} afternoon plans · {when}", {"Calendar": f"{person} is joining me at the {stop} before we meet {other}. The reservation is under my name.", "Food": f"Look for a market or bakery after {hour}. Set a group budget of ${cost % 110 + 20}."}),
    )
    return rows[number % len(rows)]


def insert_batch(store, episodes):
    texts = []
    for _, title, sections, extra in episodes:
        prompts = [f"{label}: {body}" for label, body in sections.items()]
        texts += ["\n".join([title, *prompts]), *prompts]
        if extra:
            texts.append(extra[1])
    vectors = iter(zip(texts, embed(texts), strict=True))
    with closing(store.connect()) as connection, connection:
        for key, title, sections, extra in episodes:
            memory_id = connection.execute("INSERT INTO memories(title) VALUES (?)", (title,)).lastrowid
            if key:
                connection.execute("INSERT INTO stress_targets VALUES (?, ?)", (key, memory_id))
            section_ids = {None: None}
            for label, body in sections.items():
                section_ids[label] = connection.execute(
                    "INSERT INTO sections(memory_id, label, body) VALUES (?, ?, ?)", (memory_id, label, body)
                ).lastrowid
            targets = [(label, None) for label in section_ids]
            if extra:
                targets.append((extra[0], extra[2]))
            for label, source in targets:
                cue, vector = next(vectors)
                binary = encode_vector(unit_vector(vector))
                connection.execute(
                    "INSERT INTO cues(memory_id, section_id, cue_text, source, vector) VALUES (?, ?, ?, ?, ?)",
                    (memory_id, section_ids[label], cue, source, binary),
                )


def prepare(count):
    if count < len(EPISODES):
        raise ValueError(f"Use at least {len(EPISODES)} episodes.")
    STRESS_DIR.mkdir(exist_ok=True)
    store = MemoryStore(STRESS_DB)
    with closing(store.connect()) as connection, connection:
        connection.execute("CREATE TABLE IF NOT EXISTS stress_targets(key TEXT PRIMARY KEY, memory_id INTEGER)")
        existing = connection.execute("SELECT count(*) FROM memories").fetchone()[0]
    if existing == 0:
        insert_batch(store, [(key, title, sections, CUES.get(key)) for key, (title, sections) in EPISODES.items()])
        existing = len(EPISODES)
    for start in range(existing, count, 32):
        end = min(start + 32, count)
        insert_batch(store, [(None, *filler(index), None) for index in range(start, end)])
        if end == count or (end - len(EPISODES)) % 256 == 0:
            print(f"Stored {end:,} episodes", flush=True)
    if existing >= count:
        print(f"Reusing {existing:,} episodes in {STRESS_DB}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--episodes", type=int, default=5_000)
    prepare(parser.parse_args().episodes)
