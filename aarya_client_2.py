#!/usr/bin/env python3
import warnings
warnings.filterwarnings("ignore")

import os
import re
os.environ["OPENCV_FFMPEG_THREAD_COUNT"] = "1"

import sounddevice as sd
import wave
import tempfile
import threading
import tkinter as tk
from PIL import Image, ImageTk
import cv2
import subprocess
import numpy as np
import requests
import base64

from sarvamai import SarvamAI

# ================================
# AUDIO CONFIG
# ================================
def find_input_device():
    devices = sd.query_devices()
    print("\n🎙 Available Audio Devices:\n")
    valid_inputs = []

    for i, d in enumerate(devices):
        print(f"{i}: {d['name']} (inputs={d['max_input_channels']})")
        if d["max_input_channels"] > 0:
            valid_inputs.append(i)

    if not valid_inputs:
        raise RuntimeError("❌ No microphone found!")

    print(f"\n✅ Using input device: {valid_inputs[0]}\n")
    return valid_inputs[0]

MIC_DEVICE = find_input_device()
CHANNELS = 1

def detect_samplerate(device):
    for rate in [48000, 44100, 32000, 16000]:
        try:
            sd.check_input_settings(device=device, samplerate=rate)
            print(f"✅ Using samplerate: {rate}")
            return rate
        except:
            pass
    raise RuntimeError("❌ No supported samplerate")

SAMPLE_RATE = detect_samplerate(MIC_DEVICE)
RECORD_SECONDS = 4.0

sd.default.device = (MIC_DEVICE, None)
sd.default.samplerate = SAMPLE_RATE
sd.default.channels = CHANNELS
sd.default.dtype = "int16"

# ================================
# SERVER
# ================================
AI_SERVER_URL = "http://10.174.28.128:8000/ask"

# ================================
# SARVAM CONFIG
# ================================
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")
if not SARVAM_API_KEY:
    raise RuntimeError("❌ Set SARVAM_API_KEY first")

sarvam_client = SarvamAI(api_subscription_key=SARVAM_API_KEY)

SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"
HEADERS = {
    "api-subscription-key": SARVAM_API_KEY,
    "Content-Type": "application/json"
}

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
# RECORD AUDIO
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

    # better silence threshold
    if np.max(np.abs(audio)) < 120:
        print("⚠️ Silence detected")
        return None

    return audio.flatten()

# ================================
# SARVAM STT
# ================================
def transcribe(audio):
    if audio is None or len(audio) == 0:
        return ""

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".wav")

    with wave.open(tmp.name, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio.tobytes())

    try:
        with open(tmp.name, "rb") as audio_file:
            response = sarvam_client.speech_to_text.transcribe(
                file=audio_file,
                model="saaras:v3",
                language_code="unknown",
                mode="transcribe"
            )

        transcript = getattr(response, "transcript", "") or ""
        print("STT:", transcript)
        return transcript.strip()

    except Exception as e:
        print("❌ STT error:", e)
        return ""

    finally:
        os.remove(tmp.name)

# ================================
# ASK SERVER
# ================================
def ask_server(text):
    if not text.strip():
        return "Mujhe awaaz clear nahi mili, phir se boliye."

    try:
        r = requests.post(AI_SERVER_URL, json={"text": text}, timeout=20)
        return r.json().get("reply", "Sorry, samajh nahi aaya.")
    except Exception:
        return "Server se connect nahi ho pa raha."

# ================================
# SMART TTS LANGUAGE
# ================================
def detect_tts_language(text):
    text = text.lower()

    # detect Hinglish/Hindi words
    if re.search(r"\b(main|mera|naam|kaise|aap|hai|hoon|bolo|kya)\b", text):
        return "hi-IN"

    return "en-IN"

# ================================
# SARVAM TTS
# ================================
def speak(text):
    if not text.strip():
        return

    lang = detect_tts_language(text)

    payload = {
        "inputs": [text],
        "target_language_code": lang,
        "speaker": "pooja",
        "model": "bulbul:v3"
    }

    try:
        r = requests.post(SARVAM_TTS_URL, headers=HEADERS, json=payload)
        r.raise_for_status()

        audio_base64 = r.json()["audios"][0]
        audio_bytes = base64.b64decode(audio_base64)

        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".wav")
        tmp.write(audio_bytes)
        tmp.close()

        if subprocess.call(["which", "aplay"], stdout=subprocess.DEVNULL) == 0:
            subprocess.run(["aplay", tmp.name])
        elif subprocess.call(["which", "ffplay"], stdout=subprocess.DEVNULL) == 0:
            subprocess.run(["ffplay", "-nodisp", "-autoexit", tmp.name])
        else:
            subprocess.run(["mpg123", tmp.name])

        os.remove(tmp.name)

    except Exception as e:
        print("❌ TTS error:", e)

# ================================
# MAIN FLOW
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
