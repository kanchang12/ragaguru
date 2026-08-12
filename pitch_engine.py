"""
Pitch detection engine — YIN algorithm via librosa.
Works for voice, flute, guitar, melodica — any monophonic input.
"""
import numpy as np
import librosa
import soundfile as sf
import io
from typing import List, Dict, Tuple

NOTE_NAMES = ['C','C#','D','D#','E','F','F#','G','G#','A','A#','B']

def hz_to_note(freq: float) -> Tuple[str, int, float]:
    if freq <= 0:
        return ('', 0, 0.0)
    midi = 69 + 12 * np.log2(freq / 440.0)
    midi_round = round(midi)
    cents = (midi - midi_round) * 100
    note = NOTE_NAMES[midi_round % 12]
    octave = (midi_round // 12) - 1
    return (note, octave, cents)

def note_to_hz(note: str, octave: int) -> float:
    idx = NOTE_NAMES.index(note)
    midi = (octave + 1) * 12 + idx
    return 440.0 * (2 ** ((midi - 69) / 12))

def transcribe_audio(audio_bytes: bytes, sr_target: int = 22050) -> List[Dict]:
    """
    Transcribe hummed/played audio to note events.
    Returns list of {note, octave, start_time, duration, cents_off}
    """
    audio_io = io.BytesIO(audio_bytes)
    try:
        y, sr = librosa.load(audio_io, sr=sr_target, mono=True)
    except Exception:
        audio_io.seek(0)
        data, sr = sf.read(audio_io)
        if data.ndim > 1:
            data = data.mean(axis=1)
        y = librosa.resample(data.astype(np.float32), orig_sr=sr, target_sr=sr_target)
        sr = sr_target

    hop_length = 512
    f0, voiced_flag, voiced_probs = librosa.pyin(
        y,
        fmin=librosa.note_to_hz('C2'),
        fmax=librosa.note_to_hz('C7'),
        sr=sr,
        frame_length=2048,
        hop_length=hop_length
    )
    times = librosa.frames_to_time(np.arange(len(f0)), sr=sr, hop_length=hop_length)

    note_events = []
    current_note = None
    current_start = None
    current_freqs = []

    def flush(end_time):
        nonlocal current_note, current_start, current_freqs
        if current_note and current_start is not None and current_freqs:
            avg_freq = np.mean(current_freqs)
            n, o, c = hz_to_note(avg_freq)
            duration = end_time - current_start
            if duration > 0.08:
                note_events.append({
                    "note": n,
                    "octave": o,
                    "frequency": round(float(avg_freq), 2),
                    "start_time": round(float(current_start), 3),
                    "duration": round(float(duration), 3),
                    "cents_off": round(float(c), 1)
                })
        current_note = None
        current_start = None
        current_freqs = []

    for i, (freq, voiced, prob) in enumerate(zip(f0, voiced_flag, voiced_probs)):
        t = times[i]
        if voiced and freq and prob > 0.5:
            note, octave, _ = hz_to_note(freq)
            note_id = f"{note}{octave}"
            if current_note != note_id:
                flush(t)
                current_note = note_id
                current_start = t
                current_freqs = [freq]
            else:
                current_freqs.append(freq)
        else:
            flush(t)

    flush(times[-1] if len(times) > 0 else 0)
    return note_events


def check_note_accuracy(sung_freq: float, target_note: str, target_octave: int, tolerance_cents: float = 50.0) -> Dict:
    """Check if a sung/played frequency matches the target note."""
    if sung_freq <= 0:
        return {"correct": False, "cents_off": None, "feedback": "no_sound"}

    target_hz = note_to_hz(target_note, target_octave)
    cents_off = 1200 * np.log2(sung_freq / target_hz)

    # Allow octave equivalents
    for shift in [-1, 0, 1]:
        shifted_hz = note_to_hz(target_note, target_octave + shift)
        c = 1200 * np.log2(sung_freq / shifted_hz)
        if abs(c) < abs(cents_off):
            cents_off = c

    correct = abs(cents_off) <= tolerance_cents
    if abs(cents_off) <= 15:
        feedback = "perfect"
    elif correct:
        feedback = "sharp" if cents_off > 0 else "flat"
    else:
        feedback = "wrong"

    return {"correct": correct, "cents_off": round(float(cents_off), 1), "feedback": feedback}
