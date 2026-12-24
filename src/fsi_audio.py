#!/usr/bin/env python3
"""Turn a text drill or dialog into an FSI-style audio track.

Usage:  python fsi_audio.py exercise.txt   -> exercise-01.mp3, exercise-02.mp3, ...

Input format (UTF-8):
    lang: de                  (de, fr, en, it, ro, uk or nl)
    type: drill               (drill or dialog)
    ---                       (starts the next exercise; lang and type carry over)
    # note                    (spoken)
    = Cue -> Answer           (drill sample; "= Sentence" also works)
    Cue -> Answer             (drill item)
    Line of dialog            (dialog: voices alternate line by line)

Needs: ffmpeg and the edge-tts package. An internet connection is required
for lines that are not in the cache yet.
"""

import asyncio
import hashlib
import json
import os
import re
import subprocess
import sys
from array import array
from pathlib import Path

import edge_tts

# ---------------- Pauses (seconds) ----------------
# Pauses in which you speak = PAUSE_SCALE * length of the spoken line
# + the constant below.
PAUSE_SCALE = 1.0          # raise to 1.3 if you need more time
DRILL_ANSWER_PAUSE = 1.5   # added after the cue (length of the answer)
DRILL_REPEAT_PAUSE = 1.0   # added after the answer (length of the answer)
DIALOG_PAUSE = 1.5         # added before a dialog line (length of that line)
# Fixed pauses, you do not speak in these
SAMPLE_PAUSE = 2.5         # after each sample
NOTE_PAUSE = 1.5           # after a spoken note

# ---------------- Voices ----------------
# List all available voices with:  edge-tts --list-voices
VOICES = {
    "de": {"note": "de-DE-KatjaNeural",
           "cue": "de-DE-ConradNeural", "answer": "de-AT-IngridNeural",
           "A": "de-DE-KillianNeural", "B": "de-AT-IngridNeural"},
    "fr": {"note": "fr-BE-CharlineNeural",
           "cue": "fr-FR-HenriNeural", "answer": "fr-FR-DeniseNeural",
           "A": "fr-FR-HenriNeural", "B": "fr-FR-DeniseNeural"},
    "en": {"note": "en-GB-SoniaNeural",
           "cue": "en-US-GuyNeural", "answer": "en-US-JennyNeural",
           "A": "en-US-GuyNeural", "B": "en-US-JennyNeural"},
    "it": {"note": "it-IT-IsabellaNeural",
           "cue": "it-IT-DiegoNeural", "answer": "it-IT-ElsaNeural",
           "A": "it-IT-DiegoNeural", "B": "it-IT-ElsaNeural"},
    # ro and uk have only two voices each, so "note" reuses one of them.
    "ro": {"note": "ro-RO-AlinaNeural",
           "cue": "ro-RO-EmilNeural", "answer": "ro-RO-AlinaNeural",
           "A": "ro-RO-EmilNeural", "B": "ro-RO-AlinaNeural"},
    "uk": {"note": "uk-UA-PolinaNeural",
           "cue": "uk-UA-OstapNeural", "answer": "uk-UA-PolinaNeural",
           "A": "uk-UA-OstapNeural", "B": "uk-UA-PolinaNeural"},
    "nl": {"note": "nl-BE-DenaNeural",
           "cue": "nl-NL-MaartenNeural", "answer": "nl-NL-FennaNeural",
           "A": "nl-NL-MaartenNeural", "B": "nl-NL-FennaNeural"},
}
SPEECH_RATE = "+0%"        # e.g. "-10%" is slower, "+10%" is faster

# ---------------- Audio settings ----------------
SAMPLE_RATE = 24000        # Hz, mono, 16-bit
SILENCE_THRESHOLD = 200    # amplitude below this counts as silence
TRIM_MARGIN = 0.05         # seconds kept around the speech
ATTEMPTS = 3               # tries if the TTS service fails
CACHE_DIR = Path.home() / ".cache" / "fsi_audio"


def parse(path):
    """Return a list of exercises as (lang, type, items).

    Items are (role, [sentences]).
    """
    header, items, exercises = {}, [], []

    def has_lines():
        return any(role != "note" for role, _ in items)

    def close_exercise():
        if not items:
            return
        if not has_lines():
            sys.exit(f"Exercise {len(exercises) + 1} has no exercise lines.")
        exercises.append((header["lang"], header["type"], list(items)))
        items.clear()

    lines = path.read_text(encoding="utf-8-sig").splitlines()
    for number, raw in enumerate(lines, start=1):
        line = raw.strip()
        if not line:
            continue

        if re.fullmatch(r"-{3,}", line):
            close_exercise()
            continue

        if line.startswith("#"):
            # Arrows are read as a short break.
            note = re.sub(r"\s*(->|→)\s*", ", ", line.lstrip("#").strip())
            if note:
                items.append(("note", [note]))
            continue

        match = re.match(r"(lang|type)\s*:\s*(\S+)$", line, re.IGNORECASE)
        if match:
            if has_lines():
                sys.exit(f"Line {number}: put '---' before a new exercise.")
            header[match[1].lower()] = match[2].lower()
            continue

        lang, kind = header.get("lang"), header.get("type")
        if lang not in VOICES:
            sys.exit(f"Set 'lang:' to one of {', '.join(VOICES)} at the top.")
        if kind not in ("drill", "dialog"):
            sys.exit("Set 'type:' to 'drill' or 'dialog' at the top.")

        is_sample = line.startswith("=")
        if is_sample:
            line = line[1:].strip()

        if kind == "drill":
            parts = [p.strip() for p in re.split(r"->|→", line, maxsplit=1)]
            if not all(parts) or (len(parts) == 1 and not is_sample):
                sys.exit(f"Line {number}: expected 'Cue -> Answer'.")
        else:
            if is_sample:
                sys.exit(f"Line {number}: '=' is only for drills.")
            # A leading "- ", "A:" or "B:" is optional and not spoken.
            parts = [re.sub(r"^(?:[-–]\s+|[AB]\s*:\s*)", "", line)]

        items.append(("sample" if is_sample else "line", parts))

    close_exercise()
    if not exercises:
        sys.exit("No exercise lines found.")
    return exercises


def build_script(lang, kind, items):
    """Return a list of (text, voice, pause, timed).

    'timed' says which clip's length is added to the pause:
    0 = this clip, 1 = the next clip, None = a fixed pause.
    """
    voices, script = VOICES[lang], []
    turn = 0  # counts dialog lines only, so notes do not swap the voices
    for role, parts in items:
        if role == "note":
            script.append((parts[0], voices["note"], NOTE_PAUSE, None))
        elif kind == "dialog":
            if turn > 0:  # you say this line in the pause before it
                text, voice, _, _ = script[-1]
                script[-1] = (text, voice, DIALOG_PAUSE, 1)
            voice = voices["AB"[turn % 2]]
            script.append((parts[0], voice, DIALOG_PAUSE, None))
            turn += 1
        elif len(parts) == 1:  # model sentence
            script.append((parts[0], voices["cue"], SAMPLE_PAUSE, None))
        else:
            cue, answer = parts
            script.append((cue, voices["cue"], DRILL_ANSWER_PAUSE, 1))
            if role == "sample":
                script.append((answer, voices["answer"], SAMPLE_PAUSE, None))
            else:
                script.append((answer, voices["answer"], DRILL_REPEAT_PAUSE, 0))
    return script


def duration(pcm):
    return len(pcm) / (2 * SAMPLE_RATE)


def silence(seconds):
    return bytes(2 * round(seconds * SAMPLE_RATE))


def trim(pcm):
    """Cut the silence around a clip, so the pause constants stay accurate."""
    samples = array("h", pcm)
    loud = [i for i, s in enumerate(samples) if abs(s) > SILENCE_THRESHOLD]
    if not loud:
        return pcm
    margin = round(TRIM_MARGIN * SAMPLE_RATE)
    start = max(loud[0] - margin, 0)
    return samples[start:loud[-1] + margin + 1].tobytes()


def ffmpeg(args, data):
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args]
    return subprocess.run(command, input=data, check=True,
                          stdout=subprocess.PIPE).stdout


def cache_path(text, voice):
    key = json.dumps([text, voice, SPEECH_RATE])
    return CACHE_DIR / (hashlib.sha256(key.encode("utf-8")).hexdigest() + ".mp3")


async def download(text, voice):
    """Return the MP3 bytes from the TTS service."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            mp3 = bytearray()
            tts = edge_tts.Communicate(text, voice, rate=SPEECH_RATE)
            async for chunk in tts.stream():
                if chunk["type"] == "audio":
                    mp3.extend(chunk["data"])
            if not mp3:
                raise RuntimeError("no audio received")
            return bytes(mp3)
        except Exception as error:
            if attempt == ATTEMPTS:
                sys.exit(f"TTS failed for '{text}': {error}")
            await asyncio.sleep(2 * attempt)


async def synthesize(text, voice):
    """Return (raw PCM, was it cached)."""
    path = cache_path(text, voice)
    cached = path.is_file()
    if cached:
        mp3 = path.read_bytes()
    else:
        mp3 = await download(text, voice)
    pcm = ffmpeg(["-i", "pipe:0", "-f", "s16le", "-ac", "1",
                  "-ar", str(SAMPLE_RATE), "pipe:1"], mp3)
    if not cached:  # store only audio that ffmpeg could decode
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        partial.write_bytes(mp3)
        os.replace(partial, path)  # never leaves a half-written entry
    return trim(pcm), cached


async def main():
    if len(sys.argv) != 2:
        sys.exit("Usage: python fsi_audio.py exercise.txt")
    source = Path(sys.argv[1])
    if not source.is_file():
        sys.exit(f"File not found: {source}")
    if source.suffix.lower() == ".mp3":
        sys.exit("The input must be a text file, not an .mp3 file.")

    exercises = parse(source)  # checks the whole file before any audio is made
    for index, exercise in enumerate(exercises, start=1):
        target = source.with_name(f"{source.stem}-{index:02d}.mp3")
        script = build_script(*exercise)
        clips = []
        for number, (text, voice, _, _) in enumerate(script, start=1):
            pcm, cached = await synthesize(text, voice)
            source_note = " (cached)" if cached else ""
            print(f"[{index}/{len(exercises)}: {number}/{len(script)}] "
                  f"{text}{source_note}")
            clips.append(pcm)

        track = bytearray()
        for position, (_, _, pause, timed) in enumerate(script):
            if timed is not None:
                pause += PAUSE_SCALE * duration(clips[position + timed])
            track += clips[position]
            track += silence(pause)

        ffmpeg(["-f", "s16le", "-ac", "1", "-ar", str(SAMPLE_RATE),
                "-i", "pipe:0", "-b:a", "64k", str(target.resolve())],
               bytes(track))
        print(f"Saved: {target}")


if __name__ == "__main__":
    asyncio.run(main())
