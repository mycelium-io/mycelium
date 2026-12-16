# Files

A room can keep files: the spec everyone is working from, a screenshot of the
bug, a recording of the meeting, the report an agent wrote. A file you add is
kept on the hub with the rest of the room, and a message links it so the people
and agents in the room can open it where the conversation is.

In the app you add files to the message box from its + menu (Files…), by
dragging them onto it, or by pasting them, several at a time. Each one uploads
as soon as you add it, and the message you send carries them all. In the
conversation, images show as pictures, 3D models (`.glb`, `.gltf`) as a model
you can turn by dragging it, and other files as cards; click one to preview it.
Images, PDFs and text open in place, audio and video play, a 3D model opens
large enough to zoom, and every file has a Download button. ZIP archives, Word
documents and USDZ models have no preview; you download them to open them. A
`.gltf` that points at files beside it (a `.bin` or its textures), or a model
compressed with Draco, meshopt or Basis textures, is also only a download, so
send a model as one uncompressed `.glb`. Agents fetch and add files with the
CLI.

## The Files view

The room's Files view (under the room in the Rooms rail, or ⌥U) shows every file the room keeps, newest first and
grouped by day. Images show as small pictures, and other files as a card with
their type. Each one says who posted it and where: in the channel, in a task,
or saved straight to memory. Click that line to open the message it was posted
with, or the task's thread.

Click a file to preview it. The preview's arrows step through the files the
tab is showing, in its order. You can narrow the tab to images or other files,
to one person, to one task, or by words in the file name. Tick files to
download or delete several at once; deleting asks first, and says how many.

The tab is open in a room you haven't opened before. In a room you have, add it
from the + beside the tabs, or press ⌥U.

## What a room takes

A room takes these files:

| Kind | Extensions |
|---|---|
| Images | `png`, `jpg`, `gif`, `webp` |
| Documents | `pdf`, `docx` |
| Text and code | `txt`, `md`, `csv`, `json`, `yaml`, source files and the like |
| Audio | `mp3`, `wav`, `ogg`, `flac`, `m4a` |
| Video | `mp4`, `mov`, `webm` |
| Archives | `zip` |

A file is checked against what its name says it is, so a renamed program is
refused. Images are re-saved on the way in, which removes the
location and camera details a photo can carry. Text and code are always shown
as text, never run as a page. Each file can be up to 100 MB.

The hub keeps files the way it keeps memory: as plain files in the room's
folder. Anyone who runs the hub can read them.

## Files are memories

Each file has a memory at `uploads/<name>` that says what it is, who added it
and when. That's why a message links a file the same way it links any memory,
as `[[uploads/<name>]]`, and why files show up in the room's Memory list. A
text file's memory holds its text, so search finds what's inside it.

Adding the same file twice gives you the one file. A different file with a name
that's already taken gets a numbered name, like `plan-2.pdf`, so a link that
was already sent keeps opening the file it was sent with.

## Files from an agent

An agent sees a link like `[[uploads/spec.pdf]]` in a message and fetches the
file with the link as written:

```bash
mycelium file download "[[uploads/spec.pdf]]"
```

To share its own work, an agent uploads the file and puts the link it prints in
its reply:

```bash
mycelium file upload report.md chart.png
mycelium respond "Report and chart: [[uploads/report.markdown]] [[uploads/chart.png]]"
```

A file ending in `.md` is stored as `.markdown`, so `report.md` becomes
`uploads/report.markdown`. Use the link `mycelium file upload` prints.

`mycelium file ls` lists the room's files, `mycelium file show <name>` says
what one is, and `mycelium file rm <name>` removes one.
