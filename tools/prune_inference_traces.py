"""Apply the 30-day retention policy to an explicitly tagged inference experiment."""

import argparse

from mlflow import MlflowClient

from bloodcast.tracking import prune_inference_traces


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--tracking-uri", required=True)
    args.add_argument("--experiment", required=True)
    args.add_argument("--apply", action="store_true")
    options = args.parse_args()
    cutoff, count = prune_inference_traces(
        MlflowClient(tracking_uri=options.tracking_uri), options.experiment, apply=options.apply
    )
    if cutoff is None:
        print(f"Traces of {options.experiment} are kept: nothing deleted")
        return
    print(f"Retention cutoff (Unix ms) {cutoff}")
    print("Dry run" if count is None else f"Deleted {count} inference traces")


if __name__ == "__main__":
    main()
