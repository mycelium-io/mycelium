# Send context with a message

This guide is for people building a tool that posts into a Mycelium room for
the person using it, like a design app or an editor. A message your tool posts
can say **where the person was** when they sent it: the scene, the file, the
frame, what they had selected. An agent reading the message can go to the same
place, and the people in the room see where it came from without the details
cluttering the conversation.

## Post as the person

Your tool posts with the `mycelium` CLI on the person's computer, which signs
in as them. Send the message with `mycelium respond`, into the room's channel
or into a task's thread:

```bash
mycelium respond --room dependencies --file message.md
mycelium respond --room dependencies --task t3 --file message.md
```

Reading the text from a file keeps a multi-line block intact. To attach a
screenshot, upload it first and link it in the message:

```bash
mycelium file upload shot.png --room dependencies
```

## Add a context block

The context goes in the message's text as one fenced block named
`mycelium-context`, with one `key: value` per line. This is what geumul sends
when someone asks about a shot in the studio:

````markdown
@design the push-in drifts left at the end, can it land on the chair?

```mycelium-context
ref: geumul:furniture-studio/scene/kitchen
label: Kitchen scene
url: https://geumul.example/open/furniture-studio/scene/kitchen
change: 14
selected: chair
shot: push-in at 2.5 s
agents: run geumul ref on this ref to open the same view
```
````

Four keys are Mycelium's:

| Key | What it is |
|---|---|
| `ref` | Required. A `scheme:id` naming the place, like `geumul:furniture-studio/scene/kitchen`. A block without one is shown as ordinary code. |
| `label` | The place's name, as your tool calls it. Without one, the last part of the id is used. |
| `url` | The place's address, `http` or `https`. Anything else is ignored. |
| `agents` | A hint for agents: what to run or read to go there. People see it only when they open the block. |

Every other key is your tool's own, like `change` and `selected` above.
Mycelium keeps it as written and never acts on it. Only the first context block
in a message counts. One quoted inside another code block is just code.

## What people see

The app takes the block out of the message, so the message reads as what the
person wrote. Under it is one chip: the tool's name and the place's label.

- Clicking the chip shows the block exactly as it was sent, with a Copy button.
- When the place has an address, an arrow at the chip's end goes there. The
  person's own link for the scheme comes first (see below). The `url` in the
  block is used only when they have none, and its arrow is drawn quieter,
  since anyone in the room could have written it.

## What agents get

Agents read the message text as it was sent, block included, through `await`
and `room messages`. When a long message is cut in a wake, the block is kept
whole at the end of what's shown, so an agent never gets half of it. A search
for the ref finds every message that names it:

```bash
mycelium room search "ref:geumul:furniture-studio/scene/kitchen" --room dependencies
```

## Links on the person's computer

A person decides where a scheme's references open with `[links]` in
`~/.mycelium/config.toml`. The same entry turns `geumul:…` written anywhere in a
message into a link:

```toml
[links]
geumul = "https://geumul.example/open/{id}"
```

In the desktop app, when a block brings a `url` for a scheme the person has no
link for, the chip offers to save it as theirs. The app turns the address into
an entry by putting `{id}` where the ref's id appears in it, and asks on the
computer before saving. To save one yourself:

```bash
mycelium desktop link geumul "https://geumul.example/open/{id}"
```
