# Abletonius development roadmap

See the [follow-up roadmap](ROADMAP-NEXT.md) for the browser interface and proposed Phases 6–12.

**Current stage — Phase 5 is in user testing.** Editable preferences, local retrieval, personal scoring and optional feedback history build on the first four phases.

This document carries forward the architecture proposed in the ChatGPT *Ableton AI Control Application* conversation. It records implementation decisions and testing separately from future proposals. See the [README](README.md) for installation and commands.

| Phase | Status | What the musician should be able to do |
| --- | --- | --- |
| 1. Local inference | Implemented | Speak, hum and control Live without a cloud account. |
| 2. Knowledge base | Implemented | Ask for a sound and get a plan grounded in the installed edition, devices and manuals. |
| 3. Musical intelligence | **Testing in Live** | Refine rhythm, harmony and phrasing while preserving the parts that already work. |
| 4. Audio awareness | **Testing in Live** | Measure playback, compare a change and check isolated kick and bass stems. |
| 5. Personalization | Testing | Reuse preferred sounds, phrases and edits. Compare and teach pass rankings. |

## Design goals

- Support Ableton Live 12 Intro on Windows as the minimum target. Check which devices actually exist before relying on them.
- Run on the existing Legion 7i with an i9-14900HX, 64 GB RAM and an RTX 4070 Laptop GPU with 8 GB VRAM. Measure latency and memory alongside Live before recommending hardware changes.
- Keep speech, planning, humming and Live control local by default. Cloud providers are an explicit option for individual stages. A local error never triggers an automatic cloud request.
- Use retrieval-augmented generation (RAG) for changing reference knowledge before considering fine-tuning. Keep execution checks in code, even when the model understands the request.

## Architecture

The solid paths show the current workflow. Dotted paths show proposed additions. The command processor validates requests, resolves names and coordinates Live operations.

```mermaid
flowchart TD
    Mic[Microphone] --> Capture[Audio capture]
    Capture --> Speech[Silero VAD and faster-whisper]
    Capture --> Hum[Local melody transcription]
    Speech --> Commands[Command processor]
    Text[Typed commands] --> Commands
    Commands <-->|Natural language and action plans| LLM[Ollama and Qwen3]
    Commands <--> History[Session history]
    Hum --> Commands
    Commands <-->|Expiring JSON files| Bridge[Remote Script]
    Bridge <--> Live[Ableton Live]
    Knowledge[Phase 2 documentation retrieval] --> LLM
    Commands <--> Music[Phase 3 music engine]
    Live -->|Windows playback or exports| Analysis[Phase 4 audio analysis]
    Analysis -->|Measurements for local feedback| LLM
    Preferences[Phase 5 preferences] -.-> LLM
    Commands -.-> Voice[Optional local spoken feedback]
```

## Phase 1 — Local inference and reliable control

**Goal.** Replace the prototype's mandatory cloud calls with interchangeable local speech and planning providers. Keep the existing Remote Script and local hum-to-MIDI workflow usable independently.

| Component | Current implementation |
| --- | --- |
| Speech | CPU-based faster-whisper `small.en` with INT8, Silero voice activity detection and a music vocabulary prompt. Capture uses loudness and silence to decide when to stop recording. |
| Planning | Ollama on loopback with schema-constrained JSON. Qwen3 8B is the default. Qwen3 4B Instruct is the lighter alternative. Common commands can bypass the model. |
| Optional cloud | `--speech openai` uses `gpt-4o-mini-transcribe`. `--planner openai` uses `gpt-4.1-mini` by default. Each flag applies independently. See [provider setup and data sharing](README.md#optional-providers). |
| MIDI and humming | The planner currently writes individual notes. NumPy pitch detection converts a single hummed melody locally. Clip validation checks timing, pitch and velocity before execution. |
| Conversation | The client retains up to four recent actions for follow-up commands. Restarting the client clears this history. |
| Live integration | A Python Remote Script exchanges expiring files in `~/.abletonius`. It controls transport, tempo, tracks, Session clips, instrument browsing and replacement, effects and parameters. |

The [launcher](start.py) chooses [providers](providers.py). The [client](studio.py) handles listening, planning and execution. [Melody transcription](melody.py) and the [Remote Script](Abletonius/__init__.py) run locally.

### Why 8B became the default

The original proposal favored quantized 4B for GPU headroom and recommended benchmarking both sizes. In the initial comparison on the target laptop, 8B passed the bass-line check that 4B missed. That result justified the modest increase in typical planning time.

| Initial comparison | Checks passed | Median planning time | Observed Ollama memory |
| --- | ---: | ---: | ---: |
| Qwen3 8B | 10/10 | 0.44 s | 6.2 GB |
| Qwen3 4B Instruct | 9/10 | 0.30 s | 3.9 GB |

These are historical measurements from a small simulated set. The tenth case used synthesized speech for a tempo request. The timer measures planning after transcription. It excludes microphone capture and Live execution. Cold starts, model switching and longer compositions can take much longer. The command routing has since changed, so record the code version and model when comparing runs.

### What testing has established

- **Automated checks.** Phase 1 covers [provider and listening behavior](test_providers.py) and [MIDI, Live simulation and file exchange](test_studio.py). Phase 2 adds [retrieval and capability tests](test_knowledge.py).
- **Real Live sessions.** Transport and audible MIDI playback worked. On a recreated Bass track, Live switched Abel Bass to Upright Bass, restored the previous preset and switched back. The four-note clip, track name, volume and pan remained intact.
- **Speech recovery.** Both “Audition able base” and “Audition Able Bass” resolved to `Abel Bass.adg`. A simulated transcript sequence against Live continued after a missing preset. The browser accepted the preview requests. Audibility still depends on preview content and cue routing.
- **Partial execution.** A locked reply file interrupted a jazz-drums request after Live created the track. The existing track was recovered and populated with Dry Session Kit and a four-bar clip. The client now retries reading the same reply and treats cleanup separately. It never repeats an action just because its reply is locked.

### Current testing checklist

Use a disposable set with low monitoring volume. The checks below are proposed criteria for closing Phase 1. Repeat them after changes to models, prompts or the bridge.

| Test | Expected result |
| --- | --- |
| Start offline after installing models, with no API key. Speak a tempo change and ask for playback to stop. | Live reflects the requested tempo and stops. No cloud credentials are requested. |
| Start `/listen`. Ask for a nonexistent preset, then say “Audition Abel Bass” naturally. | The error is visible, listening continues, and the preview leaves the track unchanged. “Stop listening” returns to the prompt. |
| Create a bass track, load a preset, write four bars and say “Give it more swing.” | A new playable clip fits the loop. The original remains available. Listen for whether the intended phrase survived. |
| Hum a short tune with repeated pitches, rests and a sustained ending. | Compare pitch, timing and note boundaries with the intended tune. Record missed or split notes. |
| Replace an instrument, undo it, then try a track with separate effects. | The expected preset returns. Check the MIDI, mixer and effects. Preset undo cannot recover unsaved edits inside a rack. |
| Request drums, bass and keys together. Test a missing kit and a busy Live session. | Check for accidental duplicate tracks, partial actions, incorrect targets and clips starting out of sync. Inspect the set before retrying. |
| Run an extended session with playback audible to the microphone. | Record false triggers, transcription errors, delays, dropouts and whether voice control recovers without keyboard intervention. |

Run these checks from PowerShell after [setup](README.md#setup). The model comparison requires both models installed. The optional WAV should say “Set the tempo to 95 beats per minute.”

```powershell
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe evaluate.py
.\.venv\Scripts\python.exe evaluate.py --wav .\test.wav
```

[evaluate.py](evaluate.py) uses simulated Live state and never executes the resulting plans. For field tests, record the spoken request, transcript, selected track, expected action, observed result, latency and any correction. Keep synthetic checks separate from real microphone and playback results.

**Known limits.** Conversation history remains short. Phase 3 adds MIDI clip readback. The client cannot hear the mix. It creates Session View clips and does not write a song to the Arrangement timeline. Multi-step operations can partially succeed. Feedback is text only. Piper is a candidate for local speech output, and CREPE or Basic Pitch could be evaluated against the current humming tests.

## Phase 2 — Documentation and capability retrieval

**Goal.** Ground plans in evidence relevant to this Live installation. Start with the Live 12 manual and Intro capabilities. The current preset index supplies names. RAG would add explanations, workflows and parameter definitions.

The [index builder](build_knowledge.py) and [retriever](knowledge.py) use BGE-small-en-v1.5 embeddings, embedded Qdrant and keyword ranking on CPU. The first build indexed 2,413 passages from 44 Live 12 manual chapters, seven Cycling '74 pages, a sourced Intro summary and project notes. The following categories can be searched independently. Installed device and preset names come from Live at query time. Plug-ins and preferences await user-supplied sources.

| Collection | Contents |
| --- | --- |
| Ableton | Live 12 manual, shortcuts and workflows |
| Capabilities | Intro limits, installed instruments, effects and presets |
| Integration | Live Object Model and Remote Script references |
| Music theory | Scales, harmony, rhythm and chord progressions |
| Production | Mixing, mastering, compression, EQ and sound design |
| Plug-ins | Manuals for installed plug-ins |
| Preferences | User-approved terminology, preferred sounds and workflows |

For “Make this guitar sound like it's floating in space,” retrieve ambient production techniques, inspect the available effects, look up relevant controls and propose settings that Live can execute. Keep source, edition and version metadata with each passage.

**Evaluation.** The first [six-case comparison](evaluate_knowledge.py) passed on local Qwen3 8B. The three answers cited the Intro track limit, Windows MIDI-track shortcut and Reverb decay definition. The simulated guitar plan reused Reverb and set Dry/Wet and Decay Time. The baseline proposed adding a duplicate. Both paths blocked an unavailable Echo and accepted a valid 25 percent Dry/Wet request. The comparison combines retrieval and client checks, so it does not isolate model accuracy.

**Field checks.** The updated bridge returned 22 audio effects from Live 12 Intro. The Phase 3 index contains 2,434 passages after adding genre production notes. Try an ambient edit on a disposable track, verify the resulting device chain and listen to the result. Test plugin manuals and approved preferences after adding them. See the [setup and maintenance guide](README.md#building-and-maintaining-the-library).

## Phase 3 — Musical intelligence

**Goal.** Let the model describe musical intent. A dedicated engine would generate and transform notes using theory, rhythmic patterns and controlled variation. Evaluate music21 for theory operations. Start with bass lines, swing and edits to a specified bar range.

For “Give me a funky, syncopated four-bar bass line in E Dorian,” the client recognizes this intent directly. The model can also return it as a structured action.

```json
{
  "op": "bassline",
  "key": "E",
  "mode": "dorian",
  "bars": 4,
  "style": "funk",
  "syncopation": 0.75,
  "humanization": 0.15,
  "variation": 0.3
}
```

The [music engine](music.py) turns scale degrees, rhythmic patterns and seeded variation into validated MIDI. The [genre profiles](genres.py) coordinate drum, bass and chord parts for Drum & Bass, reggae and hip-hop. Seven scales were cross-checked against music21. Using the interval tables directly keeps music21 out of the runtime. See the [commands and production guides](README.md#phase-3--composition-and-clip-editing).

**Live verification.** In a blank Live 12 Intro set, the engine generated 28 notes across four bars in E Dorian. A separate bridge edit changed one bar-one note to stand in for a manual correction. After requesting a variation of bar four, all 21 earlier notes matched the edited source and seven notes in bar four changed. The original and each copy remained available. Remaining checks include listening to the groove profiles, edits made directly in the piano roll, and nonstandard drum mappings.

## Phase 4 — Audio awareness

**Reference recreation.** The optional [reference workflow](README.md#recreate-a-reference-from-any-app) follows Windows playback independently of the mix meter. Local Hybrid Demucs separates four estimated stems. Basic Pitch, drum onset detection and tempo estimation produce a short MIDI sketch. The user reviews the proposed instruments and effects before creating tracks in Live. This is an approximation for steady 4/4 passages. Model separation does not guarantee isolated signals for masking measurements.

The [playback analyzer](playback.py) captures a Windows WASAPI loopback output or reads an exported passage. It has no microphone fallback. Solo a track manually for an isolated signal. See the [playback workflow](README.md#phase-4--playback-analysis).

The analyzer uses 100 ms Hann windows at 20 ms intervals. It checks timing by circular envelope correlation (minimum 0.75) before comparing peak, RMS and low-end share. Repeating rhythms can match unrelated material. For “Is the bass masking the kick?”, supply two aligned stems. During frames within 10 dB of maximum kick-band power, it estimates the share of kick energy where bass is within 6 dB or louder in the same bins. The 30% warning threshold is a heuristic. Check by ear before accepting a change.

**Verification.** Synthetic tests cover levels, frequency bands, stereo polarity, timing shifts, silence and overlap controls. Two three-second Abel Bass browser previews on the Legion's Realtek output agreed within 0.1 dB in peak and RMS. An eight-second stereo 80 Hz CPU test took about 0.19 s on first use and 0.10 s warm with the NumPy analyzer. A separate librosa STFT and RMS check took about 22 s including cold import and compilation and 0.07 s warm. The checks do different amounts of work. NumPy keeps startup short and avoids another runtime dependency. Full mixes, varied routing and perceptual judgments still need listening tests.

### Phase 4.1 — Musical transcription accuracy

Implemented and tested against the [local reference benchmark](README.md#repeat-the-reference-benchmark). The first render used 87 BPM and five bars, with spoken phrases mapped to a synth lead. The revised transcription chooses 174 BPM and eight bars starting near 0.486 seconds, identifies the two-step drum pattern and skips the voice fragments. It preserves timing offsets, checks bass octave errors and compensates for the Sub Sub Bass register at MIDI output. Test 2 restored the median low peak to 55 Hz.

### Phase 4.2 — Measured instrument matching and gain staging

The Test 5 revision tracks sustained tones in bass and harmony, filters out effects presets for harmony and uses note duration to rank short keyboard sounds. The reference benchmark checks the opening bass sustain and limits short fragments in both parts.

Implemented and tested in Live 12 Intro. See the [calibration workflow](README.md#phase-42--instrument-matching-drum-pads-and-gain-staging). A four-note audition builds an acoustic index. The client matches separated stems, adjusts drum velocities and stages the new track faders. The Remote Script checks loaded pad names and chains before writing clips. The mix check reports playback differences for review.

The first local calibration measured 14 presets. On the eight-bar regression passage the selected 909 Core Kit, Sub Sub Bass and Basic Mellow Pad retained the 55 Hz median low peak and reduced summed four-band error from 44.6 points in Test 2 to 33.4 points in the loopback recording. The original still had considerably more upper-frequency energy.

### Phase 4.3 — Production matching

Implemented [effect estimation](README.md#phase-43--production-matching) for EQ, compression, saturation, stereo width, delay timing and feedback, and reverb decay. The controls were checked against Live 12 Intro. On the aligned eight-bar benchmark, the revised drum EQ and compression plus gain-compensated harmony width reduced total absolute band error from 15.6 to 11.1 points while preserving the 55 Hz low peak. This measures balance on one example. Delay and reverb detection have synthetic tests and still need varied musical examples.

### Phase 4.4 — Iterative listening and refinement

Implemented [iterative refinement](README.md#phase-44--iterative-listening-and-refinement). The client aligns playback with the original passage and compares timing, pitch, dynamics, frequency balance and stereo width. It tries bounded changes to instrument brightness, hi-hat velocities, effects and faders. It retains the lowest eligible error and allows previous settings to be restored. The separate `/checkmix` command remains read-only.

In the initial Live 12 Intro test on the eight-bar reference, four-band error fell from 14.9 to 8.1 points. Stereo width and crest factor still differed from the source. Repeated recordings vary, so compare within each run.

**Individual notes and instrument auditions.** The extended loop tests source-derived pitch and timing edits, then auditions an additional calibrated preset per role when Live has room. Original note IDs anchor reversible edits. Spare tracks hold alternative instruments and processing. Pass recall switches track mutes, notes and settings together.

In a controlled Live test, a bass note raised two semitones and delayed by 0.1 beat returned to MIDI 37 at beat zero. The other 19 notes stayed unchanged. In the separate clean run, the loop rejected the timing edits and the three alternate presets. The winning mix pass reduced four-band error from 13.5 to 9.6 points. The 55 Hz median low peak was preserved. The metric is a heuristic and the reference contains few ambiguous pitched voices. Further tests should cover chords, overlapping sources and other genres.

## Phase 5 — Personalization

**Goal.** Learn which sounds, phrases and edits the musician prefers. Begin with editable local preferences and retrieval. Consider LoRA or QLoRA only after repeated corrections reveal behavior that prompts, retrieval and the music engine do not address.

**Implemented.** The [personalization workflow](README.md#phase-5--personalization) supports style-specific defaults, editable phrase shortcuts, relevant personal notes for Ollama and bounded adjustments to refinement weights from explicit comparisons. The optional SQLite history links commands, selected Live state, plans, execution results, explicit corrections and ratings. It excludes raw audio and supports review and deletion. Logging is off by default.

**Initial evaluation.** With Qwen3 8B and a simulated piano track, the baseline and documentation-only configurations each produced two of three expected plans. The personalized run produced three of three, including the remembered reverb amount and an explicit override. The [evaluation](evaluate_personalization.py) uses a temporary profile. This is a small functional check. Longer-term acceptance rates and repeated corrections still need user feedback.

Use retrieval for updated manuals, plug-in knowledge and changing preferences. Evaluate fine-tuning for recurring tool-selection errors, personal terminology and composition style. Preserve a held-out set of commands and musical examples.

**Proposed exit check.** Compare the personalized system with the Phase 1 baseline and the retrieval-enabled system. Measure accepted results, repeat corrections, execution accuracy and latency. Keep the simpler approach when training adds no measurable benefit.
