"""Generate Lumen's original, short bell effects using only the Python standard library."""

import math
import struct
import wave
from pathlib import Path

RATE = 22050
# Keep offsets/durations in sync with static/game/audio.js (milliseconds).
EFFECTS = [
    (0, 500, [330, 440, 660]),
    (700, 550, [523.25, 659.25]),
    (1400, 650, [523.25, 659.25, 783.99]),
    (2200, 850, [587.33, 739.99, 880, 1174.66]),
    (3300, 1250, [523.25, 659.25, 783.99, 1046.50, 1318.51]),
    (4800, 350, [349.23, 293.66]),
    (5400, 1050, [440, 554.37, 659.25, 880, 1108.73]),
    (6650, 1500, [523.25, 659.25, 783.99, 1046.50, 1318.51, 1567.98, 2093]),
]


def main():
    samples = [0.0] * int(RATE * 8.4)
    for offset, duration, notes in EFFECTS:
        start = round(offset * RATE / 1000)
        count = round(duration * RATE / 1000)
        spacing = duration / 1000 / (len(notes) + 2)
        for index in range(count):
            time = index / RATE
            value = 0.0
            for number, frequency in enumerate(notes):
                age = time - number * spacing
                if age < 0:
                    continue
                attack = min(1, age / 0.012)
                decay = math.exp(-age * 8)
                tone = math.sin(2 * math.pi * frequency * age)
                tone += 0.18 * math.sin(2 * math.pi * frequency * 2 * age)
                value += tone * attack * decay * 0.18
            # Fade to silence at each sprite boundary, preventing audible clicks.
            fade = min(1, (count - index - 1) / (RATE * 0.045))
            samples[start + index] = value * fade
    target = Path(__file__).resolve().parents[1] / "static/game/audio/effects.wav"
    target.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(target), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(RATE)
        output.writeframes(
            b"".join(struct.pack("<h", round(max(-1, min(1, value)) * 32767)) for value in samples)
        )
    print(f"Generated {target.name}: {target.stat().st_size} bytes, {len(EFFECTS)} effects.")


if __name__ == "__main__":
    main()
