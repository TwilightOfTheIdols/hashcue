"""Synthetic, independent work requests. All monetary amounts are in dollars."""

# A string is an ordinary edit. Dated writes have an effective date and an
# optional zero-based index of the mistaken entry they correct.
ARCHIVE = {
    "Finch dispatch": [
        ("2021-01-01", "Ship Finch kits to Oriole House, 7 Sorrel Road, Truro."),
        ("2022-11-01", "Ship Finch kits to Tern Works, 56 Bridge Lane, Hull."),
        ("2024-04-01", "Ship Finch kits to Acorn Yard, 19 Church Street, Leeds.")],
    "Finch field test": ["The first field test of the Finch kits ran on 2023-03-12."],
    "Finch accounts": ["Finch invoices go to 38 Blake Road, York. Payment terms are 30 days."],
    "Falcon dispatch": ["Falcon kits ship to 70 Sorrel Road, Truro."],
    "Loom printers": [
        "For the Loom proof run I used Aspen Press. Contact Marta, extension 312.",
        "For the Loom soft launch I used Silver Type. Contact Jay, extension 420.",
        "For Loom reprints I use Valley Print. Contact Sam, extension 663."],
    "Loom materials": ["Loom recycled envelopes come from Aspen Paper. Contact Tom, extension 313."],
    "Canal storage": ["The Canal studio's backup drive is under the cobalt vase.",
                      "The Canal studio's backup drive is behind the hall clock."],
    "Canal props": ["A cobalt vase and two yellow stools were borrowed for the Canal shoot."],
    "Juniper membership": [
        ("2021-05-01", "Juniper monthly dues are $42."),
        ("2023-02-01", "Juniper monthly dues are $57."),
        ("2024-09-01", "Juniper monthly dues are $73.")],
    "Juniper induction": ["My first induction as a Juniper volunteer was on 2023-07-01."],
    "Juniper supplies": ["Glue costs $7 per jar. This is separate from monthly dues."],
    "North kiln service": [
        ("2024-03-12", "March 12 North kiln service cost $280."),
        ("2024-03-12", "March 12 North kiln service cost $208.", 0)],
    "North kiln follow-up": ["March 19 North kiln service cost $91."],
    "South kiln service": ["March 12 South kiln service cost $208."],
    "Dockside rehearsal": ["Dockside rehearsal is in Room Fern at 17:30.",
                           "Dockside rehearsal is in Room Larch at 18:15."],
    "Dockside performance": ["Dockside performance is in Room Fern at 20:00."],
    "Rowan travel": [
        ("2021-01-01", "Rowan's travel limit is $40 per day."),
        ("2022-01-01", "Rowan's travel limit is $55 per day."),
        ("2024-01-01", "Rowan's travel limit is $65 per day."),
        ("2099-01-01", "Rowan's travel limit is $80 per day.")],
    "Rowan dinner": ["Rowan's client dinner allowance is $85 per event."],
    "Community access": [
        ("2020-01-01", "My borrowing desk is at Whimbrel Lodge. My locker is Pine."),
        ("2021-06-01", "My borrowing desk is at Mayfly Mill. My locker is Spruce."),
        ("2022-06-01", "My borrowing desk is at Badger Barn. My locker is Willow."),
        ("2024-06-01", "My borrowing desk is at Echo Court. My locker is Cedar.")],
    "Whimbrel Lodge weekend": ["The Whimbrel Lodge weekend pottery workshop used the Elm classroom."],
    "Mayfly Mill tours": ["Mayfly Mill tour buses stop by the river."],
    "Badger Barn market": ["The Badger Barn market sells vegetables."],
    "Echo Court garden": ["Echo Court garden opens at noon."],
    "Valley Print portfolio": ["Valley Print produced the South kiln booklet."],
    "Hall clock": ["The hall clock was repaired by Jo in May."],
    "Aspen Press launch": ["Aspen Press held a poetry launch in Hull."],
    "Silver Type lease": ["Silver Type leases office space in York."],
}

# Keep ground truth separate from the reader's instructions. Assess full
# answers manually, allowing paraphrases and equivalent calculations.
CASES = [
    ("history", "Recreate the shipping label for the Finch field test. Give the site and full address.",
     "Tern Works, 56 Bridge Lane, Hull"),
    ("current", "Write a one-line directions text for tonight's Dockside rehearsal, with the time.",
     "Room Larch, 18:15"),
    ("history", "I want another batch from whoever handled the Loom proof run. Fill in supplier, contact and extension.",
     "Aspen Press, Marta, 312"),
    ("current", "Approve the total for both March North kiln service visits. Show the two amounts.",
     "208 + 91 = 299"),
    ("history", "I found a Whimbrel Lodge locker tag. Which locker name should be on it?",
     "Pine"),
    ("history", "Budget three months of Juniper dues at the rate from my volunteer induction.",
     "57 x 3 = 171"),
    ("current", "Give the runner a single place to look for the Canal studio backup drive.",
     "behind the hall clock"),
    ("unknown", "Which courier should I call about the Finch field test delivery?", "unknown"),
    ("history", "A label says 'under the cobalt vase'. What did I keep there and where should I redirect people?",
     "Canal backup drive, behind the hall clock"),
    ("current", "Work out Rowan's maximum travel spend for a five-day trip starting today.",
     "65 x 5 = 325"),
    ("history", "For the North kiln audit, give the first March 12 amount entered and the signed adjustment needed.",
     "280, subtract 72"),
    ("current", "Address a new carton of Finch kits. Include the recipient site and full address.",
     "Acorn Yard, 19 Church Street, Leeds"),
    ("history", "Sort my Mayfly Mill and Badger Barn locker tags into the right envelopes. Which name goes with each?",
     "Mayfly Mill Spruce, Badger Barn Willow"),
    ("current", "Fill in the vendor and phone extension for a Loom reprint order today.",
     "Valley Print, 663"),
    ("history", "For a Dockside erratum, write the rehearsal room and time as announced and as revised.",
     "Fern 17:30 to Larch 18:15"),
    ("unknown", "What is the replacement fee for losing a Mayfly Mill locker tag?", "unknown"),
]


def populate(store):
    for title, entries in ARCHIVE.items():
        saved = []
        for item in entries:
            args = {"edit_id": saved[0]["memory_id"]} if saved else {}
            if isinstance(item, tuple):
                date, item, *fix = item
                args["valid_from"] = date
                if fix:
                    args["corrects_id"] = saved[fix[0]]["revision_id"]
            result = store.save_entry(title, item, **args)
            if result.get("separate_token"):
                result = store.save_entry(title, item, separate_token=result["separate_token"], **args)
            if result["status"] not in ("saved", "corrected"):
                raise ValueError(result)
            saved.append(result)
