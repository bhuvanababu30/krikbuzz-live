"""Measure live delivery to many simultaneous fans of a running server.

    python tests/load/ws_load.py ws://127.0.0.1:8000 --clients 50 --seconds 45

Delay is counted from the server creating a ball (before it is saved) to a
client receiving it, so run this on the same computer as the server, or on
one whose clock agrees with it. Some clients disconnect part-way through and
come back, to check that they catch up.
"""
import argparse
import asyncio
import json
import time
from datetime import datetime

from websockets.asyncio.client import connect


class Fan:
    def __init__(self, number, reconnects):
        self.number, self.reconnects = number, reconnects
        self.start = None
        self.seqs, self.live, self.replayed = [], {}, 0

    async def watch(self, url, seconds):
        """Receive for a while. Balls made before connecting are replays."""
        async with connect(url, open_timeout=30) as ws:
            joined = time.time()
            end = time.monotonic() + seconds
            while (left := end - time.monotonic()) > 0:
                try:
                    message = json.loads(await asyncio.wait_for(ws.recv(), left))
                except asyncio.TimeoutError:
                    return
                now = time.time()
                if message["type"] != "ball":
                    continue  # chat shares this connection
                self.seqs.append(message["seq"])
                created = datetime.fromisoformat(
                    message["created_at"]).timestamp()
                if created < joined:
                    self.replayed += 1
                else:
                    self.live[message["seq"]] = now - created

    async def run(self, base, since, seconds):
        self.start = since
        url = f"{base}/ws?matchId=demo&since="
        if not self.reconnects:
            await self.watch(f"{url}{since}", seconds)
            return
        third = seconds / 3
        await self.watch(f"{url}{since}", third)
        await asyncio.sleep(third)
        await self.watch(f"{url}{self.seqs[-1]}", third)


async def main(options):
    # Find the newest ball, so everyone starts from the same place.
    async with connect(f"{options.url}/ws?matchId=demo") as ws:
        while (first := json.loads(
            await asyncio.wait_for(ws.recv(), 15)
        ))["type"] != "ball":
            pass
        since = first["seq"]

    fans = [Fan(n, n < options.reconnecting) for n in range(options.clients)]
    await asyncio.gather(
        *(fan.run(options.url, since, options.seconds) for fan in fans))

    in_order = sum(
        fan.seqs == list(range(since + 1, since + 1 + len(fan.seqs)))
        and bool(fan.seqs) for fan in fans)
    newest = max(fan.seqs[-1] for fan in fans)
    # A ball arriving as the test ends may reach only some clients.
    complete = sum(fan.seqs[-1] >= newest - 1 for fan in fans)

    delays = sorted(delay for fan in fans for delay in fan.live.values())
    reached = {}
    for fan in fans:
        for seq, delay in fan.live.items():
            reached[seq] = max(reached.get(seq, 0), delay)

    def at(share):
        return delays[min(int(len(delays) * share), len(delays) - 1)] * 1000

    print(f"clients: {len(fans)} ({options.reconnecting} reconnected)")
    print(f"balls bowled: {newest - since}, live deliveries: {len(delays)}, "
          f"replayed: {sum(fan.replayed for fan in fans)}")
    print(f"clients with every ball in order, no gaps or repeats: {in_order}")
    print(f"clients that reached the newest ball: {complete}")
    print(f"delay in ms: median {at(.5):.0f}, 95% {at(.95):.0f}, "
          f"99% {at(.99):.0f}, worst {delays[-1] * 1000:.0f}")
    late = sum(delay > 1 for delay in delays)
    print(f"deliveries over 1 second: {late} of {len(delays)}")
    print(f"balls that reached everyone within 1 second: "
          f"{sum(d <= 1 for d in reached.values())} of {len(reached)}")
    passed = in_order == complete == len(fans) and not late
    print("PASS" if passed else "FAIL")
    return 0 if passed else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--clients", type=int, default=50)
    parser.add_argument("--reconnecting", type=int, default=10)
    parser.add_argument("--seconds", type=float, default=45)
    raise SystemExit(asyncio.run(main(parser.parse_args())))
