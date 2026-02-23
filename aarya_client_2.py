#!/usr/bin/env python3
import warnings
warnings.filterwarnings("ignore")

import os
os.environ["OPENCV_FFMPEG_THREAD_COUNT"] = "1"

import sounddevice as sd
import requests
import wave
import tempfile
import threading
import tkinter as tk
from PIL import Image, ImageTk
import cv2
import subprocess
import numpy as np

# ================================
# AUTO MIC DETECTION
# ================================
def find_input_device():
    devices = sd.query_devices()
    print("\n🎙 Available Audio Devices:\n")

    valid_inputs = []
    for i, d in enumerate(devices):
        print(f"{i}: {d['name']}  (inputs={d['max_input_channels']})")
        if d["max_input_channels"] > 0:
            valid_inputs.append(i)

    if not valid_inputs:
        raise RuntimeError("❌ No microphone found!")

    return valid_inputs[0]

MIC_DEVICE = find_input_device()
CHANNELS = 1

def detect_samplerate(device):
    for rate in [48000, 44100, 32000, 16000]:
        try:
            sd.check_input_settings(device=device, samplerate=rate)
            return rate
        except:
            pass
    raise RuntimeError("❌ No supported samplerate")

SAMPLE_RATE = detect_samplerate(MIC_DEVICE)
RECORD_SECONDS = 3.0

sd.default.device = (MIC_DEVICE, None)
sd.default.samplerate = SAMPLE_RATE
sd.default.channels = CHANNELS
sd.default.dtype = "int16"

# ================================
# SERVER
# ================================
AI_SERVER_URL = "http://10.212.131.128:8000/ask"

# ================================
# ELEVENLABS
# ================================
ELEVEN_API_KEY = os.getenv("ELEVEN_API_KEY")
VOICE_ID = "amiAXapsDOAiHJqbsAZj"
TTS_URL = f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}"
STT_URL = "https://api.elevenlabs.io/v1/speech-to-text"

# ================================
# VIDEO UI
# ================================
class VideoPlayer(tk.Tk):
    def __init__(self, videos):
        super().__init__()
        self.attributes("-fullscreen", True)
        self.bind("<q>", lambda e: os._exit(0))

        self.state_name = "idle"
        self.frames = {}
        self.idx = 0

        self.w = self.winfo_screenwidth()
        self.h = self.winfo_screenheight()

        self.label = tk.Label(self, bg="black")
        self.label.pack(fill="both", expand=True)

        for key, path in videos.items():
            cap = cv2.VideoCapture(path)
            frames = []
            while True:
                ret, frame = cap.read()
                if not ret:
                    break
                frame = cv2.resize(frame, (self.w, self.h))
                frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                frames.append(ImageTk.PhotoImage(Image.fromarray(frame)))
            cap.release()
            self.frames[key] = frames

        self.btn = tk.Button(
            self,
            text="Activate Aarya",
            font=("Arial", 42, "bold"),
            fg="white",
            bg="black",
            bd=0
        )
        self.btn.place(relx=0.5, rely=0.5, anchor="center")

        self.animate()

    def set_state(self, name):
        self.state_name = name
        self.idx = 0

    def animate(self):
        frames = self.frames.get(self.state_name, [])
        if frames:
            self.label.config(image=frames[self.idx])
            self.idx = (self.idx + 1) % len(frames)
        self.after(33, self.animate)

# ================================
# AUDIO
# ================================
def record_audio():
    print("🎙 Recording...")
    audio = sd.rec(
        int(RECORD_SECONDS * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype="int16"
    )
    sd.wait()
    return audio.flatten()

# ================================
# STT (FORCE ENGLISH)
# ================================
def transcribe(audio):
    if audio is None or len(audio) == 0:
        return ""

    f = tempfile.NamedTemporaryFile(delete=False, suffix=".wav")
    with wave.open(f.name, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio.tobytes())

    try:
        with open(f.name, "rb") as file:
            r = requests.post(
                STT_URL,
                headers={"xi-api-key": ELEVEN_API_KEY},
                files={"file": ("audio.wav", file, "audio/wav")},
                data={
                    "model_id": "scribe_v1",
                    "language": "en",      # 👈 FORCE ENGLISH
                    "normalize": True
                },
                timeout=30
            )
        if r.status_code == 200:
            return r.json().get("text", "")
    finally:
        os.remove(f.name)

    return ""

# ================================
# SERVER
# ================================
def ask_server(text):
    try:
        r = requests.post(AI_SERVER_URL, json={"text": text}, timeout=20)
        return r.json().get("reply", "")
    except Exception:
        return "Sorry, I cannot reach my brain."

# ================================
# TTS
# ================================
def speak(text):
    if not text.strip():
        return

    r = requests.post(
        TTS_URL,
        headers={
            "xi-api-key": ELEVEN_API_KEY,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg"
        },
        json={"text": text, "model_id": "eleven_monolingual_v1"},
        timeout=30
    )

    if r.status_code != 200:
        return

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
    tmp.write(r.content)
    tmp.close()
    subprocess.run(["mpg123", "-q", tmp.name])
    os.remove(tmp.name)

# ================================
# MAIN FLOW (THREAD SAFE UI)
# ================================
def run_flow(app):

    app.after(0, app.set_state, "listening")
    audio = record_audio()

    text = transcribe(audio)
    print("USER:", text)

    reply = ask_server(text)
    print("BOT:", reply)

    app.after(0, app.set_state, "speaking")
    speak(reply)

    app.after(0, app.set_state, "idle")
    app.after(0, app.btn.place, dict(relx=0.5, rely=0.5, anchor="center"))

# ================================
# START
# ================================
if __name__ == "__main__":
    videos = {
        "idle": "aarya_idle.mp4",
        "listening": "aarya_listening.mp4",
        "speaking": "aarya_speaking.mp4"
    }

    app = VideoPlayer(videos)

    def start():
        app.btn.place_forget()
        threading.Thread(target=run_flow, args=(app,), daemon=True).start()

    app.btn.config(command=start)
    app.mainloop()
