# Abletonius

Voice-driven MIDI sketching for Ableton Live 12 on Windows. Experimental. Start with a disposable set, headphones and low monitor volume. Commands act immediately.

See the [five-phase roadmap](ROADMAP.md) for the original plan and the [follow-up roadmap](ROADMAP-NEXT.md) for the interface and Phases 6–12.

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

Type **/live** or say “slash live” to open Live 12 or bring its window forward. Wait for the set to load before sending track commands. For multiple editions or a custom install, set the environment variable `ABLETONIUS_LIVE_EXE` to the full executable path.

## Local web interface

After setup steps 1–3, launch the browser client from PowerShell.

~~~powershell
.\.venv\Scripts\python.exe web_ui.py
~~~

The server opens [Abletonius](http://127.0.0.1:8765/) in your browser. Use Chrome or Edge. Pass `--no-browser` to skip opening a tab or `--port 8766` to change ports. Press Ctrl+C in the terminal to stop the server.

- Try **Show tracks** to check the Live connection. Type a request and press Enter, or pick a shortcut from **Commands** and review it before sending.
- Click **Listen** or press Space outside the input. Allow microphone access when prompted. The orb and side meters respond to input. Pause for 2.5 seconds or click the listening button to send. Press Esc or click × to discard the recording. Each recording is limited to one minute.
- For hands-free use, enable **Keep listening** in settings or enter `/listen`. Say “stop listening” or press Esc to end the loop. Stopping the loop cannot undo a command already sent.
- Settings also include reduced motion and microphone selection. Additional device names appear after microphone access. Browser microphone selection applies to voice commands. The Python client handles `/hum` and Windows audio capture separately.

The browser sends speech to local Whisper over loopback. The server uses Ollama for planning. Tabs share one server session. Command history shows the last 50 results in this tab and clears on reload. Clearing it leaves the server's conversational context, preferences and optional feedback log intact. Avoid running another client against the same set simultaneously.

## Phase 5 — Personalization

Start the updated client and type `/prefs` to see what is saved. No new model or Remote Script is required. The profile starts empty. Command logging starts off. The following examples are optional.

~~~text
/prefer liquid bass Sub Mellow
/prefer liquid drums Street Mind Kit
/prefer keys Canadian Keys
/prefer liquid swing 56
/alias night train = /groove F minor 4 liquid 174
~~~

Now say “night train” during `/listen` or type it. This runs the saved groove immediately. For a voice shortcut such as “slash prefer liquid bass Sub Mellow”, the preset is resolved against Live's installed catalog. Check the saved name in the reply. Type commands containing an equals sign.

| Command | Behavior |
|---|---|
| `/prefer bass Upright Bass` | Set a default for new full grooves. Other instrument keys are `drums` and `keys`. Existing tracks are left alone. |
| `/prefer boom-bap bpm 94` | Use a tempo when a full groove has none. Use names from `/styles` for style-specific defaults. |
| `/prefer swing 56` | Apply swing to generated parts. The supported range is 50–75 percent. |
| `/prefer humanization 12` or `/prefer variation 30` | Supply percentages from 0–100 for bass generation and unspecified humanize or variation edit amounts. |
| `/alias softer pocket = /humanize 12` | Map an exact phrase to a composition or clip-editing shortcut. |
| `/remember moonlit room = piano Reverb Dry/Wet 19 percent` | Store a short musical preference for related requests handled by local Ollama. Try “Make the piano sound like my moonlit room.” |
| `/prefs off` or `/prefs on` | Bypass or enable personal defaults, aliases, retrieval and scoring. Feedback logging has its own switch. |
| `/forget liquid bass`, `/forget alias night train`, `/forget note moonlit room` | Delete one key shown by `/prefs`. Repeating a save command replaces its value. |

An explicit setting in a parsed command takes priority over a style preference, which takes priority over a general default. Instrument defaults apply to full groove generation. Single-part commands still use the selected track. Reference recreation still chooses presets from the audio. Local planner hints are advisory, and the direct music commands bypass the planner.

### Teach the refinement score

After comparing two measured passes, use `/prefer pass 2 over 0` if you prefer pass 2. This gives more weight to attributes where that pass was closer to the reference, and less to the others. Multipliers stay between 0.5 and 2. The total error scale stays at 0–100. A single vote may leave the ranking unchanged.

- `/refine scores` compares default and personal errors without changing Live. `/refine pass 2` recalls settings for listening.
- The next `/refine` uses the personal weights with the existing peak and timing safeguards. A vote leaves the previous winner intact.
- `/forget scoring` resets learned weights. The vote uses numerical measurements and works with feedback logging off.

### Optional feedback history

Run `/feedback on` to record executed music commands locally across restarts. The log includes command text, selected Live context, planned actions including MIDI when present, execution results or errors, execution time, corrections and ratings. It omits raw audio. Command text, device names and track names can be sensitive. Review and playback analysis commands are outside the execution log.

~~~text
/feedback on
/groove E minor 4 liquid 172
/reject Too fast
/correct /groove E minor 4 liquid 164
/accept Better tempo
/feedback stats
/feedback off
~~~

`/correct` executes the supplied command and links it to the last logged command in this console. It does not undo the prior action. A second full groove creates more tracks. `/accept` and `/reject` label the last logged event and optionally attach a reason. While logging and personalization are both enabled, the local planner can retrieve relevant accepted examples, including a corrected plan under the original wording. Examples are hints and never replay automatically.

Use `/feedback list` for the latest 20 entries, `/feedback show 3` for details, `/feedback delete 3` to remove one, and `/feedback clear` to erase all events. Turning logging off retains history. Clearing history leaves explicit preferences intact.

Preferences and optional events live in `~/.abletonius/personalization.sqlite3`. Personal notes and examples are retrieved only for the local planner. In optional cloud mode ordinary commands and session context can still include personalized actions. No model training runs. To compare local planning with and without preferences, run `.\.venv\Scripts\python.exe evaluate_personalization.py`. It uses a temporary profile and simulated Live state.

## Phase 4 — Playback analysis

Use `/analyze` to **measure a mix** and `/reference` to **transcribe music into an editable MIDI sketch**. Both can capture audio from any app. They have independent output settings, so you can keep Live on Realtek speakers and capture a browser playing through HDMI.

### Quick command reference

Brackets indicate optional arguments. Type the command without the brackets, or enter `/listen` and say the voice example.

| Command | Voice example | What happens |
| --- | --- | --- |
| `/live` | “Slash live” | Open Live or bring its existing window forward. |
| `/outputs` | “Slash outputs” | List playback devices and show the mix analysis output. |
| `/output NAME_OR_NUMBER` | “Slash output Realtek” | Choose the mix analysis output. Use `/output default` to follow Windows. |
| `/analyze [SECONDS]` | “Analyze the mix” | Measure 8 seconds by default and save a comparison baseline. `/analyse` also works. |
| `/feedback [QUESTION]` | “How does it sound?” | Ask local Qwen about the latest measurement. |
| `/compare [SECONDS]` | “Compare playback” | Measure the same passage again and report changes from the baseline. |
| `/masking [KICK_FILE BASS_FILE]` | “Is the bass masking the kick?” | Check two aligned stems. Without files, report the last stem result or explain what to supply. |
| `/refoutput [NAME_OR_NUMBER]` | “Slash reference output” | Show the reference output or choose a device. Use `/refoutput default` to follow Windows. |
| `/reference [SECONDS] [BPM]` | “Slash reference” | Capture 16 seconds by default and preview the proposed parts. To specify tempo, include the duration first, as in `/reference 16 172`. |
| `/recreate` | “Recreate the reference” | **Change Live’s global tempo**, add new MIDI tracks with instruments and effects, and launch the pending sketch. |
| `/recreate classic` | “Slash recreate classic” | Use the Phase 4.2 effect choices with the same MIDI and instrument matching. |
| `/recreate dry` | “Slash recreate dry” | Skip added effects. Processing inside instrument racks remains active. |
| `/indexsounds` | “Slash indexsounds” | Play short calibration phrases in a blank set and save measurements locally. |
| `/indexsounds all` | “Slash index sounds all” | Scan all remaining instruments and presets in the Live catalog. This can take hours. |
| `/indexstatus` | “Slash index status” | Show full-scan progress from another client. |
| `/sounds [ROLE]` | “Slash sounds bass” | List measured sounds. After capture, the closest matches for each available part appear first. |
| `/pads` | “Slash pads” | Show verified mappings on the selected drum track. |
| `/checkmix` | “Slash checkmix” | Compare current playback with the reference from the last successful recreation. |
| `/refine [1–6]` | “Slash refine” | Stop all clips, record a baseline and try up to six revisions by default, including per-note edits and automatic instrument auditions. Keep the best eligible pass. |
| `/refine original` or `/refine best` | “Slash refine best” | Restore the initial or winning settings and stop playback. |
| `/refine pass 2` | “Slash refine pass two” | Recall a measured pass by number. Pass 0 is the original. |
| `/refine scores` | “Slash refine scores” | Compare all measured passes under default and personal weights. |

Start playback a few seconds before capturing. Check `/outputs` or `/refoutput` if the device you hear differs from the one Abletonius prints.

### Recreate a reference from any app

One-time optional setup in the project environment for local source separation and note recognition

~~~powershell
.\.venv\Scripts\python.exe -m pip install torch==2.8.0 torchaudio==2.8.0 --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\python.exe reference_models.py
~~~

The setup downloads TorchAudio's Hybrid Demucs weights and the Basic Pitch 0.4 ONNX model. Subsequent transcription runs locally on the CPU.

1. Type **/refoutput** to check the reference source. It follows the Windows default playback device, independently of **/output** for mix analysis. Use **/refoutput Beyond TV**, **/refoutput Realtek** or a listed number to lock it to an output. **/refoutput default** restores automatic routing.
2. Play a steady section in any app. Stop Live playback and silence other apps sharing that output. Say **“Slash reference”** to capture the next 16 seconds. The device captures all sounds on that output. Use **/reference 20** for a longer passage, **/reference 16 172** to specify BPM or **/reference "D:\Music\clip.wav"** to analyze an export. Use 4–30 seconds.
3. Stop the source and check the tempo, parts, note counts and proposed sounds. A new capture replaces the pending sketch. Nothing has been sent to Live yet.
4. With a 4/4 set open, say **“Slash recreate”**. This sets global tempo, appends new MIDI tracks, loads installed presets and available effects and launches the clips. It uses one pending sketch per successful creation. A device-loading failure can leave partial tracks. Check Live before retrying.

### Phase 4.1 — Transcription and timing

The preview shows the chosen tempo, the estimated first downbeat in seconds and the loop length. Abletonius compares half-time and double-time interpretations using repeated kick and snare accents. It recognizes a fast two-step Drum & Bass pattern and keeps the original pulse when evidence is weak. An explicit BPM takes priority.

The generator chooses 1, 2, 4 or 8 bars. It keeps some of the performed timing around a 32nd-note grid, lowers ghost snare velocities and uses cymbal decay to distinguish open and closed hats. It checks bass pitches against the separated audio. When loading the factory Sub Sub Bass preset, it sends MIDI one octave higher to compensate for the low register heard in the first test render. Other bass presets receive the estimated concert pitches.

For bass and harmony dominated by a single clear tone, Abletonius tracks sustained pitches through brief fluctuations and listens for rests and fresh attacks. More complex stems use Basic Pitch to retain chords. Adjacent short fragments of the same pitch can merge. This can miss quiet chord tones or fast repeated notes.

Only sustained vocal melodies qualify for a lead. This can miss short sung phrases or mistake sustained speech for singing. The timing, notes, instruments and effects are estimates. No raw capture is saved.

### Phase 4.2 — Instrument matching, drum pads and gain staging

Update the Remote Script and restart Live before using Phase 4.2. Use a blank set for calibration. Keep the transport stopped, recording and metronome off, monitors low and other audio quiet. Choose the Windows output used by Live with `/output`. Keep that routing and playback level consistent across measurements.

1. Run `/indexsounds` once. The starter list contains four kits, four bass presets, four harmony presets and two leads. The client skips missing or already indexed entries. It creates a temporary MIDI track, loads a preset, plays a fixed phrase at a −12 dB fader setting, measures four seconds of system output, then removes its temporary track. Live may mark the set as modified. Leave the set alone until calibration ends.
2. To add or remeasure a specific sound, type `/indexsounds Bass Abel Bass`. The roles are Drums, Bass, Harmony and Lead. To try additional unmeasured presets by name, type e.g. `/indexsounds Harmony *`. Large batches can take several minutes. Ctrl+C interrupts the scan. Completed entries remain in `~/.abletonius/acoustic-index-v1.json`. The index contains feature measurements, pad numbers and preset and output names. Calibration audio is discarded.
3. For full coverage use `/indexsounds all`. The client uses Core Library categories and preset names to assign roles. It skips empty devices and External Instrument, while including their sound-producing presets. Press Ctrl+C to interrupt a foreground scan. Run the same command again to resume. The client skips saved names and retries failed presets. See `~/.abletonius/acoustic-progress.json` for failures. Racks without four verified drum roles can be measured but are excluded from automatic drum matching.
4. Run `/reference` as usual. The preview uses spectral distribution, stereo width and crest factor to rank sounds within each role. Harmony matching excludes Core Library Effects racks and favors keys and plucks for short phrases. The “measured” label refers to the preset audition. The proposed fader level is always an estimate. Uncalibrated roles use preset rules and nominal levels.
5. Run `/recreate`. The client estimates relative faders from stem levels, probe levels, note density and velocities, then applies a shared headroom adjustment. Only newly created reference tracks receive fader changes. Existing tracks and the master retain their levels. The client rechecks installed presets at execution time.
6. While only the recreated loop plays, run `/checkmix` to measure playback through `/output`. For comparisons in the same set, use Stop All Clips before launching a new version. Stopping the transport alone can leave earlier clips active. Check that only the desired clip arrows are green. The command reports RMS and differences in energy share from the original. It leaves faders alone. Playback volume, other applications and effects can affect the reading. Watch Live’s meters for clipping.

Drum roles 36, 38, 42 and 46 represent kick, snare, closed hat and open hat. Calibration checks loaded unmuted chains and audible responses. The client adjusts velocities using the relative strength of each hit. At launch the bridge resolves role names against populated pads again and remaps MIDI pitches. An unknown mapping stops clip creation instead of silently playing a different pad. A mislabeled sample can still be misclassified. Use `/pads` to inspect the selected rack.

### Phase 4.3 — Production matching

`/reference` previews the proposed signal chain under each track. `/recreate` applies it using installed Live devices. The matching runs locally with the Phase 4.2 Remote Script. Restart the Python client after updating. No new model download is needed.

- The matcher compares each stem with the selected preset's measured frequency balance, peak-to-average level and stereo width. It can add Channel EQ, parallel Compressor, light Saturator and Utility. It reduces gain when widening. A mono keyboard sound can get a small amount of chorus.
- For harmony and lead it looks for repeated echoes at tempo divisions and decaying tails during rests. Delay needs at least two attacks with decaying copies. Reverb needs at least two usable tails. Long releases can resemble room decay. Older probes without band measurements and unmeasured presets retain the simpler effect estimates when there is no clear echo or tail.
- For a comparison, stop all clips and repeat `/reference` with the same WAV before each recreation. Try `/recreate classic` or `/recreate dry` on the second pass. Each successful recreation consumes its preview. All modes set tempo and add tracks. `/checkmix` measures the result and leaves the mix unchanged.

These are estimates from a short passage. A different playing register, velocity or drum pattern can change the measurements. The preview cannot identify the original plug-ins or recover their exact settings.

### Phase 4.4 — Iterative listening and refinement

Update the Remote Script, restart Live and start the updated client. Use a Session-only set with recording, solos and metronome off. The recreated tracks must be unmuted. Make sure Live plays through the Windows device selected by `/output`. Silence every other application on that output and keep the volume fixed.

1. Run `/reference` or supply a WAV. Stop the source, then run `/recreate`.
2. Run `/refine` or specify a limit such as `/refine 2`. This **stops playback and all Session clips**, then repeatedly launches only the latest recreation. Each listen lasts the loop duration plus about two seconds. Leave Live untouched during the run. Ctrl+C interrupts and attempts to restore the best settings.
3. Lower error is better. The console shows how much each musical feature contributed to the total. Weak matches abort. Near-clipping candidates and large timing regressions are rejected. Once the available auditions have been tried, two passes without a substantial improvement stop the search. Live ends stopped with the winning settings applied.
4. Use `/refine original`, `/refine best` or `/refine pass 1` to switch. Start playback in Live to listen. The client stores the latest reference features, session identifier, scores and setting changes in `~/.abletonius/last-refinement.json`. It saves no raw audio during normal use. Recall requires the same Live session and unchanged tracked controls, devices and MIDI. A new recreation replaces the previous refinement session.

**Reading the musical score.** The seven contributions add up to an error from 0 to 100. Compare passes from the same reference. The weights are heuristics and small differences can come from preset variation. Older sessions retain the legacy score until you repeat `/reference` and `/recreate`. Scores across the two versions use different scales.

| Contribution | Maximum points | What raises the error |
|---|---:|---|
| Dynamics | 25 | Different loudness contours, attack strength, dynamic range and peak-to-average level |
| Groove | 22 | Different timing and emphasis of low, mid and high-frequency attacks |
| Balance | 15 | Different energy shares in four broad frequency bands |
| Harmony | 14 | Different pitch-class patterns across half-beats |
| Tone | 14 | Differences in 24 frequency bands over time |
| Register | 6 | Shift in the median dominant bass frequency |
| Stereo | 4 | Different stereo spread |

The score compares aligned, gain-normalized passages. A louder output alone cannot earn a better score. The dynamics test also uses the difference in short-term level range when proposing drum compression. The harmony comparison estimates pitch content from the mix, so overlapping drums and vocals can affect it.

**Individual notes.** Install the latest Remote Script and recreate the passage to enable these tests. The client compares original MIDI events with dominant tones, rising edges and drum transients from the separated reference. It can correct a pitch by one or two semitones or an octave, move individual attacks by up to 0.15 beat, and shorten releases to avoid overlaps. It skips ambiguous chord pitches and never repitches drum pads. It listens to the resulting edits together and can reject the pass. Your manual changes after recreation invalidate the saved comparison.

**Automatic auditions.** The client tries the next available calibrated match for each part in the full mix. Leave a spare track per role for all comparisons. Live Intro's 16-track limit can restrict auditions. Each alternative gets its own `Alt` track, the same phrase, preset-specific gain and available processing. Only one version per role is active. Restoring a pass changes mutes along with notes and mix settings. Unused alternatives stay muted for recall and are reused on later runs. The saved session includes planned alternative clips and devices. A short pass limit can end the search before all auditions.

Other adjustments include hat velocities, track faders, Channel EQ treble, compressor blend, Utility width and an instrument's Bright or Brightness macro. A closer score can still sound worse, particularly with evolving presets, bleed, effects tails or a poor transcription. The loop leaves master and return settings alone.

#### Repeat the reference benchmark

After installing the reference models, run the offline regression checks. Both commands report the same seven musical contributions as the updated client. The second command also compares a new recording of the same passage against Test 2.

~~~powershell
.\.venv\Scripts\python.exe evaluate_reference.py
.\.venv\Scripts\python.exe evaluate_reference.py --candidate "D:\Music\new-render.wav"
~~~

The three local fixtures in `tests/reference/` are `reference-track.wav`, `abletonius-ref-test-1.wav` and `abletonius-ref-test-2.wav`. Use `--folder` to point at another directory containing the same files. Their SHA-256 checksums are pinned in [evaluate_reference.py](evaluate_reference.py). WAVs are ignored by Git.

The benchmark aligns an eight-bar passage using drum accents and octave-independent bass movement. Exports can be different lengths, from 11.035 to 120 seconds. Repeat `--candidate` to score additional recordings. The report measures median dominant frequency in the 20–125 Hz range and sums absolute energy-share differences across four bands. It checks tempo, downbeat, loop, drum positions, bass register, speech suppression, drum routing and fader bounds. These measurements cannot tell whether the instruments sound convincing.

### Measure and compare playback

1. Use **/outputs** to list Windows playback devices. Choose Live's output with **/output 13** (use the number shown on your machine) or **/output Realtek**. The client remembers the device name locally. **/output default** follows Windows.
2. Play a repeating passage. Say “Analyze the mix” or type **/analyze 8**. The default is eight seconds, with a range of 1–30 seconds. The command measures the chosen Windows output, including other apps and any monitored inputs. Pause unrelated audio. Solo a track yourself for a single part. Selecting the track alone does not isolate it.
3. Make a reversible change and say “Compare playback” or type **/compare**. Replay the same passage for the same duration. The original baseline stays in memory until the next analysis, output change or exit. A weak timing match stops comparison. For precise timing, use aligned exports.
4. Say “Slash feedback” or type **/feedback What should I listen for?** to ask local Qwen about the last successful measurement. Treat advice as a listening suggestion. The analysis commands leave Live settings and playback alone.

For ASIO, exclusive outputs or exact excerpts, use short mono or stereo WAV, AIFF or FLAC exports (0.5–30 seconds, 16–192 kHz). Keep the start, length, gain and sample rate consistent. Disable normalization when comparing levels.

~~~text
/analyze "D:\Music\before.wav"
/compare "D:\Music\after.wav"
/masking "D:\Music\kick.wav" "D:\Music\bass.wav"
~~~

“Is the bass masking the kick?” reports the last pair of supplied stems in this session. With no stems it explains how to provide them. Export the kick alone and the bass alone from the same timeline range, including leading silence. The overlap estimate checks simultaneous 30–150 Hz energy. It cannot establish perceptual masking or verify that your files are aligned.

The meter reports sample peak and RMS in dBFS, crest factor, relative spectral energy and sharp level rises. These are approximate indicators. They cannot measure perceived loudness, true peak, or individual sources in a mixed signal. Audio stays in memory during measurement. The client retains summaries and timing and spectral features for comparison. Only the text report and your question go to local Ollama for feedback.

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
