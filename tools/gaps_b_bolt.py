"""Run the pinned Chronos-Bolt model in a separate CPU environment after replay verification."""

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

REVISION = "b2a474ce261ca45f27a2113e01fc731cf34f9095"
FILES = {
    "config.json": "278f0086733031635fb1c861cb01c1bad6477420c7fcb19381a2993e335785e0",
    "model.safetensors": "75068728d376d2bec670379eeef4bfb4d24c0cfe24d957451f8d19b447030a32",
}


def total(path):
    data = sources.load({"name": "zenodo_platelet", "path": path, "start_date": "2016-01-01"})
    return data.demand.query("series == 'platelet_total'").set_index("date").y.asfreq("D")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--source", type=Path, default=Path("data/external/All16-19_feature+demand.csv"))
    args = parser.parse_args()
    if hashlib.sha256(args.source.read_bytes()).hexdigest() != "31bb59b343dd6d01cebfa683be6de87e9adb14b0ed59d0aade4806ed0d80b6d4":
        raise ValueError("Unexpected series")
    for pkg, pin in {"chronos-forecasting": "2.2.2", "torch": "2.9.1", "transformers": "4.57.3"}.items():
        if version(pkg).split("+")[0] != pin:
            raise ValueError(f"Expected {pkg}=={pin}")
    folder = args.work / "bolt"
    folder.mkdir(parents=True, exist_ok=True)
    for file, digest in FILES.items():
        path = folder / file
        if not path.exists():
            urlretrieve(f"https://huggingface.co/amazon/chronos-bolt-tiny/resolve/{REVISION}/{file}", path)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected {file}")
    import torch
    from chronos import BaseChronosPipeline

    torch.set_num_threads(1)
    model = BaseChronosPipeline.from_pretrained(str(folder), device_map="cpu", torch_dtype=torch.float32,
                                                local_files_only=True, use_safetensors=True)
    y = total(args.source)
    history = torch.tensor(y.fillna(y.shift(7)).values, dtype=torch.float32)
    days = y.loc["2017-09-11":].index
    predictions = []
    with torch.inference_mode():
        for i in range(0, len(days), 16):
            contexts = [history[:y.index.get_loc(t)] for t in days[i:i+16]]
            pred = model.predict(contexts, prediction_length=1)
            predictions.append(pred[:, [0, 4, 8], 0].numpy())
    table = pd.DataFrame(np.vstack(predictions), index=days, columns=[0.1, 0.5, 0.9])
    table.assign(revision=REVISION).to_csv(args.work / "bolt.csv", index_label="date")


if __name__ == "__main__":
    main()
