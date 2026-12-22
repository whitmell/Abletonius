# Abletonius development roadmap

**Current stage — Phase 3 is implemented and in hands-on testing.** Local composition, Session clip readback and non-destructive variations now sit alongside speech and retrieval.

This document carries forward the architecture proposed in the ChatGPT *Ableton AI Control Application* conversation. It records implementation decisions and testing separately from future proposals. See the [README](README.md) for installation and commands.

| Phase | Status | What the musician should be able to do |
| --- | --- | --- |
| 1. Local inference | Implemented | Speak, hum and control Live without a cloud account. |
| 2. Knowledge base | Implemented | Ask for a sound and get a plan grounded in the installed edition, devices and manuals. |
| 3. Musical intelligence | **Testing in Live** | Refine rhythm, harmony and phrasing while preserving the parts that already work. |
| 4. Audio awareness | Planned | Ask Abletonius to listen to playback and evaluate a change. |
| 5. Personalization | Planned | Reuse preferred sounds and learn from accepted edits and corrections. |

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
    Live -.-> Analysis[Phase 4 audio analysis]
    Analysis -.-> LLM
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

**Goal.** Give Abletonius a local playback signal to evaluate. Decide how to capture a selected track or mix on Windows without confusing it with microphone input. Evaluate librosa on CPU for timing, level and frequency analysis.

For “Is the bass masking the kick?”, compare the signals, explain the evidence and suggest a reversible adjustment. Compare the same passage before and after the change.

**Proposed exit check.** Use known reference recordings and Live playback to test measurements, routing, latency and false conclusions. The assistant should say when it cannot isolate a source.

## Phase 5 — Personalization

**Goal.** Learn which sounds, phrases and edits the musician prefers. Begin with editable local preferences and retrieval. Consider LoRA or QLoRA only after repeated corrections reveal behavior that prompts, retrieval and the music engine do not address.

The original proposal called for collecting examples early. **Persistent training logs are still proposed.** The current session history is temporary. A future opt-in local record should link the original command, relevant Live state, generated actions, execution results, subsequent corrections and explicit acceptance or rejection. Keep raw audio out by default and provide review and deletion controls.

Use retrieval for updated manuals, plug-in knowledge and changing preferences. Evaluate fine-tuning for recurring tool-selection errors, personal terminology and composition style. Preserve a held-out set of commands and musical examples.

**Proposed exit check.** Compare the personalized system with the Phase 1 baseline and the retrieval-enabled system. Measure accepted results, repeat corrections, execution accuracy and latency. Keep the simpler approach when training adds no measurable benefit.
