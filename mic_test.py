#!/usr/bin/env python3
import sounddevice as sd
import numpy as np
import wave

SAMPLE_RATE = 48000
CHANNELS = 1
RECORD_SECONDS = 4
DEVICE = 1  # Use 'default' device for both input/output

print("🎙 Recording for 4 seconds... Speak now!")

# Record audio
audio = sd.rec(int(RECORD_SECONDS * SAMPLE_RATE),
               samplerate=SAMPLE_RATE,
               channels=CHANNELS,
               dtype='int16',
               device=DEVICE)
sd.wait()
print("✅ Recording finished.")

# Save to WAV
filename = "mic_test.wav"
with wave.open(filename, "wb") as wf:
    wf.setnchannels(CHANNELS)
    wf.setsampwidth(2)  # 16-bit
    wf.setframerate(SAMPLE_RATE)
    wf.writeframes(audio.tobytes())
print(f"✅ Saved recording to {filename}")

# Playback
print("▶ Playing back...")
sd.play(audio, samplerate=SAMPLE_RATE, device=DEVICE)
sd.wait()
print("✅ Playback finished.")

