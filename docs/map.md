# Memory map

Run the demo and open [the map](http://127.0.0.1:8770/). It uses fictional data and needs no model.

```powershell
./.venv/Scripts/python.exe -B memory_map.py --demo
```

To inspect your own notes, point the viewer at a HashCue database.

```powershell
./.venv/Scripts/python.exe -B memory_map.py --db memory.sqlite3
```

The viewer opens SQLite read-only. Refresh to see new writes. Press Ctrl+C in the terminal to stop the server.

## Find a note

Press `/` to search or `F` to fit the graph. Drag the background to pan, scroll to zoom or drag a point to move it for this session. Select a point to see its text, links and history. **Focus on memory** shows its immediate neighbors. **List** also includes notes without links.

Each point represents one memory. `M-001` means memory 1. The demo and older databases may show person and observation IDs. Lines show links. Distance has no semantic meaning. Hover over a section link to see the section numbers.

## Read an earlier version

Select a version in the inspector. A live link opens the current memory. A citation marked `R-` opens a particular revision. Revision numbers are local to each memory.

Use **Display** to filter current, pending or scheduled entries. Under **Now**, choose the date you care about and the cutoff for what the assistant knew. Dates start at midnight UTC. **Reset to now** returns to the present.

The graph draws up to 600 points, starting with the selected neighborhood. Search covers the whole snapshot. The list respects the filters. Large databases can be slow because the viewer loads all text and revisions into memory.

## Export a snapshot

Append `--export my-map.html` with a new filename. **The HTML contains the database text**, including old versions and unresolved reports. Anyone with the file can read it. The local server listens only on loopback, where other processes on the computer can reach it.
