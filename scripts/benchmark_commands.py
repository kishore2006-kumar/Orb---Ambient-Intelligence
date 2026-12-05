"""Measure how long commands take to reach a device and be acknowledged.

Run from the repo root with the venv active and the hub running:

    python scripts\\benchmark_commands.py --token <HUB_API_TOKEN> --device-id <id> --repeat 10

Only safe commands are sent (status, volume_up, volume_down, mute, unmute), and the volume
and mute commands are sent in pairs so the device ends where it started. The numbers are the
time from sending a request to the hub until the device's acknowledgement comes back. Use
them for the "command dispatch" stage of your report, and the success rate for Table 4.
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time

import httpx

# Pairs keep the device state unchanged after each round
SEQUENCE = ["status", "volume_up", "volume_down", "mute", "unmute"]


def main() -> None:
    parser = argparse.ArgumentParser(description="ORB command timing benchmark")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--token", required=True)
    parser.add_argument("--device-id", required=True)
    parser.add_argument("--repeat", type=int, default=10, help="rounds of the five commands")
    args = parser.parse_args()

    client = httpx.Client(base_url=args.url.rstrip("/"), timeout=30)
    headers = {"X-Hub-Token": args.token}
    per_action: dict[str, list[float]] = {a: [] for a in SEQUENCE}
    ok = failed = 0
    for _ in range(args.repeat):
        for action in SEQUENCE:
            body = {"device_id": args.device_id, "action": action, "params": {}, "source": "api"}
            started = time.perf_counter()
            try:
                resp = client.post("/commands", json=body, headers=headers)
            except httpx.ConnectError:
                print(f"Could not reach the hub at {args.url}. Is it running?")
                sys.exit(2)
            elapsed_ms = (time.perf_counter() - started) * 1000
            if resp.status_code == 200 and resp.json().get("status") == "acked":
                ok += 1
                per_action[action].append(elapsed_ms)
            else:
                failed += 1
                print(f"  {action} failed: {resp.status_code} {resp.text[:120]}")

    print("\nAction        n    mean ms   median ms   max ms")
    every: list[float] = []
    for action, times in per_action.items():
        if times:
            every += times
            print(
                f"{action:<12} {len(times):>3} {statistics.mean(times):>9.0f} "
                f"{statistics.median(times):>11.0f} {max(times):>8.0f}"
            )
    total = ok + failed
    print(f"\nCommands sent: {total}   acknowledged: {ok}   failed: {failed}")
    if total:
        print(f"Success rate: {100 * ok / total:.1f} %")
    if every:
        every.sort()
        p95 = every[min(len(every) - 1, int(0.95 * len(every)))]
        print(f"Overall mean: {statistics.mean(every):.0f} ms   95th percentile: {p95:.0f} ms")


if __name__ == "__main__":
    main()
