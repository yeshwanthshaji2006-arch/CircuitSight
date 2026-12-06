"""Synthesize the narration: python video/tools/tts.py <rate> <work_dir>   (rate used: -5%)."""
import asyncio, json, sys, os, edge_tts
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(sys.argv[2], "tts")
from narration import SCENES
os.makedirs(OUT, exist_ok=True)
VOICES = ["en-US-AndrewNeural", "en-GB-RyanNeural", "en-US-GuyNeural"]
RATE = sys.argv[1]
async def chunk(path, text):
    for v in VOICES:
        try:
            com = edge_tts.Communicate(text, v, rate=RATE, boundary="WordBoundary")
            audio = bytearray(); words = []
            async for ev in com.stream():
                if ev["type"] == "audio": audio += ev["data"]
                elif ev["type"] == "WordBoundary":
                    words.append({"t0": ev["offset"]/1e7, "t1": (ev["offset"]+ev["duration"])/1e7, "w": ev["text"]})
            open(path, "wb").write(audio); return v, words
        except Exception as e: print("fail", v, e)
async def main():
    res = []
    for si, (name, head, chunks) in enumerate(SCENES):
        sc = {"scene": name, "headline": head, "chunks": []}
        for ci, (d, t) in enumerate(chunks):
            path = f"{OUT}/s{si}_c{ci}.mp3"
            v, words = await chunk(path, t or d)
            sc["chunks"].append({"text": d, "tts": t or d, "file": path, "voice": v, "words": words})
        res.append(sc)
    json.dump(res, open(f"{OUT}/chunks.json", "w"), indent=1)
    tot = 0
    for sc in res:
        d = sum(c["words"][-1]["t1"] for c in sc["chunks"]); tot += d
        print(sc["scene"], round(d, 1), len(sc["chunks"]))
    print("speech total", round(tot, 1))
asyncio.run(main())
