"""Create the second retrieval corpus without reusing the first corpus's episodes."""

import argparse
from contextlib import closing
from dataclasses import dataclass
import hashlib
from pathlib import Path
import random

from memory_db import MemoryStore
from stress_data import STRESS_DIR, insert_batch


HOLDOUT_DB = STRESS_DIR / "holdout_v1.sqlite3"
TOWNS = ("Tacoma", "Duluth", "Boise", "Eugene", "Flagstaff", "Toledo", "Asheville", "Bellingham", "Providence")
VENUES = ("Foghorn Hall", "Silver Birch Annex", "Red Kite Library", "Tern House", "Glacial Shed",
          "The Arc Room", "Cinder Block Studio", "Glass Orchard", "Rain Barrel Depot")
PEOPLE = ("Inez", "Tobin", "Anika", "Caleb", "Nia", "Omar", "Bex", "Ingrid", "Devon")
PROJECTS = ("Harbor Voices", "River Glass", "Paper Lantern", "Field Reel", "Night Orchard",
            "Open Loom", "Front Porch Archive", "Lantern Radio", "Skyline Makers")
ALIASES = ("the blue spool", "the library ladder", "bathtub bells", "the cinnamon switch",
           "the paper whale", "the copper key", "the teacup trolley", "the salt envelope", "third bell")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December")


@dataclass(frozen=True)
class Question:
    key: str
    family: str
    text: str
    facets: tuple[str, ...]
    gold: tuple[str, ...]


def fixture():
    episodes = []
    questions = []
    for i, (town, venue, lead, project, alias) in enumerate(zip(TOWNS, VENUES, PEOPLE, PROJECTS, ALIASES, strict=True)):
        substitute = PEOPLE[(i + 3) % len(PEOPLE)]
        day = 10 + i

        def episode(key, title, sections, cue=None):
            key = f"{i}-{key}"
            episodes.append((key, title, sections, cue))
            return key

        def question(family, text, facets, *gold):
            questions.append(Question(f"{family}-{i + 1}", family, text, facets, gold))

        approved = episode("permit-final", f"{project} approved outdoor playback", {
            "Assignment": f"{lead} signed the May screening clearance for the courtyard behind {venue} in {town}.",
            "Approved setting": f"For the outdoor public playback at {venue}, the permitted sound level is {61+i} dBA at the property line.",
            "Instructions": "Keep a copy of the signed permit at the mixing table."})
        episode("permit-draft", f"{project} {town} outdoor playback permit draft", {
            "Assignment": f"{lead}'s unsigned May draft proposed an outdoor courtyard screening behind {venue}.",
            "Proposed setting": f"The draft suggested {72+i} dBA; this limit was not signed or approved."})
        episode("permit-other", f"{project} indoor rehearsal approval", {
            "Assignment": f"{lead} ran the indoor rehearsal at {venue} in {town} in May.",
            "Setting": f"The rehearsal approval mentioned {79+i} dBA for indoors only."})
        episode("permit-future", f"{project} outdoor playback renewal", {
            "Assignment": f"{substitute} signed a June renewal for the same courtyard at {venue}.",
            "Approved setting": f"The June renewal has a {66+i} dBA limit."})
        question("near_twins", (
            f"What's the signed outdoor sound cap for {project} at {venue}? I need {lead}'s May decision."
            if i % 2 else f"For the May courtyard screening at {venue}, how loud did {lead} actually permit {project} to run?"
        ), (project, f"{venue} outdoors", f"{lead} signed May clearance", "property line sound limit"), approved)

        episode("route-initial", f"{town} tool-library cart delivery", {
            "Booking": f"The first plan was to bring the tool-library cart to {venue} on August {day} at 08:30.",
            "Status": f"{lead} asked us to hold the slot until the street closure notice came through."})
        revised = episode("route-final", f"Dispatch change for {venue}", {
            "Reason": f"The street closure in {town} moved August {day}'s tool-library cart delivery.",
            "Current dispatch": f"{lead} confirmed the replacement arrival window starts at 13:{i * 5:02d}. It supersedes the morning plan."})
        episode("route-other", f"{venue} book-cart arrival notice", {
            "Booking": f"The book cart still arrives at {venue} at 11:20 on August {day}; {lead} handles access.",
            "Status": "The book cart is a different delivery from the tool-library cart."})
        question("updated", (
            f"After they posted the street closure, what's the new arrival time for the tool-library cart at {venue}?"
            if i % 2 else f"The morning tool-library delivery in {town} got moved on August {day}. When does the replacement slot start?"
        ), (f"tool-library cart at {venue}", f"August {day} street closure", "replacement arrival time"), revised)

        alias_key = episode("alias-original", f"{project} archival equipment case", {
            "Packing note": f"{lead} put the calibration meter for {project} in the {venue} equipment cage.",
            "Release desk": f"Collect the meter from locker A-{31+i} on Thursday afternoon in {town}."},
            ("Release desk", alias, f"{lead} said: I call the calibration meter for {project} '{alias}'."))
        episode("alias-semantic", f"{project} return-bin labels", {
            "Contents": f"The volunteer donated a prop labelled {alias} at the {town} costume sale.",
            "Shelf": "Costume props have a blue sticker and go in bin M-52 at the resale shop."})
        if i % 3 == 2:
            other = episode("alias-share", f"{project} backup equipment case", {
                "Packing note": f"The backup calibration meter belongs to {substitute}'s off-site crew at {venue}.",
                "Release desk": f"The backup case can be collected from locker C-{41+i} on Friday."},
                ("Release desk", alias, f"{substitute} also calls the backup meter '{alias}'."))
            question("shared_alias", f"Which locker is '{alias}' in for {project}? I might be mixing up the two crew cases.",
                     (alias, f"{project} equipment cases", "locker pickup"), alias_key, other)
        elif i % 3 == 1:
            alias_words = alias.removeprefix("the ").split()
            near_alias = " ".join(reversed(alias_words))
            question("alias_reworded", f"Which pickup locker had the calibration meter we nicknamed after a {near_alias}, for {project}?",
                     (f"{project} calibration meter", near_alias, "pickup locker"), alias_key)
        else:
            question("exact_alias", f"Which locker did you say {alias} was in?",
                     (alias, "equipment pickup locker"), alias_key)

        promised = episode("grant-plan", f"{project} accessibility grant decision", {
            "Decision": f"At the {town} board meeting on October {day}, {lead} capped accessibility equipment at ${1100+i*40}.",
            "Exclusion": "Interpretation services come from another budget and should not count against the equipment cap."})
        invoice = episode("grant-invoice", f"{project} paid accessibility receipt", {
            "Receipt": f"The accessibility equipment vendor's final October receipt was ${870+i*30} for induction loops and receivers.",
            "Status": f"{lead} marked this as the paid equipment receipt for {project} in {town}."})
        episode("grant-decoy", f"{project} accessibility invoice for interpreters", {
            "Receipt": f"The October interpretation contractor invoiced ${770+i*30} and {lead} marked it paid.",
            "Exclusion": "Interpretation services are separate from equipment and have no equipment line item."})
        question("two_records", f"Did {project}'s accessibility equipment receipt come in under the October cap, and by how much?",
                 (project, "October accessibility equipment spending ceiling", "final paid equipment receipt"), promised, invoice)

        amount = episode("handoff-cost", f"{venue} equipment loan deposit", {
            "Loan": f"For the December handoff of the {project} mobile exhibit, the deposit at {venue} is ${320+i*20}.",
            "Note": "The deposit is refundable after inspection."})
        access = episode("handoff-access", f"{venue} exhibit door handoff", {
            "Loan": f"The December {project} exhibit should be collected through the courtyard door at {venue}.",
            "Access": f"The door is staffed from 16:{i * 5:02d} to 18:00 by the loan desk."})
        signer = episode("handoff-sign", f"{project} loan paperwork", {
            "Loan": f"For the December {venue} equipment handoff, {substitute} is the named insurance signatory.",
            "Note": "The loan desk keeps the signed form with the packing sheet."})
        inventory = episode("handoff-contents", f"{project} exhibit packing inventory", {
            "Loan": f"The December {venue} handoff inventory includes {4+i} padded cases and one floor stand.",
            "Note": f"Call {lead} only if a padded case is absent."})
        episode("handoff-other", f"{venue} November exhibit handoff", {
            "Loan": f"The November {project} pilot used a street door, ${570+i*10} deposit, {lead} as signatory, and 2 cases.",
            "Status": "This was the pilot run, before the December public exhibit."})
        question("four_records", f"Make me a quick December {project} handoff checklist for {venue}: deposit, courtyard-door hours, insurance signer, and padded-case count.",
                 (f"December {project} deposit", "courtyard door access hours", "insurance signatory", "padded case count"),
                 amount, access, signer, inventory)

        episode("certificate-todo", f"{project} lift safety paperwork for {venue}", {
            "Work": f"We asked {lead} to order the annual passenger lift inspection in {town} for September.",
            "Status": "The request is still pending. There is no certificate number in this paperwork."})
        episode("certificate-wrong", f"{venue} food-service inspection certificate", {
            "Certificate": f"The September kitchen inspection at {venue} uses certificate FS-{800+i}.",
            "Scope": "This covers food-service equipment rather than the passenger lift."})
        question("missing", f"What's the September passenger-lift inspection certificate number for {venue} in {town}?",
                 (f"September passenger lift inspection at {venue}", "issued certificate number"))
    return episodes, questions


def background(index):
    rng = random.Random(740_927 + index)
    town, venue, lead, project = (rng.choice(values) for values in (TOWNS, VENUES, PEOPLE, PROJECTS))
    when = f"{rng.choice(MONTHS)} {rng.randrange(1, 28)}, {rng.randrange(2022, 2027)}"
    role, item = rng.choice(("registrar", "warehouse coordinator", "collections steward", "print lab lead")), rng.choice(("tripod", "booth panel", "lectern", "battery tester", "trolley", "canvas", "mixer"))
    token = rng.randrange(100, 950)
    time = f"{rng.randrange(8, 19):02d}:{rng.choice(('00', '15', '25', '30', '45'))}"
    rows = (
        (f"{project} digitization desk · {when}", f"{lead} logged the accession box at {venue}.", f"The {item} label carries registration code AR-{token}. Hand it to the {role} before {time}."),
        (f"{venue} garden co-op notice · {when}", f"{lead} posted the irrigation rota after the gate closure in {town}.", f"Sign out key {token}, return the {item} by {time}, and log repairs separately."),
        (f"{project} community radio sound check · {when}", f"{lead} arranged the public playback at {venue}; the mix faces the door.", f"Aim for {rng.randrange(52, 83)} dBA. Arrival is {time} and the {item} has to stay outside."),
        (f"{venue} print-lab equipment loan · {when}", f"The {role} arranged a {project} equipment handoff with {lead} in {town}.", f"The pickup locker is L-{token}. Bring a ${rng.randrange(20, 900)} deposit for the {item}."),
        (f"{town} cooperative grant closeout · {when}", f"{lead} signed the equipment reimbursement packet for {project}.", f"Invoice CO-{token} covers a ${rng.randrange(200, 1600)} bill. Catering comes from a separate budget."),
        (f"{town} community cart dispatch · {when}", f"{lead} moved the supply cart from {venue} because the alley is closed.", f"The new pickup starts at {time}; the {role} has a list of {token % 12 + 1} pieces."),
        (f"{venue} volunteer safety log · {when}", f"The {role} reviewed the inspection paperwork with {lead} in {town}.", f"Ref IN-{token} covers the shelving and loading cart. The next walkthrough begins at {time}."),
        (f"{project} mobile-display field note · {when}", f"{lead} transferred the {item} in {town} for the next {venue} exhibit.", f"Pack {token % 10 + 1} cases, leave through the side door, and have the {role} check the inventory."),
    )
    title, context, detail = rows[index % len(rows)]
    return None, title, {"Context": context, "Recorded details": detail}, None


def prepare(count):
    episodes, questions = fixture()
    if count < len(episodes):
        raise ValueError(f"At least {len(episodes)} episodes are required for the held-out cases.")
    STRESS_DIR.mkdir(exist_ok=True)
    store = MemoryStore(HOLDOUT_DB)
    corpus = episodes + [background(i) for i in range(count - len(episodes))]
    random.Random(198_239).shuffle(corpus)
    fingerprint = hashlib.sha256(Path(__file__).read_bytes() + str(count).encode()).hexdigest()
    with closing(store.connect()) as connection, connection:
        connection.execute("CREATE TABLE IF NOT EXISTS stress_targets(key TEXT PRIMARY KEY, memory_id INTEGER)")
        connection.execute("INSERT OR IGNORE INTO settings VALUES ('holdout_fingerprint', ?)", (fingerprint,))
        saved = connection.execute("SELECT value FROM settings WHERE name = 'holdout_fingerprint'").fetchone()[0]
        if saved != fingerprint:
            raise ValueError("Existing holdout_v1.sqlite3 has a different fixture fingerprint. Preserve it and use a new database for a different fixture.")
        existing = connection.execute("SELECT count(*) FROM memories").fetchone()[0]
    for start in range(existing, count, 32):
        end = min(start + 32, count)
        insert_batch(store, corpus[start:end])
        if end == count or end % 256 == 0:
            print(f"Stored {end:,} new episodes", flush=True)
    with closing(store.connect()) as connection:
        saved_keys = {row[0] for row in connection.execute("SELECT key FROM stress_targets")}
    if saved_keys != {key for key, *_ in episodes}:
        raise RuntimeError("The held-out corpus is missing labelled episodes.")
    print(f"Ready: {count:,} held-out episodes, {len(questions)} questions, fixture {fingerprint[:12]}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--episodes", type=int, default=3_000)
    prepare(parser.parse_args().episodes)
