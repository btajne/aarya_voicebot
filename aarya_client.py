#!/usr/bin/env python3
import warnings
warnings.filterwarnings("ignore")

import os
os.environ["OPENCV_FFMPEG_THREAD_COUNT"] = "1"

import sounddevice as sd
import requests
import wave
import tempfile
import time
import threading
import tkinter as tk
from PIL import Image, ImageTk
import cv2
import subprocess
import numpy as np

# ================================
# HARD-CODED MIC DEVICE
# ================================
MIC_DEVICE = "hw:2,0"
SAMPLE_RATE = 48000
CHANNELS = 1
RECORD_SECONDS = 4  # ✅ FASTER QnA

sd.default.device = MIC_DEVICE
sd.default.samplerate = SAMPLE_RATE
sd.default.channels = CHANNELS
sd.default.dtype = "int16"

print("🎙 Using microphone:", MIC_DEVICE)

# ================================
# SERVER CONFIG
# ================================
AI_SERVER_URL = "http://10.125.18.128:8000/ask"

# ================================
# ELEVENLABS CONFIG
# ================================
ELEVEN_API_KEY = os.getenv("ELEVEN_API_KEY")
VOICE_ID ="pNInz6obpgDQGcFmaJgB"  #"3AMU7jXQuQa3oRvRqUmb"
TTS_MODEL = "eleven_turbo_v2"
TTS_URL = f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}"
STT_URL = "https://api.elevenlabs.io/v1/speech-to-text"

STATE = "IDLE"
reply_text = ""
state_lock = threading.Lock()
task_running = False

# ================================
# VIDEO PLAYER
# ================================
class VideoPlayer(tk.Tk):
    def __init__(self, videos):
        super().__init__()
        self.attributes("-fullscreen", True)
        self.bind("<q>", lambda e: os._exit(0))

        self.w = self.winfo_screenwidth()
        self.h = self.winfo_screenheight()

        self.label = tk.Label(self, bg="black")
        self.label.pack(fill="both", expand=True)

        self.videos = videos
        self.frames = {}
        self.current_state = "idle"
        self.current_frame_idx = 0
        self.photo = None

        for key, path in self.videos.items():
            cap = cv2.VideoCapture(path)
            frame_list = []
            while True:
                ret, frame = cap.read()
                if not ret:
                    break
                frame = cv2.resize(frame, (self.w, self.h))
                frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                frame_list.append(ImageTk.PhotoImage(Image.fromarray(frame)))
            cap.release()
            self.frames[key] = frame_list

        self.btn = tk.Button(
            self,
            text="Activate Aarya",
            font=("Arial", 42, "bold"),
            fg="white",
            bg="black",
            bd=0,
            command=self.activate
        )
        self.btn.place(relx=0.5, rely=0.5, anchor="center")

        self.animate()

    def activate(self):
        global STATE, task_running
        with state_lock:
            if task_running:
                return
            task_running = True
            STATE = "RECORDING"
        self.btn.place_forget()

    def set_state(self, state):
        state_map = {
            "idle": "idle",
            "recording": "listening",
            "speaking": "speaking"
        }
        new_state = state_map.get(state.lower(), "idle")
        if self.current_state != new_state:
            self.current_state = new_state
            self.current_frame_idx = 0

    def animate(self):
        self.set_state(STATE)
        frames_list = self.frames.get(self.current_state, [])
        if frames_list:
            self.photo = frames_list[self.current_frame_idx]
            self.label.config(image=self.photo)
            self.current_frame_idx = (self.current_frame_idx + 1) % len(frames_list)
        self.after(33, self.animate)

# ================================
# AUDIO + STT (NO SILENCE LOGIC)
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
    print("✅ Recording finished.")
    return audio.flatten()

def transcribe(audio):
    f = tempfile.NamedTemporaryFile(delete=False, suffix=".wav")
    with wave.open(f.name, "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio.tobytes())

    try:
        with open(f.name, "rb") as file:
            r = requests.post(
                STT_URL,
                headers={"xi-api-key": ELEVEN_API_KEY},
                files={"file": file},
                data={
                    "model_id": "scribe_v1",
                    "language_code": "en"   # ✅ ENGLISH ONLY
                },
                timeout=30
            )

        if r.status_code == 200:
            return r.json().get("text", "")

    except Exception as e:
        print("STT error:", e)

    finally:
        os.remove(f.name)

    return ""

# ================================
# SERVER
# ================================
def ask_server(text):
    if not text.strip():
        return "Please say something."
    try:
        r = requests.post(AI_SERVER_URL, json={"text": text}, timeout=30)
        return r.json().get("reply", "")
    except Exception:
        return "Sorry, my brain is offline."

# ================================
# TTS
# ================================
def speak(text):
    if not text:
        return
    r = requests.post(
        TTS_URL,
        headers={"xi-api-key": ELEVEN_API_KEY},
        json={"text": text, "model_id": TTS_MODEL},
        timeout=15
    )
    if r.status_code != 200:
        return
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
    tmp.write(r.content)
    tmp.close()
    subprocess.run(["paplay", tmp.name])
    os.remove(tmp.name)

# ================================
# THREADS
# ================================
def record_thread():
    global reply_text, STATE
    audio = record_audio()
    text = transcribe(audio)
    print("USER:", text)
    reply_text = ask_server(text)
    print("BOT :", reply_text)
    with state_lock:
        STATE = "SPEAKING"

def speak_thread(app):
    global STATE, task_running
    speak(reply_text)
    with state_lock:
        STATE = "IDLE"
        task_running = False
    app.after(0, app.btn.place, dict(relx=0.5, rely=0.5, anchor="center"))

# ================================
# MAIN LOOP
# ================================
def run(app):
    last = None
    while True:
        with state_lock:
            s = STATE
        if s != last:
            app.after(0, app.set_state, s.lower())
            if s == "RECORDING":
                threading.Thread(target=record_thread, daemon=True).start()
            elif s == "SPEAKING":
                threading.Thread(target=speak_thread, args=(app,), daemon=True).start()
            last = s
        time.sleep(0.02)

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
    threading.Thread(target=run, args=(app,), daemon=True).start()
    app.mainloop()

