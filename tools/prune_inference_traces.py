"""Apply the 30-day retention policy to an explicitly tagged inference experiment."""

import argparse
import time

from mlflow import MlflowClient

RETENTION_MILLIS = 30 * 24 * 60 * 60 * 1000


def prune(client, name, *, apply=False):
    experiment = client.get_experiment_by_name(name)
    if (
        not name.endswith("-inference")
        or experiment is None
        or experiment.tags.get("bloodcast.trace_retention") != "inference-30d"
    ):
        raise ValueError("Expected a Bloodcast inference experiment tagged for 30-day retention")
    cutoff = time.time_ns() // 1_000_000 - RETENTION_MILLIS
    if not apply:
        return cutoff, None
    result = client.delete_traces(experiment.experiment_id, max_timestamp_millis=cutoff)
    return cutoff, result


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--tracking-uri", required=True)
    args.add_argument("--experiment", required=True)
    args.add_argument("--apply", action="store_true")
    options = args.parse_args()
    cutoff, count = prune(
        MlflowClient(tracking_uri=options.tracking_uri), options.experiment, apply=options.apply
    )
    print(f"Retention cutoff (Unix ms) {cutoff}")
    print("Dry run" if count is None else f"Deleted {count} inference traces")


if __name__ == "__main__":
    main()
