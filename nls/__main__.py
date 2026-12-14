"""Run from the project root with python -m nls render private/pilot.json."""

import argparse
import subprocess

from .job import load_job
from .render import render


def main():
    parser = argparse.ArgumentParser(prog="nls")
    parser.add_argument("action", choices=["plan", "render"])
    parser.add_argument("job", help="Project-relative JSON file under private/ or presets/")
    parser.add_argument("--duration", type=int, help="Schema 2 duration in seconds")
    parser.add_argument("--no-stems", action="store_true", help="Skip optional background stems")
    parser.add_argument("--output", help="New folder name under renders/")
    args = parser.parse_args()
    try:
        job = load_job(args.job, args.output, args.duration)
        if job.config["schema"] == 2:
            if args.no_stems:
                job.config["stems"] = False
            title = job.config["name"]
        else:
            title = job.config["preset"] + " | " + job.config["voice"]["provider"]
        print(f"{title} | "
              f"{job.config['duration_s']} seconds | {job.destination}")
        for i, line in enumerate(job.lines, 1):
            print(f"{i}. {line}")
        if args.action == "render":
            qa = render(job)
            master = qa["master"]
            print(f"Verified {master['frames']} frames, {master['lufs_i']} LUFS-I, "
                  f"{master['dbtp']} dBTP")
            print(job.destination / ("Master." + job.config.get("format", "wav")))
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Job failed: {error}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Cancelled\n")


if __name__ == "__main__":
    main()
