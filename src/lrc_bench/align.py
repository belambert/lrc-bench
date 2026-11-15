"""Align LRC lyrics to the audio with vocal separation and forced alignment.

The aligner sees only the lyric text, never the LRC timestamps, so agreement
between its line starts and the LRC's is independent evidence the timing is
right. It is a hint for manual review, not a verdict: it loses its place in
sparse or held vocals, so correct LRCs routinely have runs of lines far off.
"""

import math
import re
from pathlib import Path

from .lrc import Line

SR = 16_000
HOP = 320  # MMS wav2vec2 frame stride: 20 ms
CHUNK_S, CTX_S = 30, 2  # bound attention memory; context avoids edge effects
_TOKEN = re.compile(r"[a-z']+")
# demucs models whose vocals stems can stand in for the recordings
SEPARATORS = ("htdemucs", "htdemucs_ft")


def pick_device(name: str = "auto") -> str:
    import torch

    if name != "auto":
        return name
    if torch.cuda.is_available():
        return "cuda"
    return "mps" if torch.backends.mps.is_available() else "cpu"


class Separator:
    """A Demucs source-separation model (e.g. htdemucs, htdemucs_ft); reuse across tracks."""

    def __init__(self, model: str = "htdemucs", device: str = "auto"):
        from demucs.apply import BagOfModels
        from demucs.pretrained import get_model

        m = get_model(model)
        if isinstance(m, BagOfModels):
            # htdemucs_ft weights each model for one source; run only the vocals one
            v = m.sources.index("vocals")
            if len(only := [s for s, w in zip(m.models, m.weights) if w[v]]) == 1:
                m = only[0]
        self.device = pick_device(device)
        self.model = m.to(self.device).eval()
        self.sr = self.model.samplerate

    def vocals(self, path: Path):
        """The vocals stem as a (channels, samples) tensor at self.sr."""
        import soundfile as sf
        import torch
        import torchaudio.functional as F
        from demucs.apply import apply_model

        audio, sr = sf.read(path, dtype="float32", always_2d=True)
        mix = torch.from_numpy(audio.T)
        if sr != self.sr:
            mix = F.resample(mix, sr, self.sr)

        # demucs expects normalized input; undo it on the way out
        ref = mix.mean(0)
        mean, std = ref.mean(), ref.std() + 1e-8
        with torch.inference_mode():
            stems = apply_model(
                self.model, ((mix - mean) / std)[None], device=self.device
            )
        return (stems[0, self.model.sources.index("vocals")] * std + mean).cpu()


class Aligner:
    """Holds the separation and alignment models; reuse across tracks."""

    def __init__(self, device: str = "auto"):
        import torchaudio
        import uroman

        self.sep = Separator("htdemucs", device)
        self.device = self.sep.device
        bundle = torchaudio.pipelines.MMS_FA
        self.model = bundle.get_model(with_star=True).to(self.device).eval()
        self.dict = bundle.get_dict(star="*")
        self.align_fn = bundle.get_aligner()
        self.rom = uroman.Uroman()

    def vocals(self, path: Path):
        """Isolated vocals as a 16 kHz mono tensor."""
        import torchaudio.functional as F

        return F.resample(self.sep.vocals(path).mean(0), self.sep.sr, SR)

    def align(self, wav, lines: list[Line]) -> tuple[list[float | None], float]:
        """Return each line's aligned start (None if it has no alignable text) and a score."""
        import torch

        words = [self.words(l.text) for l in lines]
        # a star between lines absorbs ad-libs, backing vocals, and instrumental gaps
        seq: list[list[int]] = [[self.dict["*"]]]
        owner: list[int | None] = [None]
        for i, ws in enumerate(words):
            for w in ws:
                seq.append([self.dict[c] for c in w])
                owner.append(i)
            seq.append([self.dict["*"]])
            owner.append(None)
        if len(seq) == 1:
            return [None] * len(lines), 0.0

        emission = self.emission(wav)
        n_tok = sum(len(s) for s in seq)
        if emission.size(0) < n_tok:
            return [None] * len(lines), 0.0
        spans = self.align_fn(emission, seq)

        starts: list[float | None] = [None] * len(lines)
        num = den = 0.0
        for i, ws in zip(owner, spans):
            if i is None:
                continue
            if starts[i] is None:
                starts[i] = ws[0].start * HOP / SR
            for s in ws:
                num += s.score * (s.end - s.start)
                den += s.end - s.start
        return starts, num / den if den else 0.0

    def words(self, text: str) -> list[str]:
        return _TOKEN.findall(self.rom.romanize_string(text).lower())

    def emission(self, wav):
        """Log-probs per 20 ms frame, computed in overlapping chunks; returned on cpu."""
        import torch

        chunk, ctx, out = CHUNK_S * SR, CTX_S * SR, []
        with torch.inference_mode():
            for s in range(0, wav.numel(), chunk):
                a, b = max(0, s - ctx), min(wav.numel(), s + chunk + ctx)
                em, _ = self.model(wav[a:b][None].to(self.device))
                f0 = (s - a) // HOP
                n = math.ceil((min(s + chunk, wav.numel()) - s) / HOP)
                out.append(em[0, f0 : f0 + n].float().cpu())
        return torch.cat(out)
