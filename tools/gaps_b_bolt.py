"""Run the pinned Chronos-Bolt model in a separate environment after replay verification."""

import argparse
import hashlib
import sys
from importlib.metadata import version
from pathlib import Path
from urllib.request import urlretrieve

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bloodcast import sources

TOLERANCE = 0.001
Q = [0.1, 0.5, 0.9]
MODELS = {
    "tiny": {
        "revision": "b2a474ce261ca45f27a2113e01fc731cf34f9095",
        "config.json": "278f0086733031635fb1c861cb01c1bad6477420c7fcb19381a2993e335785e0",
        "model.safetensors": "75068728d376d2bec670379eeef4bfb4d24c0cfe24d957451f8d19b447030a32",
    },
    "small": {
        "revision": "a910a04544e1ca518777f0ebc30f0ca2a0ea08bb",
        "config.json": "9ca0ebbe049ccebacb0546361e8aa728f0cf104cd18d1838d78d296aa317bd21",
        "model.safetensors": "06a6a19bbe74bc10a9cd193bd4bf2bf638ae07f7e0d51653ae7ab8ea968a21dd",
    },
    "base": {
        "revision": "64e60f42d25e2774fb7b95e1f6ea8d9999d6dcd3",
        "config.json": "46f7e7e695569f67b06178faa4f236c281392945aa2d1bdf844442e57155530b",
        "model.safetensors": "31f875483a3215bc6880a0837ea608a13ce55f88ad90538c3cdd0b29aeb60b36",
    },
}


def stem(size):
    return "bolt" if size == "tiny" else f"bolt-{size}"


def total(path):
    data = sources.load({"name": "zenodo_platelet", "path": path, "start_date": "2016-01-01"})
    return data.demand.query("series == 'platelet_total'").set_index("date").y.asfreq("D")


def read_bolt(work, size):
    bolt = pd.read_csv(work / f"{stem(size)}.csv", index_col="date", parse_dates=["date"])
    if not bolt.pop("revision").eq(MODELS[size]["revision"]).all() or not bolt.index.equals(pd.date_range("2017-09-11", "2019-12-31")):
        raise ValueError("Wrong Chronos revision or forecast dates")
    bolt.columns = bolt.columns.astype(float)
    if list(bolt.columns) != Q or not np.isfinite(bolt.to_numpy()).all():
        raise ValueError("Invalid Chronos quantiles")
    return bolt


def tiny_error(reference, current):
    if not reference.index.equals(current.index) or not reference.columns.equals(current.columns):
        raise ValueError("Different Tiny forecast dates or quantiles")
    error = np.abs(reference.to_numpy() - current.to_numpy()).max()
    if not np.isfinite(error) or error > TOLERANCE:
        raise ValueError(f"Tiny error {error} exceeds {TOLERANCE}")
    return float(error)


def batches(days, predict, cache=None):
    results = []
    for i in range(0, len(days), 16):
        batch = days[i:i+16]
        path = cache / f"{i}.npy" if cache else None
        saved = path and path.exists()
        values = np.load(path, allow_pickle=False) if saved else predict(batch)
        if values.shape != (len(batch), 3) or not np.isfinite(values).all():
            raise ValueError(f"Invalid forecast batch at {i}")
        if path and not saved:
            partial = path.with_suffix(".part.npy")
            np.save(partial, values, allow_pickle=False)
            partial.replace(path)
            print(f"Saved {i+len(batch)}/{len(days)}", flush=True)
        results.append(values)
    return pd.DataFrame(np.vstack(results), index=days, columns=Q)


def forecast(work, size, device, y, threads):
    pins = MODELS[size]
    revision = pins["revision"]
    folder = work / stem(size)
    folder.mkdir(parents=True, exist_ok=True)
    for file in ("config.json", "model.safetensors"):
        path = folder / file
        if not path.exists():
            urlretrieve(f"https://huggingface.co/amazon/chronos-bolt-{size}/resolve/{revision}/{file}", path)
        with path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        if digest != pins[file]:
            raise ValueError(f"Unexpected {file}")
    import torch
    from chronos import BaseChronosPipeline

    torch.set_num_threads(threads)
    model = BaseChronosPipeline.from_pretrained(str(folder), device_map=device, dtype=torch.float32,
                                                local_files_only=True, use_safetensors=True)
    history = torch.tensor(y.fillna(y.shift(7)).values, dtype=torch.float32)
    days = y.loc["2017-09-11":].index
    cache = None
    if size == "base":
        cache = folder / f"{revision}-{device}"
        cache.mkdir(exist_ok=True)

    def predict(batch):
        contexts = [history[:y.index.get_loc(t)] for t in batch]
        pred = model.predict(contexts, prediction_length=1)
        return pred[:, [0, 4, 8], 0].cpu().numpy()

    with torch.inference_mode():
        return batches(days, predict, cache)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--source", type=Path, default=Path("data/external/All16-19_feature+demand.csv"))
    parser.add_argument("--size", choices=MODELS, default="tiny")
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    args = parser.parse_args()
    if hashlib.sha256(args.source.read_bytes()).hexdigest() != "31bb59b343dd6d01cebfa683be6de87e9adb14b0ed59d0aade4806ed0d80b6d4":
        raise ValueError("Unexpected series")
    for pkg, pin in {"chronos-forecasting": "2.2.2", "torch": "2.9.1", "transformers": "4.57.3"}.items():
        if version(pkg).split("+")[0] != pin:
            raise ValueError(f"Expected {pkg}=={pin}")
    y = total(args.source)
    threads = 2 if args.size == "base" else 1
    if args.size == "base":
        reference = read_bolt(args.work, "tiny")
        tiny = forecast(args.work, "tiny", args.device, y, threads)
        error = tiny_error(reference, tiny)
        print(f"Tiny on {args.device}: {len(tiny)} days, max error {error}", flush=True)
        tiny.astype(float).assign(revision=MODELS["tiny"]["revision"], device=args.device).to_csv(args.work / "tiny-check.csv", index_label="date")
    table = forecast(args.work, args.size, args.device, y, threads)
    path = args.work / f"{stem(args.size)}.csv"
    partial = path.with_suffix(".part")
    table.assign(revision=MODELS[args.size]["revision"]).to_csv(partial, index_label="date")
    partial.replace(path)


if __name__ == "__main__":
    main()
