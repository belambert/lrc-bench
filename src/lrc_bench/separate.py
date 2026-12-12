"""Demucs vocal separation, for the vocals-stem variants of the dataset."""

from pathlib import Path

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
