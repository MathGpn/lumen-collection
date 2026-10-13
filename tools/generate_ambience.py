"""Render Lumen's original, seamless piano and soft-pad ambience without samples."""

import math
import struct
import wave
from array import array
from pathlib import Path

RATE = 24000
DURATION = 64
# Dmaj7, Bm7, Gmaj7, Asus4, with a second, gently varied phrase.
CHORDS = ((50, 57, 61, 66), (47, 54, 57, 62), (43, 50, 54, 59), (45, 52, 57, 62)) * 2
MELODY = (78, 76, 73, 69, 74, 73, 69, 66, 71, 69, 66, 62, 69, 73, 74, 76)


def frequency(note):
    return 440 * 2 ** ((note - 69) / 12)


def main():
    size = RATE * DURATION
    left, right = array("f", [0]) * size, array("f", [0]) * size

    def note(midi, start, length, level, pan=0.5, pad=False):
        pitch = frequency(midi)
        offset = round(start * RATE)
        for i in range(round(length * RATE)):
            age = i / RATE
            if pad:
                envelope = math.sin(math.pi * age / length) ** 2
                tone = math.sin(2 * math.pi * pitch * age)
                tone += 0.22 * math.sin(2 * math.pi * pitch * 1.002 * age)
                tone *= envelope * (0.9 + 0.1 * math.sin(2 * math.pi * 0.15 * age))
            else:
                attack = min(1, age / 0.012)
                release = min(1, (length - age) / 0.25)
                tone = math.sin(2 * math.pi * pitch * age) * math.exp(-age * 1.7)
                tone += 0.28 * math.sin(2 * math.pi * pitch * 2 * age) * math.exp(-age * 3)
                tone += 0.08 * math.sin(2 * math.pi * pitch * 3 * age) * math.exp(-age * 5)
                tone *= attack * release
            value = tone * level
            at = (offset + i) % size
            left[at] += value * math.sqrt(1 - pan)
            right[at] += value * math.sqrt(pan)

    for bar, chord in enumerate(CHORDS):
        for voice, midi in enumerate(chord):
            note(midi, bar * 8 - 1, 10, 0.045, 0.25 + voice / 6, pad=True)
        for beat in range(8):
            note(
                chord[(beat + bar % 2) % 4] + 12,
                bar * 8 + beat,
                3.5,
                0.045 if beat % 2 else 0.065,
                0.35 if beat % 2 else 0.65,
            )
        for beat in range(2):
            note(MELODY[bar * 2 + beat], bar * 8 + 1.5 + beat * 4, 4.5, 0.04, 0.5)
    # Circular stereo delay/reverb tails make the loop join without an abrupt cut.
    dry_left, dry_right = array("f", left), array("f", right)
    for delay, gain in ((0.19, 0.15), (0.37, 0.12), (0.61, 0.09), (1.13, 0.06)):
        shift = round(delay * RATE)
        for i in range(size):
            left[i] += dry_right[(i - shift) % size] * gain
            right[i] += dry_left[(i - shift) % size] * gain
    peak = max(max(map(abs, left)), max(map(abs, right)))
    scale = 0.65 * 32767 / peak
    frames = bytearray(size * 4)
    for i in range(size):
        struct.pack_into("<hh", frames, i * 4, round(left[i] * scale), round(right[i] * scale))
    target = Path(__file__).resolve().parents[1] / "static/game/audio/ambience.wav"
    with wave.open(str(target), "wb") as output:
        output.setnchannels(2)
        output.setsampwidth(2)
        output.setframerate(RATE)
        output.writeframes(frames)
    print(f"Generated {target.name}: {DURATION}s stereo, {target.stat().st_size} bytes.")


if __name__ == "__main__":
    main()
