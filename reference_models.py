"""One-time local model setup and stereo reference transcription."""
from functools import lru_cache
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

import numpy as np

from Abletonius import ROOT


PITCH = ROOT / "basic-pitch-0.4.onnx"
WEIGHTS = ROOT / "hdemucs.pt"


def setup():
    import torch
    from torchaudio.pipelines import HDEMUCS_HIGH_MUSDB_PLUS
    ROOT.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as dest:
        subprocess.run([sys.executable, "-m", "pip", "download", "--no-deps", "--only-binary=:all:",
                        "--dest", dest, "basic-pitch==0.4.0"], check=True)
        wheel, = Path(dest).glob("*.whl")
        if hashlib.sha256(wheel.read_bytes()).hexdigest() != (
                "738adb503aae7fdfc7d1e1511aa0ce35052315f260a19531ef4c356708425db0"):
            raise ValueError("Unexpected Basic Pitch wheel.")
        with zipfile.ZipFile(wheel) as archive:
            PITCH.write_bytes(archive.read("basic_pitch/saved_models/icassp_2022/nmp.onnx"))
    model = HDEMUCS_HIGH_MUSDB_PLUS.get_model()
    torch.save(model.state_dict(), WEIGHTS)
    print("Reference models ready.", model.sources)


@lru_cache(maxsize=1)
def models():
    if not (PITCH.exists() and WEIGHTS.exists()):
        raise ValueError("Run python reference_models.py once to cache the reference models.")
    import torch
    import torchaudio
    import onnxruntime as ort
    torch.set_num_threads(min(8, torch.get_num_threads()))
    net = torchaudio.models.hdemucs_high(sources=["drums", "bass", "other", "vocals"])
    net.load_state_dict(torch.load(WEIGHTS, weights_only=True, map_location="cpu"))
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    session = ort.InferenceSession(str(PITCH), options, providers=["CPUExecutionProvider"])
    return net.eval(), session


def separate(samples, rate):
    """Return four stereo stems at 44.1 kHz, crossfading chunk boundaries."""
    net, _ = models()
    import torch
    from torchaudio.functional import resample
    with torch.inference_mode():
        x = resample(torch.from_numpy(samples.T.copy()).expand(2, -1), rate, 44100)
        x = x - x.mean(dim=1, keepdim=True)
        scale = x.std()
        if not torch.isfinite(scale) or scale < .0001:
            raise ValueError("No usable music. Check /outputs and /refoutput.")
        x /= scale
        overlap = 44100
        segment = 6 * overlap
        stems = torch.zeros((4, 2, x.shape[1]))
        fade = torch.linspace(0, 1, overlap)
        for start in range(0, x.shape[1], segment-overlap):
            chunk = x[:, start:start+segment]
            n = chunk.shape[1]
            prediction = net(torch.nn.functional.pad(chunk, (0, segment-n))[None])[0, :, :, :n]
            if start:
                prediction[:, :, :overlap] *= fade
                stems[:, :, start:start+overlap] *= 1-fade
            stems[:, :, start:start+n] += prediction
            if start+n == x.shape[1]:
                break
        return dict(zip(net.sources, (stems * scale).numpy()))


def pitched(stereo, role):
    """Decode overlapping Basic Pitch windows into pitch, seconds, duration and velocity."""
    _, session = models()
    import torch
    from torchaudio.functional import resample
    mono = stereo.mean(axis=0)
    if mono.std() < stereo.std() * .25:
        mono = stereo[0]
    x = resample(torch.from_numpy(mono), 44100, 22050).numpy()
    x = np.clip(x / max(np.abs(x).max(), .001), -1, 1)
    # Keep the central 140 frames of each 172-frame window.
    padded = np.pad(x, (16*256, 43844))
    outputs = []
    for offset in range(0, len(x), 140*256):
        batch = padded[offset:offset+43844][None, :, None]
        note, onset = session.run(["StatefulPartitionedCall:1", "StatefulPartitionedCall:2"],
                                  {"serving_default_input_2:0": batch})
        outputs.append(np.stack((note[0, 16:-16], onset[0, 16:-16])))
    levels, attacks = np.concatenate(outputs, axis=1)[:, :len(x)//256]
    low, high = {"bass": (24, 65), "vocals": (42, 87), "other": (36, 96)}[role]
    notes = []
    for pitch in range(low, high+1):
        level, attack = levels[:, pitch-21], attacks[:, pitch-21]
        start = None
        for i, strength in enumerate(level):
            hit = (attack[i] > .48 and 0 < i < len(level)-1 and
                   attack[i-1] < attack[i] >= attack[i+1])
            gap = strength < .21 and level[i:i+6].max() < .27
            if start is not None and (gap or (hit and i-start >= 7) or i == len(level)-1):
                peak = level[start:i].max()
                if i-start >= 6 and peak > .38:
                    notes.append([pitch, start*256/22050, (i-start)*256/22050, int(38+peak*54)])
                start = None
            if start is None and (strength >= .36 or (hit and strength >= .23)):
                start = i
    return notes


if __name__ == "__main__":
    setup()
