# Abletonius

Voice-driven MIDI sketching for Ableton Live 12 on Windows. Experimental. Start with a disposable set, headphones and low monitor volume. Commands act immediately.

## Setup

1. Install Python 3.11 on Windows. Open PowerShell in the extracted source directory and run

   ~~~powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ~~~

2. Close Live. Copy the **Abletonius** subdirectory containing __init__.py into the **Remote Scripts** folder inside your Live User Library. Create Remote Scripts if needed. The final path should end in User Library\Remote Scripts\Abletonius\__init__.py.
3. Restart Live. In Settings → Link, Tempo & MIDI choose Abletonius as a Control Surface with input and output set to None. Select a regular MIDI track with a bass instrument and free Session slots. Leave Hot-Swap mode off.
4. For voice and natural language, use a funded OpenAI API account. Run in the same terminal

   ~~~powershell
   $env:OPENAI_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'OpenAI key' -AsSecureString)).Password
   .\.venv\Scripts\python.exe studio.py
   ~~~

## First session

- Type /state to check the connection. Look for the selected track, tempo and device names. Type /hum and hum a steady tune into the default microphone. Pause for just over a second to finish. These commands work without a key.
- Press Enter and say “Write a two-bar syncopated E minor bass line.” The app launches a new clip in the first empty slot. Try “Keep the first bar and take the second up an octave.” The previous clip stays available.
- Say “Add Reverb” then “Set Reverb Dry/Wet to 15 percent.” Stock effect discovery depends on Live's browser layout and language. Check the device chain after loading. If unavailable, drag the effect onto the track and use its exact name. Percentages refer to knob travel.
- Type /listen for repeated voice commands. Say “Listen to this melody” and wait for the second Listening prompt before humming. Say “stop listening” or press Ctrl+C to pause. /play and /stop control transport. /quit exits.
- Voice capture ends after 1.1 seconds of quiet or 15 seconds. Humming allows 30 seconds. Avoid backing audio in the microphone. Sing one pitch at a time and separate repeated notes. The first stable note starts at beat zero. Vibrato and slides can split notes.

## Design and limitations

Speech recordings go to OpenAI for transcription. Continuous mode sends detected speech including incidental audio. Commands, selected track metadata, device and parameter names, and up to four prior actions including MIDI go to the chat model. Raw humming stays local in /hum mode. Exit to clear conversation memory. Set ABLETONIUS_MODEL to override gpt-4.1-mini.

The client and Live script exchange expiring JSON files in ~/.abletonius under the same Windows user. Keep this directory private. No network listener or extra Live dependencies. Live processes requests on its display tick. A timeout can mean Live is busy. Inspect the project before retrying. Multi-action requests can partially succeed. Use Live's Undo for corrections.

This version uses text feedback, a preloaded instrument and Session View. It does not analyze the mix or read back manual MIDI edits. Changes to existing device knobs can affect every clip on that track. Test against your Live build before production use.

Run python -m unittest -v test_studio for synthetic audio and simulated Live checks. Hardware, Live and cloud calls require separate smoke testing.
