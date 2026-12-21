"""Local speaker consistency check. Use the engine's OpenCV, never load weights in the desktop."""
import subprocess


class SilentSpeech(ValueError):
    """The decoder succeeded but the take has no usable speech."""


def decode(audio):
    """Bounded mono PCM for both speaker matching and performance measurements."""
    import numpy as np

    pcm = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", "pipe:0", "-ac", "1", "-ar", "16000",
                          "-t", "30", "-f", "s16le", "pipe:1"], input=audio, capture_output=True, timeout=25,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=True).stdout
    samples = np.frombuffer(pcm, dtype="<i2").astype("f")
    if len(samples) < 3200 or np.max(np.abs(samples)) < 100:
        raise SilentSpeech("Okuma çok kısa veya sessiz.")
    return samples


def embedding(model, audio):
    return vector_from_samples(model, decode(audio))


def vector_from_samples(model, samples):
    """WeSpeaker ResNet34-LM: mono 16 kHz, 25/10 ms Kaldi mel features with utterance CMN."""
    import numpy as np
    frames = np.lib.stride_tricks.sliding_window_view(samples, 400)[::160]
    frames = frames - frames.mean(axis=1, keepdims=True)
    frames[:, 1:] -= .97 * frames[:, :-1]
    frames[:, 0] *= .03
    power = np.abs(np.fft.rfft(frames * np.hamming(400), n=512)) ** 2
    mel = np.log1p(np.fft.rfftfreq(512, 1/16000) / 700)
    edges = np.linspace(np.log1p(20/700), mel[-1], 82)
    bank = np.maximum(0., 1 - np.abs(mel[:, None] - edges[1:-1]) / (edges[1] - edges[0]))
    features = np.log(np.maximum(power @ bank, np.finfo('f').eps))
    features -= features.mean(axis=0)
    model.setInput(features.astype("f")[None, :, :])
    vector = model.forward().ravel()
    norm = np.linalg.norm(vector)
    if not np.isfinite(norm) or norm < 1e-6:
        raise ValueError("Ses özellikleri ölçülemedi.")
    return vector / norm
