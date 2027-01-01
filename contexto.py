"""Señales opcionales para conservar intervenciones y aprovechar referencias."""
import bisect
import json
from statistics import median


def reference_length(db, default):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='reference_patterns'").fetchone():
        values = [row[0] for row in db.execute("SELECT duration FROM reference_patterns WHERE duration>0")]
        if values:
            return max(3, min(90, round(median(values))))
    return default


def speech_segments(path, duration):
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        data = data["segments"]
    result = []
    for row in data:
        a, b = float(row["start"]), float(row["end"])
        if not (0 <= a < b <= duration + 0.1):
            raise ValueError("Tiempo de conversación fuera del vídeo")
        if row.get("text", "").strip():
            result.append(dict(start=a,end=min(b,duration),text=row["text"].strip()))
    return sorted(result,key=lambda s:s["start"])


def preserve_speech(ranked, speech, duration, margin=4):
    if not speech:
        return ranked
    starts = [a for a, _ in speech]
    adjusted = []
    for i,(a,b,score) in enumerate(ranked):
        left = adjusted[-1][1] if adjusted else 0
        right = ranked[i+1][0] if i+1 < len(ranked) else duration
        for edge in (a,b):
            j = bisect.bisect_right(starts, edge) - 1
            if j < 0:
                continue
            begin, end = speech[j]
            if begin < edge < end:
                if edge == a and begin >= max(left,a-margin):
                    a = begin
                elif edge == b and end <= min(right,b+margin):
                    b = end
        adjusted.append((a,b,score))
    return adjusted


def speech_intervals(path,duration):
    return [(s["start"],s["end"]) for s in speech_segments(path,duration)]
