# Abletonius

Voice-driven MIDI sketching for Ableton Live 12 on Windows. Experimental. Start with a disposable set, headphones and low monitor volume. Commands act immediately.

See the [five-phase roadmap](ROADMAP.md) for local inference, retrieval, Phase 3 composition and plans for audio analysis and personalization.

## Setup

1. Use Python 3.13 on Windows and install [Ollama](https://ollama.com/download/windows). Live uses its own Python interpreter. Start Ollama, then run these one-time setup commands from the project directory in PowerShell with internet access.

   ~~~powershell
   py -3.13 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe providers.py
   .\.venv\Scripts\python.exe build_knowledge.py --download
   ollama pull qwen3:8b
   ~~~

2. Close Live. Copy the **Abletonius** subdirectory containing __init__.py into the **Remote Scripts** folder inside your Live User Library. Create Remote Scripts if needed. The final path should end in User Library\Remote Scripts\Abletonius\__init__.py.
3. Restart Live. In Settings → Link, Tempo & MIDI choose Abletonius as a Control Surface with input and output set to None. Leave Hot-Swap mode off. After updating, restart both Live and the Python client.
4. Start the local voice client. No API key is needed.

   ~~~powershell
   .\.venv\Scripts\python.exe start.py
   ~~~

   After setup, the default client works offline. Speech uses faster-whisper small.en on the CPU with INT8 and Silero VAD. Planning uses Qwen3 via Ollama on 127.0.0.1:11434. The first command can be slow while the models load. If the server is unavailable, start Ollama and check `ollama list`. Slash commands work without either model.

## Phase 3 — Composition and clip editing

Start with a MIDI track containing a bass instrument. Say “Give me a funky, syncopated four-bar bass line in E Dorian.” The engine chooses rhythm, velocity, scale degrees and articulation locally. Select the clip in Session View and change a note in bar one by hand. Say “Give me a variation of bar four.” The original stays in its slot. The new clip should retain your manual edit.

| Command | Result |
| --- | --- |
| `/styles` | List groove profiles, suggested tempos and presets. |
| `/bass E dorian 4 funk` | Create a bass line on the selected MIDI track. |
| `/drums D minor 4 jungle` | Write a break pattern on an existing kit. |
| `/keys G major 4 one-drop` | Write short offbeat chords on an existing instrument. |
| `/groove F minor 4 liquid 172` | Append drums, bass and keys, set global tempo to 172 and launch three clips. |
| `/clip` | Inspect the current MIDI loop. Rows show pitch, onset relative to loop start, duration and velocity. |
| `/vary 4` | Change timing, articulation and accents in bar four while preserving pitches. |
| `/swing 60 2-4` | Place eligible eighth-note offbeats at 60 percent of each beat in bars two through four. |
| `/humanize 15` | Apply small timing and velocity variations across the loop. |
| `/transpose -12 3-4` | Lower the last two bars of a four-bar clip by an octave. |

The generation syntax is `/groove ROOT MODE BARS STYLE [BPM]`. Single-part commands use the same first four arguments. A full groove creates new tracks, including when the same names already exist. Omit BPM to retain the current tempo. Genre templates assume 4/4. Use whole bars and stay within Live's free slots and the client's 512-note limit per clip. For long, dense drum patterns try a shorter loop. Modes include major, minor, Dorian, Mixolydian, Phrygian, Lydian and harmonic-minor. The generator uses Live's enabled scale when the key and mode are omitted from a recognized genre request. Otherwise the fallback is C major. The separate scale-walk shortcut has its own C major default.

Edits target the highlighted nonempty Session slot on the selected track, then the playing clip, then the only filled slot. If ambiguous, highlight the clip explicitly. The client reads the loop fresh on each edit. Bar numbers start at the loop start and membership follows note onset. The bridge duplicates into the first empty slot, modifies the copied notes and checks the result before launching. No free slot or a changed source stops the edit. `/undo` still applies only to instrument replacements. To return to the earlier phrase, launch its original clip.

### Genre production guides

| Style family | Generator profiles | Example |
| --- | --- | --- |
| [Drum & Bass](knowledge/production/drum-and-bass.md) | `two-step`, `liquid`, `jungle`, `neurofunk` | “Build a four-bar liquid drum and bass groove in F minor at 172 BPM.” |
| [Reggae](knowledge/production/reggae.md) | `one-drop`, `rockers`, `steppers`, `dub` | “Write a four-bar reggae one-drop bassline in A minor.” |
| [Hip-hop](knowledge/production/hip-hop.md) | `hip-hop`, `boom-bap`, `lo-fi`, `trap` | “Make a four-bar boom bap groove in D minor at 93 BPM.” |

Try “How should I build a Reese bass for neurofunk?”, “What is the difference between one-drop and steppers?” or “How do I tune an 808 for trap?” These are production lessons. The generator writes original Session MIDI, not sampled breaks, audio resampling, synth patch design or Arrangement automation. Rebuild the index after updating the guides.

## Phase 2 — Local knowledge and planning

Ask a question by voice or type it at the prompt. Use `/ask` for a read-only question and `/find` to inspect retrieved passages directly. Neither command edits Live. Answers use local Ollama even when cloud planning is enabled. Documentation questions work with Live closed. Questions about the installed inventory or selected track need the running Remote Script.

| Try this | What it does |
| --- | --- |
| `/ask How many tracks does Live 12 Intro support?` | Gives a short answer with its source. |
| `/ask How do I insert a MIDI track on Windows?` | Looks up the Windows shortcut. |
| `/find ableton Reverb decay` | Shows manual passages and section links. |
| `/find integration clip_slots` | Searches the Live Object Model and bridge notes. |
| `/find theory E Dorian` | Searches local music theory notes. |
| `/ask What piano presets do I have installed?` | Includes matching browser entries from Live. Use `/instruments piano` for the full list. |
| `/effects` | Lists audio effects exposed by Live's browser. Restart Live after updating the Remote Script. |

For an actual edit, select a track and try “Make this guitar sound like it's floating in space, with a long ambient decay.” Relevant local planning requests include retrieved guidance and show reference titles. The client checks the Intro track budget, available effect names when supported by the bridge, and device parameters. Newly loaded devices are checked after loading. A later error can still leave earlier changes in place. Manual entries cover multiple editions and may describe a newer Live 12 update than yours.

### Building and maintaining the library

The initial download caches the [Live 12 manual](https://www.ableton.com/en/live-manual/12/welcome-to-live/), selected [Live Object Model](https://docs.cycling74.com/apiref/lom/) pages and [BGE-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5). A short project summary links to [Intro limits](https://help.ableton.com/hc/en-us/articles/206407024-Live-Intro-Features). The CPU embeds passages once and loads the saved vectors into embedded Qdrant on first use. No separate database service is necessary.

Place trusted Markdown, text or text-based PDF files under `.knowledge/sources/<collection>/`. Valid collection names are `ableton`, `capabilities`, `integration`, `theory`, `production`, `plugins` and `preferences`. The last two start empty. Include product and version in the filename or heading. Scanned PDFs need OCR first. The hidden `.knowledge` directory is ignored by Git. Keep it private. The public starter notes live in [knowledge](knowledge/).

Run `.\.venv\Scripts\python.exe build_knowledge.py` to reindex offline after adding or removing files. Use `--refresh` to fetch updated public documentation. Restart the Python client after rebuilding. Rebuilding replaces the searchable snapshot and leaves old cached embeddings on disk. Local reference passages are never passed to the optional OpenAI planner.

Run `.\.venv\Scripts\python.exe evaluate_knowledge.py` to compare local plans with and without retrieval, check cited answers and test a simulated guitar track. It makes no Live edits.

## First session

- Try “Create a bassline in D minor with eighth notes that walks up the scale for two bars and down the scale for the next two bars.” The client calculates this two-part walk directly using Live's meter. In 4/4 it plays 32 notes in 16 beats, repeating the turning note. Specify major, minor, Dorian or Mixolydian. Without a named key the walk defaults to C major because the bridge does not expose Live's scale.

- In a blank set with low monitoring volume, try `/instruments Abel Bass` and then `/demo`. The demo changes the global tempo to 95 BPM, adds three MIDI tracks, loads Abel Bass, 808 Core Kit and Grand Piano, and launches four-bar Session loops together. Type `/stop` to stop playback. Each demo run adds new tracks.
- Try “Create a MIDI track named Bass and load Abel Bass”, “Add a piano track and write a four-bar chord progression in E minor”, “Create a drum track with an 808 kit”, “Switch back to the bass track”, or “What instruments are available?”
- For a full sketch, say “Build a four-bar bass, drums and keys arrangement in E minor at 95 BPM on three new tracks.” This creates Session clips. It does not write to the Arrangement timeline.
- Type /state to check the connection. Look for the selected track, tempo and device names. Type /hum and hum a steady tune into the default microphone. Pause for just over a second to finish. These commands work without a key.
- Press Enter and say “Write a two-bar syncopated E minor bass line.” The app launches a new clip in the first empty slot. Try “Keep the first bar and take the second up an octave.” The previous clip stays available.
- Say “Add Reverb” then “Set Reverb Dry/Wet to 15 percent.” Stock effect discovery depends on Live's browser layout and language. Check the device chain after loading. If unavailable, drag the effect onto the track and use its exact name. Percentages refer to knob travel.
- Type /listen for repeated voice commands. Say “Listen to this melody” and wait for the second Listening prompt before humming. Say “stop listening” or press Ctrl+C to pause. /play and /stop control transport. /quit exits. After an error, /listen waits for a new command without repeating the failed one. Microphone and transcription failures introduce a short delay of up to five seconds.
- Say “slash” followed by a command and its arguments in one utterance. Abletonius prints the shortcut it heard and runs the same handler as the typed command. “Slash styles” lists available styles.
- Say “Slash groove, F minor, four bars, liquid, 172” to create three tracks with instruments. “Groove, F minor, four, liquid, 172” also works. Omit the tempo to keep the current BPM.
- Say “Slash keys, G major, four, one drop” to add a clip to the selected MIDI track. Load an instrument first for single parts such as keys, bass or drums. Saying just “slash keys” prints an example and keeps continuous listening active.
- Pronounce bass normally. Speech recognition uses music vocabulary and corrects “base” to “bass” and “able bass” to “Abel Bass”. Preset and effect matching tolerates spacing, punctuation and small spelling differences. If several matches are too close, say the command again with a more specific name.
- Voice capture waits up to 15 seconds for the first audible sound, then gives you up to 60 seconds to speak, including a 2.5-second quiet pause to finish. In continuous mode, idle windows repeat. If the recording hits its limit or the transcript ends with an unfinished phrase such as “use a”, repeat the full command. Humming retains the 30-second limit and 1.1-second pause. Avoid backing audio in the microphone. Sing one pitch at a time and separate repeated notes. The first stable note starts at beat zero. Vibrato and slides can split notes.
- For a groove on separate tracks, Abletonius checks the plan before changing tempo or loading devices. If the planner supplies track setup but leaves out clips, the client asks for the missing music once before execution.

## Local track and instrument commands

These commands work without an API key. Type one per line.

| Command | Action |
| --- | --- |
| `/tracks` | List regular tracks by number. |
| `/midi Bass` or `/audio Vocals` | Append and select a named track. |
| `/select Bass` or `/select 2` | Select by exact name or one-based number. Use numbers for duplicate names. |
| `/rename Lead Bass` | Rename the selected track. |
| `/instruments` or `/instruments piano` | List available instruments or filter by words. |
| `/refresh` | Rebuild and print the browser index after installing presets. |
| `/instrument Grand Piano` | Load a preset on the selected MIDI track. Its device chain must be empty. |
| `/audition Upright Bass` | Ask Live to play the preset's browser preview without changing the set. |
| `/endpreview` | Stop an Abletonius browser preview. |
| `/replace Upright Bass` | Hot-swap just the instrument on the selected MIDI track. |
| `/undo` | Restore the previous preset from the last Abletonius replacement on this track. |
| `/tempo 95` | Set global tempo. |

The first search indexes Live's Instruments, Drums and Sounds browser categories. Results depend on the installed content and Live version. Identical browser names use the first entry. Plug-in folders are outside this search. If several names match a partial query, use the full preset name. If a preset is missing, choose a listed alternative before creating your arrangement. Leave the selection unchanged until the command finishes.

### Comparing instruments

Try “Audition Upright Bass”, “Stop preview”, “Apply an acoustic bass instrument”, then “Switch it back to the previous instrument”. Preview uses the browser's demo audio when available. Check Live's cue output if silent. To hear your own MIDI, play the clip and use `/replace`.

Replacement targets one top-level instrument, including an entire instrument rack. MIDI clips, track mixer controls and separate effects stay in place. The current instrument's name must identify a preset in the catalog. Save custom instrument settings before replacing it. `/undo` reloads the previous preset by name, so unsaved tweaks and devices inside a customized rack are not restored. It remembers one replacement per track until the Remote Script reloads. For a full edit history use Live's own Undo.

## Design and limitations

The default client keeps audio, commands, Live state and conversation history local, even when OPENAI_API_KEY exists. It never retries failures using the cloud. Exit to clear conversation memory. Continuous listening can capture incidental speech. Model output can be incomplete or musically incorrect. Use a test set first.

### Optional providers

For a lighter local planner run `ollama pull qwen3:4b-instruct` and add `--model qwen3:4b-instruct` to the start.py command. Compare both installed models with `.\.venv\Scripts\python.exe evaluate.py`, or pass just one model name. This times planning on simulated state without touching Live. Add `--wav path\to\test.wav` with a recording of “Set the tempo to 95 beats per minute” to also test local transcription and planning.

For optional paid OpenAI use, install `.\.venv\Scripts\python.exe -m pip install -r requirements-cloud.txt`. Add either or both flags to start.py. The launcher prompts for a session key if OPENAI_API_KEY is unset.

- `--planner openai` sends text commands, track names and types, selected track metadata, device and parameter names, and up to four previous actions including MIDI to OpenAI. Set ABLETONIUS_MODEL to override gpt-4.1-mini.
- `--speech openai` sends speech recordings to OpenAI for transcription, including incidental audio in continuous mode. Raw humming captured by /hum stays local.

The client and Live script exchange expiring JSON files in ~/.abletonius under the same Windows user. Keep this directory private. No network listener or extra Live dependencies. Live processes requests on its display tick. A timeout can mean Live is busy. Inspect the project before retrying. Multi-action requests can partially succeed. Use Live's Undo for corrections.

This version uses text feedback and Session View. It reads manual edits to the selected MIDI loop. It does not analyze the mix. Changes to existing device knobs can affect every clip on that track. Test against your Live build before production use.

Run `.\.venv\Scripts\python.exe -m unittest -v` for offline tests. Hardware, Live and cloud calls require separate smoke testing.
