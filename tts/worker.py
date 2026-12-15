"""Offline neural synthesis inside the isolated environment. Standard library and sherpa-onnx only.

Batch mode reads one request file and prints a line for each finished take:
    python -I tts/worker.py request.json
One-off use, for checking an installation on any machine:
    python -I tts/worker.py --say kokoro-af_heart "A neutral test sentence." out.wav
"""

import json
import sys
import wave
from array import array
from pathlib import Path

import sherpa_onnx

HERE = Path(__file__).resolve().parent


def load(spec, models, threads):
    """Build one engine per model and lexicon. No text rewriting rules are loaded."""
    folder = models / spec["model"]
    if spec["engine"] == "kokoro":
        model = sherpa_onnx.OfflineTtsModelConfig(
            kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(
                model=str(folder / "model.onnx"), voices=str(folder / "voices.bin"),
                tokens=str(folder / "tokens.txt"), data_dir=str(folder / "espeak-ng-data"),
                lexicon=str(folder / spec["lexicon"]), lang="en"),
            num_threads=threads, provider="cpu")
    else:
        network = next(folder.glob("*.onnx"))
        # Zero sampling noise: the same text always gives the same take and length.
        model = sherpa_onnx.OfflineTtsModelConfig(
            vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                model=str(network), tokens=str(folder / "tokens.txt"),
                data_dir=str(folder / "espeak-ng-data"), noise_scale=0.0, noise_scale_w=0.0),
            num_threads=threads, provider="cpu")
    config = sherpa_onnx.OfflineTtsConfig(model=model, max_num_sentences=1)
    if not config.validate():
        raise SystemExit(f"Invalid voice configuration: {spec['model']}")
    return sherpa_onnx.OfflineTts(config)


def write_wav(path, samples, rate):
    values = array("f", samples)
    peak = max(map(abs, values), default=0.0)
    if not peak > 0:
        raise SystemExit("The voice produced silence")
    scale = 8388607 * min(1.0, 0.98 / peak)
    data = b"".join(int(value * scale).to_bytes(3, "little", signed=True) for value in values)
    with wave.open(str(path), "wb") as handle:
        handle.setparams((1, 3, rate, 0, "NONE", ""))
        handle.writeframes(data)


def run(request):
    engines = {}
    models = Path(request["models"])
    for job in request["jobs"]:
        spec = job["spec"]
        key = spec["model"], spec.get("lexicon")
        if key not in engines:
            engines[key] = load(spec, models, request["threads"])
        audio = engines[key].generate(job["text"], sid=spec["speaker"], speed=1.0)
        write_wav(job["out"], audio.samples, audio.sample_rate)
        print(json.dumps({"done": job["out"]}), flush=True)


def main(args):
    if len(args) == 4 and args[0] == "--say":
        catalog = json.loads((HERE / "catalog.json").read_text(encoding="utf-8"))
        voice = catalog["voices"][args[1]]
        spec = dict(voice, engine=catalog["models"][voice["model"]]["engine"])
        run({"models": str(HERE.parent / "private" / "tts" / "models"), "threads": 4,
             "jobs": [{"spec": spec, "text": args[2], "out": str(Path(args[3]).resolve())}]})
    elif len(args) == 1:
        run(json.loads(Path(args[0]).read_text(encoding="utf-8")))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
