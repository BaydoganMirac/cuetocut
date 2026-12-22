"""Job-scoped speech service. Only the optional Python environment imports ML packages.

One speaker, one private working directory, one request at a time. The parent's
pipe is the only transport. No listener, download, prompt logging or idle GPU.
"""
import json
import sys
from pathlib import Path


def trim_edges(samples, rate):
    """A continued prompt can leave a second of silence before the new line."""
    import numpy as np
    if not np.isfinite(samples).all():
        raise ValueError("Invalid waveform")
    active = np.flatnonzero(np.abs(samples) > .006)
    if not len(active):
        return samples
    return samples[max(0, active[0] - rate // 12):active[-1] + rate // 5]


def transcribe(recognizer, path, language):
    # No initial prompt. Letting the recognizer complete a known sentence could
    # hide dropped words in the generated audio.
    segments, _ = recognizer.transcribe(
        str(path), language=language, beam_size=5, temperature=0, word_timestamps=True,
        condition_on_previous_text=False,
    )
    return [[w.word.strip(), w.start, w.end, round(w.probability, 4)]
            for segment in segments for w in segment.words if w.word.strip()]


def load_synth(folder):
    """Load the full BF16 weights once. Avoid allocating an extra 9 GB FP32 model."""
    import torch
    from safetensors.torch import load_file
    from transformers import LlamaTokenizerFast
    from transformers.integrations.accelerate import init_empty_weights
    from voxcpm.model.voxcpm2 import VoxCPMConfig, VoxCPM2Model, AudioVAEV2

    config = VoxCPMConfig.model_validate_json((folder / "config.json").read_bytes())
    config.max_length = 2048  # bounded references and passages, not a conversation history
    tokenizer = LlamaTokenizerFast.from_pretrained(str(folder), local_files_only=True)
    vae = AudioVAEV2(config=config.audio_vae_config)
    with init_empty_weights():
        model = VoxCPM2Model(config, tokenizer, vae, device="cuda")
    weights = load_file(str(folder / "model.safetensors"))
    checkpoint = torch.load(folder / "audiovae.pth", map_location="cpu", weights_only=True)
    for key, value in checkpoint.get("state_dict", checkpoint).items():
        weights["audio_vae." + key] = value
    model.to(torch.bfloat16)
    model.load_state_dict(weights, strict=True, assign=True)
    model.audio_vae.to(torch.float32)
    return model.to("cuda").eval()


def chatterbox_take(synth, req):
    import random
    import numpy as np
    from scipy.signal import resample_poly

    random.seed(req["seed"])
    np.random.seed(req["seed"])
    wave = synth.generate(req["text"], language_id=req["language"],
                          exaggeration=req["exaggeration"], cfg_weight=req["cfg_weight"],
                          temperature=req["temperature"])
    # Resample the standard watermarked output for the timeline.
    return resample_poly(wave.squeeze(0).cpu().numpy(), 48000, synth.sr)


def serve(root, reply):
    chatter = Path(sys.argv[2]) if len(sys.argv) == 3 else None
    if chatter:
        sys.path.insert(0, str(chatter / "packages"))
    import torch
    import soundfile
    from faster_whisper import WhisperModel

    if not torch.cuda.is_available():
        return reply({"error": "cuda"})
    torch.set_num_threads(4)
    if chatter:
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS
        synth = ChatterboxMultilingualTTS.from_local(chatter / "weights", device="cuda", t3_model="v3")
    else:
        synth = load_synth(root / "VoxCPM2")
    asr = WhisperModel(str(root / "faster-whisper-small"), device="cpu",
                       compute_type="int8", cpu_threads=4, local_files_only=True)
    work = Path(sys.argv[1])
    ref = str(work / "speaker.wav")
    take = str(work / "take.wav")
    if chatter:
        # Freeze the original voice embedding and reference tokens for this job.
        # generate() still applies the actor's exaggeration for each reading.
        torch.manual_seed(747)
        synth.prepare_conditionals(ref)
    prompt = None
    for line in sys.stdin:
        req = json.loads(line)
        language = req["language"]
        torch.manual_seed(req["seed"])
        if chatter:
            if language not in synth.get_supported_languages():
                return reply({"error": "language"})
            samples = chatterbox_take(synth, req)
            soundfile.write(take, trim_edges(samples, 48000), 48000, subtype="PCM_16")
            torch.cuda.empty_cache()
            reply({"words": transcribe(asr, take, language), "rate": 48000})
            continue
        mode = req["mode"]
        options = {"reference_wav_path": ref}
        if mode == "combined":
            if prompt is None:
                words = transcribe(asr, ref, language)
                prompt = " ".join(w[0] for w in words)
            if not prompt:
                reply({"error": "transcript"})
                continue
            options.update(prompt_wav_path=ref, prompt_text=prompt + " ")
        cache = synth.build_prompt_cache(**options)
        wave, _, _ = synth.generate_with_prompt_cache(
            target_text=req["text"], prompt_cache=cache, cfg_value=2.0,
            inference_timesteps=10, max_len=200, retry_badcase=False)
        rate = synth.sample_rate
        soundfile.write(take, trim_edges(wave.squeeze(0).numpy(), rate), rate, subtype="PCM_16")
        torch.cuda.empty_cache()
        reply({"words": transcribe(asr, take, language), "rate": rate})


if __name__ == "__main__":
    channel = sys.stdout
    sys.stdout = sys.stderr

    def send(data):
        print(json.dumps(data, allow_nan=False), file=channel, flush=True)

    try:
        serve(Path(sys.prefix).parent, send)
    except Exception as exc:
        send({"error": "memory" if "out of memory" in str(exc).lower() else "runtime"})
        raise
