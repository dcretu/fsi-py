# FSI audio drills

`fsi_audio.py` turns drills and dialogs written as plain text into MP3 tracks for FSI-style practice.

## Install

### Linux Mint

```bash
sudo apt install ffmpeg python3-venv
python3 -m venv ~/.venvs/fsi
~/.venvs/fsi/bin/pip install edge-tts
```

### Windows

In PowerShell, install Python and ffmpeg:

```powershell
winget install Python.Python.3.13
winget install Gyan.FFmpeg
```

Open a **new** PowerShell window so that both are found, go to the script's folder and run:

```powershell
py -m venv $HOME\venvs\fsi
& $HOME\venvs\fsi\Scripts\pip install edge-tts
```

The script has not been tested on Windows yet.

An internet connection is needed to generate new audio. Playing the MP3 files works offline.

### Update edge-tts

Linux:

```bash
~/.venvs/fsi/bin/pip install -U edge-tts
```

Windows:

```powershell
& $HOME\venvs\fsi\Scripts\pip install -U edge-tts
```

## Use

Linux:

```bash
~/.venvs/fsi/bin/python fsi_audio.py drill_dass.txt
```

Windows:

```powershell
& $HOME\venvs\fsi\Scripts\python fsi_audio.py drill_dass.txt
```

This creates `drill_dass-01.mp3`, `drill_dass-02.mp3` and so on, one per exercise, next to the input file. A file with one exercise also gets `-01`.

Files with the same names are overwritten. If you remove an exercise and run again, delete the leftover MP3 yourself.

### Input format

Save the file as UTF-8 text, so that umlauts and other special characters come through.

```
lang: de
type: drill

# Pronominaladverb oder Pronomen
= Ich warte auf meine Kollegin. -> Ich warte auf sie.
Ich habe mich beim Vermieter beschwert. -> Ich habe mich bei ihm beschwert.

---
type: dialog
# Anruf beim Vermieter
Guten Tag, ich rufe wegen des Lärms im Haus an.
Worüber genau möchten Sie sich beschweren?
```

| Element | Meaning |
|---|---|
| `lang:` | `de`, `fr`, `en`, `it`, `ro`, `uk` or `nl` |
| `type:` | `drill` or `dialog` |
| `#` | Note, spoken by the note voice. Arrows in it become a short break |
| `=` | Drill sample: `= Cue -> Answer`, or a single model sentence |
| `->` or `→` | Separates cue and answer |
| `---` | Starts the next exercise. `lang` and `type` carry over |

- Blank lines are ignored.
- In dialogs, you say each next line in the pause, then hear it. The first line is only played.
- The two voices alternate line by line. A leading `- `, `A:` or `B:` is removed and does not choose the voice.
- Write notes in the language set by `lang:`, because that language's voice reads them.

### What you hear

Pauses in which you speak grow with the length of the line: `PAUSE_SCALE` × length + a constant.

| Part | Sequence |
|---|---|
| Note | note, 1.5 s |
| Drill sample | cue, (answer length + 1.5 s), answer, 2.5 s |
| Single model sentence | sentence, 2.5 s |
| Drill item | cue, (answer length + 1.5 s), answer, (answer length + 1 s) |
| Dialog | first line, (length of line 2 + 1.5 s), line 2, (length of line 3 + 1.5 s), line 3 … |

### Settings

Edit the constants at the top of the script.

| Constant | Default | Purpose |
|---|---|---|
| `PAUSE_SCALE` | 1.0 | Multiplies the line length in scaled pauses |
| `DRILL_ANSWER_PAUSE` | 1.5 | Added to the pause for your answer |
| `DRILL_REPEAT_PAUSE` | 1.0 | Added to the pause for repeating |
| `DIALOG_PAUSE` | 1.5 | Added to the pause in which you say the next dialog line |
| `SAMPLE_PAUSE` | 2.5 | Fixed pause after a sample |
| `NOTE_PAUSE` | 1.5 | Fixed pause after a note |
| `SPEECH_RATE` | `+0%` | Speed, for example `-10%` |
| `VOICES` | per language | `note`, `cue`, `answer`, `A`, `B` |
| `CACHE_DIR` | `.cache/fsi_audio` in your home folder | Where downloaded clips are kept |

### Cache

Each clip is stored by its text, voice and speech rate. A rerun downloads only new or changed lines, so changing pauses needs no new requests. The cache is never emptied automatically. To clear it:

Linux:

```bash
rm -rf ~/.cache/fsi_audio
```

Windows:

```powershell
Remove-Item -Recurse -Force $HOME\.cache\fsi_audio
```

List all available voices:

Linux:

```bash
~/.venvs/fsi/bin/edge-tts --list-voices
```

Windows:

```powershell
& $HOME\venvs\fsi\Scripts\edge-tts --list-voices
```

To add a language, add an entry with all five voice roles to `VOICES`.

## Limits and fair use

Checked in December 2026. These can change.

- **Unofficial service.** [edge-tts](https://pypi.org/project/edge-tts) uses the Read Aloud service of Microsoft Edge. There is no uptime guarantee, and [third-party use may not be permitted](https://github.com/seeb83ai/vocabulary_trainer/issues/609) by Microsoft's terms.
- **No published quota.** I found no official limits or fair use policy. [Rate-limit errors (429)](https://github.com/kleer-la/claude-plugins/issues/24) have been reported.
- **File size.** No practical limit is expected. The script sends one request per new line, one at a time.
- **403 errors.** Update edge-tts. Such errors in October 2026 were [fixed in version 7.3.0](https://github.com/travisvn/openai-edge-tts/issues/61).
- **Failures.** The script tries each line three times, then stops. Finished exercises are kept, and the current one is not saved.
- **Privacy.** Your text is sent to Microsoft's servers, so leave out sensitive information.

Suggested habits (not official rules): keep to personal study, do not publish or sell the audio, avoid large batches and parallel runs, and wait a while if errors persist.

The official alternative is Azure AI Speech, which has a [free tier](https://azure.microsoft.com/en-gb/pricing/details/speech/) of 0.5 million characters per month for neural voices. It needs an Azure account and changes to the script.

## Ideas for future releases

**Next**

- Set speed and pauses per file, for example `rate: -10%`.
- Add a silent comment marker, such as `##`.

**Later**

- Role-play mode for dialogs: you speak only one of the two roles.
- Shuffle drill items for review.
- Add MP3 titles and track numbers for phone players.
- Export a transcript with timestamps to read along.
- Offline engine (Piper) or Azure AI Speech as alternatives to edge-tts.
