"""Create the two designed voices (Dadi, Riya) ONCE and save their IDs to out/voices.json.

  python evals/dataset/create_voices.py            # creates any voice not yet in voices.json
  python evals/dataset/create_voices.py --force Dadi   # recreate one voice (gives a DIFFERENT voice)

Voice prompts, gender, language_code and display_name are read from the spec .md (section 4).
After creating, LISTEN to out/samples/<name>.wav before generating any clip.
"""
from __future__ import annotations

import argparse
import base64
import json

from clips import load
from common import MODEL, OUT, SAMPLE_DIR, VOICES_FILE, make_client, with_retry


def create_voice(client, fields: dict[str, str], with_language: bool):
    voice = {
        "model": MODEL,
        "type": "prompted",
        "display_name": fields["display_name"],
        "gender": fields["gender"],
        "prompted": {"input": fields["Prompt"]},
    }
    if with_language and fields.get("language_code"):
        voice["language_code"] = fields["language_code"]
    return client.voices.create(store=True, voice=voice)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", nargs="+", default=[], metavar="NAME", help="recreate these voices")
    args = ap.parse_args()

    voices, _, _, _ = load()
    saved = json.loads(VOICES_FILE.read_text()) if VOICES_FILE.exists() else {}
    todo = [n for n in voices if n not in saved or n in args.force]
    if not todo:
        print(f"Both voices already exist in {VOICES_FILE.relative_to(OUT.parent)}: {saved}")
        print("Nothing to do. Use --force NAME only if a voice is wrong (the new one will sound different).")
        return

    client = make_client()
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    for name in todo:
        fields = voices[name].fields
        print(f"Creating {name} ({fields['display_name']}) ...")
        try:
            created = with_retry(lambda: create_voice(client, fields, True), what=name)
        except Exception as exc:
            # Spec 4: docs show only English language codes; if hi-IN is rejected, drop it (auto-detect).
            if getattr(exc, "code", None) == 400 and "language" in str(exc).lower():
                print(f"  language_code {fields.get('language_code')} rejected; retrying without it")
                created = with_retry(lambda: create_voice(client, fields, False), what=name)
            else:
                raise
        saved[name] = created.id
        VOICES_FILE.parent.mkdir(parents=True, exist_ok=True)
        VOICES_FILE.write_text(json.dumps(saved, indent=2) + "\n")  # save after each, never lose an ID
        print(f"  id: {created.id}")
        sample = getattr(created, "sample_audio", None)
        if sample is not None and getattr(sample, "data", None):
            data = sample.data
            data = base64.b64decode(data) if isinstance(data, str) else data
            path = SAMPLE_DIR / f"{name.lower()}.wav"
            path.write_bytes(data)
            print(f"  sample: {path.relative_to(OUT.parent)}  <- listen before generating")
        else:
            print("  no sample_audio returned")
    print(f"\nSaved {VOICES_FILE.relative_to(OUT.parent)}. Next: python evals/dataset/generate.py --clips C01")


if __name__ == "__main__":
    main()
