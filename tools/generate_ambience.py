"""Generate an original seamless ambient loop without external samples."""

import math
import struct
import wave
from pathlib import Path

RATE = 22050
DURATION = 48
CHORDS = ((130.81, 164.81, 196), (110, 130.81, 164.81), (87.31, 110, 130.81), (98, 130.81, 146.83))


def main():
    frames = bytearray()
    for index in range(RATE * DURATION):
        time = index / RATE
        value = 0.0
        for chord_index, chord in enumerate(CHORDS):
            age = (time - chord_index * 12) % DURATION
            if age >= 16:
                continue
            envelope = min(1, age / 4, (16 - age) / 4)
            envelope = math.sin(envelope * math.pi / 2) ** 2
            for frequency in chord:
                tone = math.sin(2 * math.pi * frequency * age)
                tone += 0.08 * math.sin(2 * math.pi * frequency * 2 * age)
                value += tone * envelope * 0.055
        frames.extend(struct.pack("<h", round(max(-1, min(1, value)) * 32767)))
    target = Path(__file__).resolve().parents[1] / "static/game/audio/ambience.wav"
    with wave.open(str(target), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(RATE)
        output.writeframes(frames)
    print(f"Generated {target.name}: {target.stat().st_size} bytes.")


if __name__ == "__main__":
    main()
