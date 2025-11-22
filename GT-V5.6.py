#!/usr/bin/env python3
"""GhostTube V5.6 - YouTube content collector with FastAPI - Production Ready"""

import os
import sys
import subprocess
import requests
import re
import urllib.parse
import time
import uuid
import argparse
import random
from pathlib import Path
from urllib.parse import quote_plus
from datetime import datetime
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, BackgroundTasks, Depends, Request, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import List, Optional, Dict
from concurrent.futures import ThreadPoolExecutor
import logging
import backoff
import yt_dlp
import sqlite3
import json
import unicodedata
import shutil
import io
import csv

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

SCRIPT_DIR = Path(__file__).parent
DB_FILE = SCRIPT_DIR / "jobs.db"
COOKIE_FILE = SCRIPT_DIR / "YT_cookies.txt"

OUTPUT_DIR = Path(os.getenv('OUTPUT_DIR', './output'))
OUTPUT_AUDIO = OUTPUT_DIR / "audio"
OUTPUT_VIDEO = OUTPUT_DIR / "video"
OUTPUT_TRANSCRIPTS = OUTPUT_DIR / "transcripts"

jobs: Dict[str, dict] = {}
request_counters = {}

TOR_ENABLED = False
COOKIE_ENABLED = True

USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0',
]

class RateLimiter:
    def __init__(self, requests_limit: int, time_window: int):
        self.requests_limit = requests_limit
        self.time_window = time_window

    async def __call__(self, request: Request):
        client_ip = request.client.host
        route_path = request.url.path
        current_time = int(time.time())
        key = f"{client_ip}:{route_path}"

        if key not in request_counters:
            request_counters[key] = {"timestamp": current_time, "count": 1}
        else:
            if current_time - request_counters[key]["timestamp"] > self.time_window:
                request_counters[key] = {"timestamp": current_time, "count": 1}
            elif request_counters[key]["count"] >= self.requests_limit:
                raise HTTPException(status_code=429, detail="Too Many Requests")
            else:
                request_counters[key]["count"] += 1

        to_delete = [k for k in request_counters if current_time - request_counters[k]["timestamp"] > self.time_window]
        for k in to_delete:
            del request_counters[k]

        return True

HTML_CONTENT = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>GhostTube V5.6 ❄️</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <script src="https://unpkg.com/feather-icons"></script>
  <script>
    tailwind.config = {
      theme: {
        extend: {
          colors: {
            winter: {
              primary: '#0000FF',
              secondary: '#00008B',
              accent: '#ADD8E6',
              gold: '#C0C0C0',
              crimson: '#0000CD',
              forest: '#F0F8FF',
              dark: '#191970',
              light: '#FFFFFF'
            }
          }
        }
      }
    }
  </script>
  <style>
    @keyframes float {
      0%, 100% { transform: translateY(0) rotate(0deg); }
      50% { transform: translateY(-20px) rotate(5deg); }
    }
    .floating { animation: float 4s ease-in-out infinite; }
    @keyframes fall {
      0% { transform: translateY(-100px) rotate(0deg); opacity: 1; }
      100% { transform: translateY(100vh) rotate(360deg); opacity: 0; }
    }
    .falling-snow { animation: fall linear infinite; position: absolute; font-size: 2rem; }
    .falling-snow:nth-child(1) { left: 5%; animation-duration: 8s; animation-delay: 0s; }
    .falling-snow:nth-child(2) { left: 15%; animation-duration: 10s; animation-delay: 2s; }
    .falling-snow:nth-child(3) { left: 25%; animation-duration: 9s; animation-delay: 4s; }
    .falling-snow:nth-child(4) { left: 35%; animation-duration: 11s; animation-delay: 1s; }
    .falling-snow:nth-child(5) { left: 45%; animation-duration: 7s; animation-delay: 3s; }
    .falling-snow:nth-child(6) { left: 55%; animation-duration: 9s; animation-delay: 5s; }
    .falling-snow:nth-child(7) { left: 65%; animation-duration: 10s; animation-delay: 1.5s; }
    .falling-snow:nth-child(8) { left: 75%; animation-duration: 8s; animation-delay: 2.5s; }
    .falling-snow:nth-child(9) { left: 85%; animation-duration: 11s; animation-delay: 4.5s; }
    .falling-snow:nth-child(10) { left: 95%; animation-duration: 7s; animation-delay: 0.5s; }
    .falling-snow:nth-child(11) { left: 10%; animation-duration: 9s; animation-delay: 3.5s; }
    .falling-snow:nth-child(12) { left: 20%; animation-duration: 8s; animation-delay: 1.8s; }
    .falling-snow:nth-child(13) { left: 30%; animation-duration: 10s; animation-delay: 4.2s; }
    .falling-snow:nth-child(14) { left: 40%; animation-duration: 7s; animation-delay: 2.2s; }
    .falling-snow:nth-child(15) { left: 50%; animation-duration: 11s; animation-delay: 5.5s; }
    .falling-snow:nth-child(16) { left: 60%; animation-duration: 8s; animation-delay: 3.8s; }
    .falling-snow:nth-child(17) { left: 70%; animation-duration: 9s; animation-delay: 1.2s; }
    .falling-snow:nth-child(18) { left: 80%; animation-duration: 10s; animation-delay: 4.8s; }
    .falling-snow:nth-child(19) { left: 90%; animation-duration: 7s; animation-delay: 2.8s; }
    .falling-snow:nth-child(20) { left: 12%; animation-duration: 9s; animation-delay: 5.2s; }
    .glow-winter { text-shadow: 0 0 20px rgba(0, 255, 255, 0.6), 0 0 30px rgba(0, 191, 255, 0.4); }
    .pulse { animation: pulse 2s cubic-bezier(0.4, 0, 0.6, 1) infinite; }
    @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.6; } }
    @keyframes aurora { 0% { background-position: 0% 50%; } 50% { background-position: 100% 50%; } 100% { background-position: 0% 50%; } }
    .aurora { background: linear-gradient(120deg, #00ff00, #00ffff, #0000ff, #ff00ff); background-size: 400% 400%; animation: aurora 15s ease infinite; }
    .glow { box-shadow: 0 0 10px #00ff00; }

    /* NOW PLAYING HIGHLIGHT */
    .audio-item {
      position: relative;
      overflow: hidden;
      transition: all 0.4s ease;
    }
    .audio-item:hover { transform: translateX(8px); }
    .audio-item::before {
      content: '';
      position: absolute;
      left: 0; top: 0; bottom: 0;
      width: 6px;
      background: #ADD8E6;
      box-shadow: 0 0 20px #ADD8E6;
      opacity: 0;
      transition: opacity 0.4s ease;
    }
    .audio-item.playing::before { opacity: 1; }
    .audio-item.playing {
      background: rgba(173, 216, 230, 0.2);
    }
    .audio-item.playing .track-title {
      font-weight: bold !important;
      font-size: 1.1rem !important;
      color: #C0C0C0 !important;
    }
    .audio-item.playing .now-playing-indicator {
      opacity: 1 !important;
    }
    .now-playing-indicator {
      opacity: 0;
      transition: opacity 0.4s ease;
      font-weight: bold;
      color: #C0C0C0;
    }
  </style>
</head>
<body class="min-h-screen text-winter-light relative overflow-x-hidden" style="background: linear-gradient(135deg, #191970 0%, #00008B 50%, #0000CD 100%); padding-bottom: 100px;">

  <!-- Falling Snow Background -->
  <div class="fixed inset-0 pointer-events-none z-0 overflow-hidden">
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
    <div class="falling-snow">❄️</div>
  </div>

  <header class="border-b-2 border-winter-accent/40 sticky top-0 z-50 backdrop-blur-xl shadow-2xl aurora" style="background: linear-gradient(to bottom, rgba(25, 25, 112, 0.95), rgba(25, 25, 112, 0.85));">
    <div class="container mx-auto px-4 py-5">
      <div class="flex items-center justify-between">
        <div class="flex items-center space-x-4">
          <div class="relative">
            <div class="p-3 rounded-xl bg-gradient-to-br from-winter-accent to-winter-gold shadow-lg">
              <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 461.001 461.001" class="w-7 h-7 fill-current text-winter-dark">
                <path d="M365.257 67.393H95.744C42.866 67.393 0 110.259 0 163.137v134.728c0 52.878 42.866 95.744 95.744 95.744h269.513c52.878 0 95.744-42.866 95.744-95.744V163.137c0-52.878-42.866-95.744-95.744-95.744zm-64.751 169.663–126.06 60.123c-3.635 1.74-6.641-.442-6.641-4.834V168.454c0-4.392 3.007-6.574 6.641-4.834l126.06 63.881c3.636 1.74 3.636 4.505 0 6.385z"/>
              </svg>
            </div>
          </div>
          <div>
            <h1 class="text-3xl font-bold glow-winter flex items-center gap-2">
              ❄️ GhostTube V5.6
            </h1>
            <p class="text-sm text-winter-accent font-medium animate-pulse">Harvest Your Media Anonymously</p>
          </div>
        </div>
        <div class="flex items-center space-x-6">
          <div class="text-right">
            <div id="tor-status" class="flex items-center justify-end space-x-2 mb-1">
              <span id="status-text" class="text-sm text-winter-gold font-medium">Connection:</span>
              <div id="status-dot" class="w-3 h-3 rounded-full bg-winter-accent pulse border-2 border-winter-gold/50 shadow-lg shadow-winter-accent/50"></div>
            </div>
            <div class="flex items-center justify-end space-x-2">
              <span id="ip-text" class="text-sm text-winter-gold font-medium">IP: Loading...</span>
            </div>
          </div>
          <button id="tor-toggle" onclick="toggleTor()" class="px-3 py-1 rounded bg-winter-secondary text-winter-light transition-colors hover:bg-winter-accent hover:text-winter-dark">Tor Off</button>
          <button id="cookie-toggle" onclick="toggleCookie()" class="px-3 py-1 rounded bg-winter-secondary text-winter-light transition-colors hover:bg-winter-accent hover:text-winter-dark">Cookie On</button>
        </div>
      </div>
    </div>
  </header>
  <main class="container mx-auto px-4 py-8">
    <div id="error-box" class="hidden bg-winter-primary/20 border border-winter-primary/60 rounded-lg p-4 mb-6 flex items-center gap-3">
      <i data-feather="alert-circle" class="text-winter-primary flex-shrink-0"></i>
      <p id="error-text" class="text-winter-primary flex-grow"></p>
      <button onclick="document.getElementById('error-box').classList.add('hidden')" class="text-winter-primary text-xl">&times;</button>
    </div>
    <div class="flex border-b border-winter-accent/30 mb-8">
      <button id="tab-search" onclick="switchTab('search')" class="px-6 py-3 flex items-center space-x-2 border-b-2 border-winter-accent text-winter-accent font-medium relative group">
        <i data-feather="search" class="w-4 h-4"></i>
        <span>Search & Download</span>
        <div class="absolute bottom-0 left-0 right-0 h-1 bg-winter-accent opacity-0 group-hover:opacity-30 transition-opacity"></div>
      </button>
      <button id="tab-jobs" onclick="switchTab('jobs')" class="px-6 py-3 flex items-center space-x-2 border-b-2 border-transparent text-winter-primary/80 hover:text-winter-accent transition-colors font-medium relative group">
        <i data-feather="list" class="w-4 h-4"></i>
        <span>Active Jobs</span>
        <div class="absolute bottom-0 left-0 right-0 h-1 bg-winter-accent opacity-0 group-hover:opacity-30 transition-opacity"></div>
      </button>
      <button id="tab-music" onclick="switchTab('music')" class="px-6 py-3 flex items-center space-x-2 border-b-2 border-transparent text-winter-primary/80 hover:text-winter-accent transition-colors font-medium relative group">
        <i data-feather="music" class="w-4 h-4"></i>
        <span>Music Player</span>
        <div class="absolute bottom-0 left-0 right-0 h-1 bg-winter-accent opacity-0 group-hover:opacity-30 transition-opacity"></div>
      </button>
    </div>
    <div id="tab-content-search" class="backdrop-blur-xl bg-gradient-to-br from-winter-forest/20 to-winter-secondary/30 rounded-2xl p-8 mb-8 border-2 border-winter-gold/40 shadow-2xl">
      <h3 class="text-xl font-bold mb-5 flex items-center text-winter-light">
        <i data-feather="search" class="w-6 h-6 mr-3 text-winter-gold"></i>
        Search or Direct Download
      </h3>
      <div class="mb-5">
        <label class="block text-sm font-bold text-winter-gold mb-3">Type</label>
        <select id="search-type" class="w-full bg-winter-dark/90 border-2 border-winter-gold/50 rounded-xl px-5 py-4 text-winter-light focus:outline-none focus:ring-4 focus:ring-winter-accent/50 focus:border-winter-accent mb-4 font-medium">
          <option value="broad">🌾 Broad Search (More diverse results)</option>
          <option value="precise">🎯 Precise Search (Exact matches)</option>
          <option value="playlist">📋 Playlist URL</option>
          <option value="channel">📺 Channel URL</option>
          <option value="direct">🔗 Direct URL</option>
        </select>
      </div>
      <div class="mb-5">
        <label class="block text-sm font-bold text-winter-gold mb-3">Query / URL</label>
        <input id="search-input" type="text" class="w-full bg-winter-dark/90 border-2 border-winter-gold/50 rounded-xl px-5 py-4 text-winter-light focus:outline-none focus:ring-4 focus:ring-winter-accent/50 focus:border-winter-accent font-medium placeholder:text-winter-primary/60" placeholder="e.g., 'winter music' or URL" onkeypress="if(event.key==='Enter') handleAction()">
      </div>
      <button id="action-btn" onclick="handleAction()" class="w-full bg-gradient-to-r from-winter-forest to-winter-accent hover:from-winter-accent hover:to-winter-forest text-white font-bold rounded-xl py-4 px-6 flex items-center justify-center space-x-3 transition-all hover:shadow-2xl hover:shadow-winter-forest/40">
        <i data-feather="search" class="w-6 h-6"></i>
        <span id="action-btn-text">Search / Download</span>
      </button>
    </div>
    <div id="search-results" class="hidden backdrop-blur-sm bg-black/40 rounded-xl p-6 border border-winter-accent/40 shadow-lg">
      <div class="flex items-center justify-between mb-4">
        <h2 class="text-xl font-semibold">
          Found <span id="result-count" class="text-winter-accent">0</span> Videos
        </h2>
        <button onclick="toggleSelectAll()" class="text-sm text-winter-primary hover:text-winter-accent underline">
          <span id="select-all-text">Select All</span>
        </button>
      </div>
      <div id="video-list" class="space-y-2 max-h-[400px] overflow-y-auto pr-2 mb-6"></div>
      <div id="download-options" class="bg-gradient-to-br from-winter-accent/15 to-winter-secondary/15 backdrop-blur-sm rounded-xl p-6 border border-winter-accent/30 hidden">
        <h3 class="text-lg font-semibold mb-4 flex items-center">
          <i data-feather="settings" class="w-5 h-5 mr-2"></i>
          Download Options
        </h3>
        <div class="grid grid-cols-2 gap-4 mb-4">
          <label class="flex items-center space-x-3 cursor-pointer">
            <input id="opt-audio" type="checkbox" checked class="w-5 h-5 rounded border-winter-accent/50 bg-winter-dark/80 text-winter-accent focus:ring-winter-accent" onchange="updateDownloadOptions()">
            <span class="text-sm text-winter-accent">Audio</span>
          </label>
          <label class="flex items-center space-x-3 cursor-pointer">
            <input id="opt-video" type="checkbox" class="w-5 h-5 rounded border-winter-accent/50 bg-winter-dark/80 text-winter-accent focus:ring-winter-accent" onchange="updateDownloadOptions()">
            <span class="text-sm text-winter-accent">Video</span>
          </label>
          <label class="flex items-center space-x-3 cursor-pointer">
            <input id="opt-transcripts" type="checkbox" class="w-5 h-5 rounded border-winter-accent/50 bg-winter-dark/80 text-winter-accent focus:ring-winter-accent" onchange="updateDownloadOptions()">
            <span class="text-sm text-winter-accent">Transcripts</span>
          </label>
          <label class="flex items-center space-x-3 cursor-pointer">
            <input id="opt-no-overwrite" type="checkbox" class="w-5 h-5 rounded border-winter-accent/50 bg-winter-dark/80 text-winter-accent focus:ring-winter-accent" onchange="updateDownloadOptions()">
            <span class="text-sm text-winter-accent">Skip Existing</span>
          </label>
        </div>
        <div id="format-container" class="mb-4">
          <label class="block text-sm font-medium text-winter-accent mb-2">Audio Format</label>
          <select id="audio-format" class="w-full bg-winter-dark/80 border border-winter-accent/40 rounded-lg px-4 py-3 text-white focus:outline-none focus:ring-2 focus:ring-winter-accent/50 focus:border-winter-accent/70">
            <option value="mp3">MP3</option>
            <option value="aac">AAC</option>
            <option value="flac">FLAC</option>
            <option value="wav">WAV</option>
            <option value="ogg">OGG</option>
            <option value="opus">OPUS</option>
            <option value="m4a">M4A</option>
          </select>
        </div>
        <div class="mb-6">
          <div class="flex justify-between items-center mb-2">
            <label class="text-sm font-medium text-winter-accent">Concurrent Downloads</label>
            <span id="concurrent-value" class="font-semibold text-winter-accent">3</span>
          </div>
          <input id="concurrent-slider" type="range" min="1" max="10" value="3" class="w-full h-2 bg-winter-dark/80 rounded-lg appearance-none cursor-pointer [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:h-4 [&::-webkit-slider-thumb]:w-4 [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-winter-accent" oninput="document.getElementById('concurrent-value').textContent = this.value">
          <p class="text-xs text-winter-primary/80 mt-1">More = faster but higher CPU usage</p>
        </div>
        <div class="mb-6">
          <div class="flex justify-between items-center mb-2">
            <label class="text-sm font-medium text-winter-accent">Delay Between Downloads (sec)</label>
            <span id="delay-value" class="font-semibold text-winter-accent">0</span>
          </div>
          <input id="delay-slider" type="range" min="0" max="10" step="0.5" value="0" class="w-full h-2 bg-winter-dark/80 rounded-lg appearance-none cursor-pointer [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:h-4 [&::-webkit-slider-thumb]:w-4 [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-winter-accent" oninput="document.getElementById('delay-value').textContent = this.value">
          <p class="text-xs text-winter-primary/80 mt-1">Higher = slower but less disruptive</p>
        </div>
        <button id="download-btn" onclick="handleDownload()" class="w-full bg-gradient-to-r from-winter-primary to-winter-accent hover:from-winter-primary/90 hover:to-winter-accent/90 text-white font-medium rounded-lg py-3 px-6 flex items-center justify-center space-x-2 transition-all hover:shadow-lg hover:shadow-winter-primary/20">
          <i data-feather="download" class="w-5 h-5"></i>
          <span id="download-btn-text">Download Videos</span>
        </button>
      </div>
    </div>
    <div id="tab-content-jobs" class="hidden backdrop-blur-sm bg-black/40 rounded-xl p-6 border border-winter-accent/40 shadow-lg">
      <div id="jobs-list" class="space-y-3"></div>
      <div id="job-detail" class="bg-gradient-to-br from-winter-accent/15 to-winter-secondary/15 backdrop-blur-sm rounded-xl p-6 border border-winter-accent/30 mt-6 hidden"></div>
    </div>
    <div id="tab-content-music" class="hidden backdrop-blur-sm bg-black/40 rounded-xl p-6 border border-winter-accent/40 shadow-lg">
      <h2 class="text-xl font-semibold mb-4">Music Player</h2>
      <div id="genre-select" class="mb-4">
        <label class="block text-sm font-bold text-winter-gold mb-3">Select Genre</label>
        <select id="genre-dropdown" class="w-full bg-winter-dark/90 border-2 border-winter-gold/50 rounded-xl px-5 py-4 text-winter-light focus:outline-none focus:ring-4 focus:ring-winter-accent/50 focus:border-winter-accent font-medium" onchange="loadAudioList(this.value)">
          <option value="all">All Genres</option>
        </select>
      </div>
      <div id="audio-list" class="space-y-2 max-h-[400px] overflow-y-auto pr-2"></div>
      <div class="flex items-center justify-between mt-6">
        <button onclick="previousTrack()" class="text-winter-accent hover:text-winter-gold transition-colors"><i data-feather="skip-back" class="w-6 h-6"></i></button>
        <audio id="player" controls class="flex-1 mx-4"></audio>
        <button onclick="nextTrack()" class="text-winter-accent hover:text-winter-gold transition-colors"><i data-feather="skip-forward" class="w-6 h-6"></i></button>
        <button onclick="toggleShuffle()" id="shuffle-btn" class="text-winter-accent hover:text-winter-gold transition-colors ml-4"><i data-feather="shuffle" class="w-6 h-6"></i></button>
      </div>
    </div>
  </main>

  <script>
    feather.replace();
    const API_BASE = '/api';
    let selectedVideos = new Set();
    let videoTitles = {};
    let jobs = {};
    let selectedJobId = null;
    let pollInterval = null;
    let currentPlaylist = [];
    let currentIndex = 0;
    let isShuffle = false;

    document.addEventListener('DOMContentLoaded', () => {
      updateStatus();
      setInterval(updateStatus, 30000);
      loadTorStatus();
      loadCookieStatus();
      loadGenres();
      document.getElementById('player').addEventListener('ended', nextTrack);
    });

    async function toggleTor() {
      try {
        const response = await fetch(`${API_BASE}/toggle_tor`, { method: 'POST' });
        const data = await response.json();
        document.getElementById('tor-toggle').textContent = `Tor ${data.status.charAt(0).toUpperCase() + data.status.slice(1)}`;
        updateStatus();
      } catch (e) {
        showError('Failed to toggle TOR');
      }
    }

    async function toggleCookie() {
      try {
        const response = await fetch(`${API_BASE}/toggle_cookie`, { method: 'POST' });
        const data = await response.json();
        document.getElementById('cookie-toggle').textContent = `Cookie ${data.status.charAt(0).toUpperCase() + data.status.slice(1)}`;
      } catch (e) {
        showError('Failed to toggle Cookie');
      }
    }

    async function loadTorStatus() {
      try {
        const response = await fetch(`${API_BASE}/toggle_tor`);
        const data = await response.json();
        document.getElementById('tor-toggle').textContent = `Tor ${data.status.charAt(0).toUpperCase() + data.status.slice(1)}`;
      } catch (e) {
        console.error('Failed to load TOR status');
      }
    }

    async function loadCookieStatus() {
      try {
        const response = await fetch(`${API_BASE}/toggle_cookie`);
        const data = await response.json();
        document.getElementById('cookie-toggle').textContent = `Cookie ${data.status.charAt(0).toUpperCase() + data.status.slice(1)}`;
      } catch (e) {
        console.error('Failed to load Cookie status');
      }
    }

    async function loadGenres() {
      try {
        const response = await fetch(`${API_BASE}/genres`);
        const data = await response.json();
        const dropdown = document.getElementById('genre-dropdown');
        data.forEach(genre => {
          const option = document.createElement('option');
          option.value = genre;
          option.textContent = genre.charAt(0).toUpperCase() + genre.slice(1).replace(/_/g, ' ');
          dropdown.appendChild(option);
        });
      } catch (e) {
        showError('Failed to load genres');
      }
    }

    async function loadAudioList(genre) {
      try {
        const response = await fetch(`${API_BASE}/audio_files?genre=${encodeURIComponent(genre)}`);
        const data = await response.json();
        const list = document.getElementById('audio-list');
        list.innerHTML = '';
        currentPlaylist = data;
        currentIndex = 0;
        data.forEach((file, index) => {
          const item = document.createElement('div');
          item.className = 'audio-item flex items-center justify-between bg-winter-dark/50 hover:bg-winter-dark/70 border border-winter-accent/30 rounded-lg p-3 cursor-pointer transition-colors';
          item.onclick = () => playTrack(index);

          const text = document.createElement('p');
          text.className = 'track-title text-sm font-medium text-winter-accent truncate flex-1';
          text.textContent = file.replace(/^.*\\/|\\//g, '');

          const indicator = document.createElement('span');
          indicator.className = 'now-playing-indicator text-winter-gold text-sm';
          indicator.innerHTML = '❄️ Now Playing';

          item.appendChild(text);
          item.appendChild(indicator);
          list.appendChild(item);
        });
        if (data.length > 0) playTrack(0);
      } catch (e) {
        showError('Failed to load audio files');
      }
    }

    function playTrack(index) {
      if (index < 0 || index >= currentPlaylist.length) return;
      currentIndex = index;
      const player = document.getElementById('player');
      player.src = `/audio/${encodeURIComponent(currentPlaylist[currentIndex])}`;
      player.play();
      highlightPlayingTrack();
    }

    function highlightPlayingTrack() {
      document.querySelectorAll('.audio-item').forEach((item, i) => {
        if (i === currentIndex) {
          item.classList.add('playing');
          item.scrollIntoView({ behavior: 'smooth', block: 'center' });
        } else {
          item.classList.remove('playing');
        }
      });
    }

    function nextTrack() {
      if (isShuffle) {
        currentIndex = Math.floor(Math.random() * currentPlaylist.length);
      } else {
        currentIndex = (currentIndex + 1) % currentPlaylist.length;
      }
      playTrack(currentIndex);
    }

    function previousTrack() {
      currentIndex = (currentIndex - 1 + currentPlaylist.length) % currentPlaylist.length;
      playTrack(currentIndex);
    }

    function toggleShuffle() {
      isShuffle = !isShuffle;
      const btn = document.getElementById('shuffle-btn');
      btn.classList.toggle('text-winter-gold', isShuffle);
    }

    async function updateStatus() {
      try {
        const response = await fetch(`${API_BASE}/status`);
        const data = await response.json();
        const statusDot = document.getElementById('status-dot');
        const statusText = document.getElementById('status-text');
        const ipText = document.getElementById('ip-text');
        
        statusDot.classList.remove('bg-red-500');
        statusDot.classList.add('bg-winter-accent', 'pulse');
        statusText.textContent = 'Connected';
        statusText.classList.remove('text-red-400');
        statusText.classList.add('text-winter-accent');
        ipText.textContent = `IP: ${data.current_ip}`;
      } catch (e) {
        const statusDot = document.getElementById('status-dot');
        const statusText = document.getElementById('status-text');
        const ipText = document.getElementById('ip-text');
        statusDot.classList.remove('bg-winter-accent', 'pulse');
        statusDot.classList.add('bg-red-500', 'pulse');
        statusText.textContent = 'Disconnected';
        statusText.classList.remove('text-winter-accent');
        statusText.classList.add('text-red-400');
        ipText.textContent = 'IP: Unknown';
        showError('Failed to connect to backend');
      }
    }

    function switchTab(tab) {
      document.getElementById('tab-search').classList.remove('border-winter-accent', 'text-winter-accent');
      document.getElementById('tab-search').classList.add('border-transparent', 'text-winter-primary/80');
      document.getElementById('tab-jobs').classList.remove('border-winter-accent', 'text-winter-accent');
      document.getElementById('tab-jobs').classList.add('border-transparent', 'text-winter-primary/80');
      document.getElementById('tab-music').classList.remove('border-winter-accent', 'text-winter-accent');
      document.getElementById('tab-music').classList.add('border-transparent', 'text-winter-primary/80');
      document.getElementById('tab-content-search').classList.add('hidden');
      document.getElementById('tab-content-jobs').classList.add('hidden');
      document.getElementById('tab-content-music').classList.add('hidden');
      if (tab === 'search') {
        document.getElementById('tab-search').classList.add('border-winter-accent', 'text-winter-accent');
        document.getElementById('tab-search').classList.remove('border-transparent', 'text-winter-primary/80');
        document.getElementById('tab-content-search').classList.remove('hidden');
        if (pollInterval) {
          clearInterval(pollInterval);
          pollInterval = null;
        }
      } else if (tab === 'jobs') {
        document.getElementById('tab-jobs').classList.add('border-winter-accent', 'text-winter-accent');
        document.getElementById('tab-jobs').classList.remove('border-transparent', 'text-winter-primary/80');
        document.getElementById('tab-content-jobs').classList.remove('hidden');
        refreshJobsList();
        if (!pollInterval) {
          pollInterval = setInterval(() => {
            if (selectedJobId) updateJobDetail(selectedJobId);
            refreshJobsList();
          }, 2000);
        }
      } else if (tab === 'music') {
        document.getElementById('tab-music').classList.add('border-winter-accent', 'text-winter-accent');
        document.getElementById('tab-music').classList.remove('border-transparent', 'text-winter-primary/80');
        document.getElementById('tab-content-music').classList.remove('hidden');
        loadAudioList('all');
        if (pollInterval) {
          clearInterval(pollInterval);
          pollInterval = null;
        }
      }
      feather.replace();
    }

    async function handleAction() {
      const query = document.getElementById('search-input').value.trim();
      const searchType = document.getElementById('search-type').value;
      
      if (!query) {
        showError('Enter a query or URL');
        return;
      }
      
      const btn = document.getElementById('action-btn');
      btn.disabled = true;
      if (searchType === 'direct') {
        btn.innerHTML = '<i data-feather="loader" class="w-5 h-5 animate-spin"></i><span>Downloading...</span>';
        feather.replace();
        try {
          const response = await fetch(`${API_BASE}/download`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              query: query,
              audio: true,
              video: false,
              transcripts: false,
              format: 'mp3',
              max_results: 1,
              concurrent_downloads: 1,
              delay: 0,
              search_type: 'direct',
              urls: [query],
              no_overwrite: document.getElementById('opt-no-overwrite').checked
            })
          });
          if (!response.ok) throw new Error(`HTTP ${response.status}`);
          const data = await response.json();
          jobs[data.job_id] = data;
          selectedJobId = data.job_id;
          document.getElementById('search-input').value = '';
          switchTab('jobs');
          showError('Download started!', true);
        } catch (e) {
          showError(`Download failed: ${e.message}`);
        } finally {
          btn.disabled = false;
          btn.innerHTML = '<i data-feather="search" class="w-6 h-6"></i><span>Search / Download</span>';
          feather.replace();
        }
      } else {
        btn.innerHTML = '<i data-feather="loader" class="w-5 h-5 animate-spin"></i><span>Searching...</span>';
        feather.replace();
        try {
          const response = await fetch(`${API_BASE}/search`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ 
              query, 
              max_results: 50, 
              search_type: searchType 
            })
          });
          if (!response.ok) throw new Error(`HTTP ${response.status}`);
          const data = await response.json();
          selectedVideos.clear();
          videoTitles = data.titles || {};
          displaySearchResults(data.results, data.titles);
        } catch (e) {
          showError(`Search failed: ${e.message}`);
        } finally {
          btn.disabled = false;
          btn.innerHTML = '<i data-feather="search" class="w-6 h-6"></i><span>Search / Download</span>';
          feather.replace();
        }
      }
    }

    function displaySearchResults(results, titles) {
      const container = document.getElementById('search-results');
      const list = document.getElementById('video-list');
      const count = document.getElementById('result-count');
      count.textContent = results.length;
      list.innerHTML = '';
      results.forEach((url, index) => {
        const item = document.createElement('label');
        item.className = 'flex items-center space-x-3 bg-winter-dark/50 hover:bg-winter-dark/70 border border-winter-accent/30 rounded-lg p-3 cursor-pointer transition-colors';
        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.className = 'w-5 h-5 rounded border-winter-accent/50 bg-winter-dark/80 text-winter-accent focus:ring-winter-accent cursor-pointer';
        checkbox.dataset.url = url;
        checkbox.onchange = () => toggleVideo(url);
        const textDiv = document.createElement('div');
        textDiv.className = 'flex-1 min-w-0';
        const title = document.createElement('p');
        title.className = 'text-sm font-medium text-winter-accent truncate';
        title.textContent = titles[url] || `Video ${index + 1} (Title not available)`;
        const urlText = document.createElement('p');
        urlText.className = 'text-xs text-winter-primary/80 truncate';
        urlText.textContent = url;
        textDiv.appendChild(title);
        textDiv.appendChild(urlText);
        item.appendChild(checkbox);
        item.appendChild(textDiv);
        list.appendChild(item);
      });
      container.classList.remove('hidden');
      document.getElementById('download-options').classList.add('hidden');
      feather.replace();
    }

    function toggleVideo(url) {
      if (selectedVideos.has(url)) {
        selectedVideos.delete(url);
      } else {
        selectedVideos.add(url);
      }
      updateDownloadOptions();
    }

    function toggleSelectAll() {
      const checkboxes = Array.from(document.querySelectorAll('#video-list input[type="checkbox"]'));
      const allChecked = checkboxes.every(cb => cb.checked);
      checkboxes.forEach(cb => {
        cb.checked = !allChecked;
        const url = cb.dataset.url;
        if (!allChecked) {
          selectedVideos.add(url);
        } else {
          selectedVideos.delete(url);
        }
      });
      updateDownloadOptions();
      document.getElementById('select-all-text').textContent = allChecked ? 'Select All' : 'Deselect All';
    }

    function updateDownloadOptions() {
      const options = document.getElementById('download-options');
      const formatContainer = document.getElementById('format-container');
      if (selectedVideos.size > 0) {
        options.classList.remove('hidden');
        formatContainer.classList.toggle('hidden', !document.getElementById('opt-audio').checked);
        document.getElementById('download-btn-text').textContent = `Download ${selectedVideos.size} Video${selectedVideos.size !== 1 ? 's' : ''}`;
      } else {
        options.classList.add('hidden');
      }
      feather.replace();
    }

    async function handleDownload() {
      const query = document.getElementById('search-input').value.trim();
      const searchType = document.getElementById('search-type').value;
      const audio = document.getElementById('opt-audio').checked;
      const video = document.getElementById('opt-video').checked;
      const transcripts = document.getElementById('opt-transcripts').checked;
      if (!audio && !video && !transcripts) {
        showError('Select at least one option: audio, video, or transcripts');
        return;
      }
      const format = document.getElementById('audio-format').value;
      const concurrent = parseInt(document.getElementById('concurrent-slider').value);
      const delay = parseFloat(document.getElementById('delay-slider').value);
      const no_overwrite = document.getElementById('opt-no-overwrite').checked;
      const urls = Array.from(selectedVideos);
      const btn = document.getElementById('download-btn');
      btn.disabled = true;
      btn.innerHTML = '<i data-feather="loader" class="w-5 h-5 animate-spin"></i><span>Starting Download...</span>';
      feather.replace();
      try {
        const response = await fetch(`${API_BASE}/download`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            query,
            audio,
            video,
            transcripts,
            format,
            max_results: urls.length,
            concurrent_downloads: concurrent,
            delay,
            search_type: 'direct',
            urls,
            no_overwrite
          })
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        jobs[data.job_id] = data;
        selectedJobId = data.job_id;
        switchTab('jobs');
        document.getElementById('search-results').classList.add('hidden');
        document.getElementById('search-input').value = '';
        selectedVideos.clear();
        showError(`Download queued: Job ${data.job_id.slice(-8)}`, true);
      } catch (e) {
        showError(e.message);
      } finally {
        btn.disabled = false;
        btn.innerHTML = '<i data-feather="download" class="w-5 h-5"></i><span>Download Videos</span>';
        feather.replace();
        updateDownloadOptions();
      }
    }

    function showError(msg, isSuccess = false) {
      const box = document.getElementById('error-box');
      const text = document.getElementById('error-text');
      const icon = box.querySelector('i');
      text.textContent = msg;
      if (isSuccess) {
        box.classList.remove('bg-winter-primary/20', 'border-winter-primary/60');
        box.classList.add('bg-winter-accent/20', 'border-winter-accent/60');
        text.classList.remove('text-winter-primary');
        text.classList.add('text-winter-accent');
        icon.classList.remove('text-winter-primary');
        icon.classList.add('text-winter-accent');
      } else {
        box.classList.remove('bg-winter-accent/20', 'border-winter-accent/60');
        box.classList.add('bg-winter-primary/20', 'border-winter-primary/60');
        text.classList.remove('text-winter-accent');
        text.classList.add('text-winter-primary');
        icon.classList.remove('text-winter-accent');
        icon.classList.add('text-winter-primary');
      }
      box.classList.remove('hidden');
      setTimeout(() => box.classList.add('hidden'), 5000);
    }

    async function fetchJobProgress(id) {
      try {
        const response = await fetch(`${API_BASE}/progress/${id}`);
        const data = await response.json();
        if (jobs[id]) {
          jobs[id] = { ...jobs[id], ...data };
        }
        return data;
      } catch (e) {
        console.error(`Progress fetch failed for ${id}:`, e);
        return null;
      }
    }

    async function refreshJobsList() {
      const list = document.getElementById('jobs-list');
      const promises = Object.keys(jobs).map(id => fetchJobProgress(id));
      await Promise.allSettled(promises);
      list.innerHTML = '';
      if (Object.keys(jobs).length === 0) {
        list.innerHTML = '<p class="text-center text-winter-primary/70 py-8">No jobs yet—start a download! <i data-feather="ghost" class="inline w-4 h-4"></i></p>';
        feather.replace();
        return;
      }
      Object.keys(jobs).sort((a, b) => (jobs[b]?.start_time || 0) - (jobs[a]?.start_time || 0)).forEach(id => {
        const job = jobs[id];
        const card = document.createElement('div');
        card.className = `job-card ${selectedJobId === id ? 'bg-winter-accent/10 border-winter-accent/50' : 'bg-winter-dark/50 border-winter-accent/30'} border rounded-lg p-4 cursor-pointer transition-colors hover:border-winter-accent/50`;
        card.onclick = (e) => selectJob(id, e);
        const header = document.createElement('div');
        header.className = 'flex justify-between items-center mb-3';
        const title = document.createElement('h3');
        title.className = 'text-base font-semibold text-white truncate flex-1 min-w-0';
        title.textContent = job.query?.substring(0, 50) || 'Unknown Query';
        const statusBadge = document.createElement('span');
        statusBadge.className = 'text-xs font-medium px-2 py-1 rounded-full';
        let statusText = job.status || 'queued';
        let statusColor = 'bg-winter-secondary/30 text-winter-primary';
        switch (statusText) {
          case 'complete':
            statusText = 'Complete';
            statusColor = 'bg-winter-accent/30 text-winter-accent';
            break;
          case 'failed':
            statusText = 'Failed';
            statusColor = 'bg-red-500/20 text-red-400';
            break;
          case 'downloading':
            statusText = 'Downloading';
            statusColor = 'bg-orange-500/20 text-orange-400';
            break;
        }
        statusBadge.textContent = statusText;
        statusBadge.className += ` ${statusColor}`;
        header.appendChild(title);
        header.appendChild(statusBadge);
        const progressBar = document.createElement('div');
        progressBar.className = 'w-full bg-winter-dark/80 rounded-full h-2 mb-2';
        const fill = document.createElement('div');
        fill.className = 'bg-gradient-to-r from-winter-accent to-winter-secondary h-2 rounded-full';
        fill.style.width = `${job.progress || 0}%`;
        progressBar.appendChild(fill);
        const message = document.createElement('p');
        message.className = 'text-sm text-winter-primary/80 truncate';
        message.textContent = job.message || 'Initializing...';
        card.appendChild(header);
        card.appendChild(progressBar);
        card.appendChild(message);
        list.appendChild(card);
      });
      if (selectedJobId && jobs[selectedJobId]) {
        updateJobDetail(selectedJobId);
      }
    }

    function selectJob(id, e) {
      selectedJobId = id;
      updateJobDetail(id);
      document.querySelectorAll('.job-card').forEach(card => {
        card.classList.remove('bg-winter-accent/10', 'border-winter-accent/50');
        card.classList.add('bg-winter-dark/50', 'border-winter-accent/30');
      });
      e.currentTarget.classList.remove('bg-winter-dark/50', 'border-winter-accent/30');
      e.currentTarget.classList.add('bg-winter-accent/10', 'border-winter-accent/50');
    }

    async function updateJobDetail(id) {
      await fetchJobProgress(id);
      const job = jobs[id];
      if (!job) return;
      const detail = document.getElementById('job-detail');
      detail.classList.remove('hidden');
      detail.innerHTML = '';
      const header = document.createElement('div');
      header.className = 'flex justify-between items-center mb-6';
      const title = document.createElement('h2');
      title.className = 'text-xl font-semibold text-white truncate flex-1 min-w-0';
      title.textContent = `Job: ${job.query?.substring(0, 60) || 'N/A'}${job.query?.length > 60 ? '...' : ''}`;
      const elapsed = document.createElement('span');
      elapsed.className = 'text-sm text-winter-primary/80 whitespace-nowrap ml-4';
      const mins = Math.floor((job.elapsed || 0) / 60);
      const secs = Math.floor((job.elapsed || 0) % 60);
      elapsed.textContent = `Elapsed: ${mins}m ${secs}s`;
      header.appendChild(title);
      header.appendChild(elapsed);
      detail.appendChild(header);
      const statsGrid = document.createElement('div');
      statsGrid.className = 'grid grid-cols-2 md:grid-cols-4 gap-3 mb-6';
      const stats = [
        { label: 'Total', value: job.total_videos || 0, color: 'text-white' },
        { label: 'Completed', value: job.completed_videos || 0, color: 'text-winter-accent' },
        { label: 'Failed', value: job.failed_videos || 0, color: 'text-red-400' },
        { label: 'Progress', value: `${job.progress || 0}%`, color: 'text-winter-accent' }
      ];
      stats.forEach(stat => {
        const box = document.createElement('div');
        box.className = 'bg-winter-dark/50 border border-winter-accent/30 rounded-lg p-4 text-center';
        const val = document.createElement('p');
        val.className = `text-2xl font-bold ${stat.color} mb-1`;
        val.textContent = stat.value;
        const lab = document.createElement('p');
        lab.className = 'text-xs text-winter-primary/80';
        lab.textContent = stat.label;
        box.appendChild(val);
        box.appendChild(lab);
        statsGrid.appendChild(box);
      });
      detail.appendChild(statsGrid);
      const msg = document.createElement('p');
      msg.className = 'text-lg font-medium text-winter-accent mb-6';
      msg.textContent = job.message || 'No updates yet';
      detail.appendChild(msg);
      if (job.results && job.results.length > 0) {
        const table = document.createElement('div');
        table.className = 'bg-winter-dark/50 border border-winter-accent/30 rounded-lg overflow-hidden';
        const headerRow = document.createElement('div');
        headerRow.className = 'grid grid-cols-6 gap-4 bg-winter-accent/10 p-3 border-b border-winter-accent/30';
        ['Title', 'Status', 'Size (MB)', 'Duration', 'Retries', 'IP'].forEach(text => {
          const cell = document.createElement('div');
          cell.className = 'text-sm font-medium text-winter-accent truncate';
          cell.textContent = text;
          headerRow.appendChild(cell);
        });
        table.appendChild(headerRow);
        job.results.forEach(result => {
          const row = document.createElement('div');
          row.className = 'grid grid-cols-6 gap-4 p-3 border-b border-winter-accent/20';
          [result.title || 'Unknown', result.status, result.size_mb || 0, (result.duration || 0).toFixed(1), result.retries || 0, result.ip || 'Unknown'].forEach(val => {
            const cell = document.createElement('div');
            cell.className = 'text-xs text-winter-light truncate';
            cell.textContent = val;
            row.appendChild(cell);
          });
          table.appendChild(row);
        });
        detail.appendChild(table);
      }
    }
  </script>
</body>
</html>"""

# ----------------------- BACKEND CODE -----------------------

def sanitize_dirname(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode('ascii')
    clean = re.sub(r'[<>:"/\\|?*]', '', s).replace(' ', '_').strip()
    return clean or "search_results"

def ensure_dirs():
    for d in [OUTPUT_AUDIO, OUTPUT_VIDEO, OUTPUT_TRANSCRIPTS]:
        d.mkdir(parents=True, exist_ok=True)

def get_proxies():
    if TOR_ENABLED:
        return {"http": "socks5h://127.0.0.1:9050", "https": "socks5h://127.0.0.1:9050"}
    return None

def get_ip():
    try:
        resp = requests.get('https://ident.me', timeout=10, proxies=get_proxies())
        return resp.text.strip()
    except Exception as e:
        logger.error(f"Failed to get IP: {e}")
        return "Unknown"

@backoff.on_exception(backoff.expo, Exception, max_tries=5, max_time=60)
def get_video_title(url):
    try:
        ydl_opts = {
            'quiet': True,
            'no_warnings': True,
            'user_agent': random.choice(USER_AGENTS),
            'extract_flat': True,
            'proxy': 'socks5://127.0.0.1:9050' if TOR_ENABLED else None,
        }
        if COOKIE_ENABLED and COOKIE_FILE.exists():
            ydl_opts['cookiefile'] = str(COOKIE_FILE)
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if 'title' in info:
                return info['title']
    except Exception as e:
        logger.error(f"yt_dlp title extraction failed for {url}: {e}")
    
    # Fallback to web scraping
    try:
        headers = {'User-Agent': random.choice(USER_AGENTS)}
        resp = requests.get(url, headers=headers, timeout=15, proxies=get_proxies())
        title_match = re.search(r'<title>(.*?)</title>', resp.text)
        if title_match:
            title = title_match.group(1).strip().replace(' - YouTube', '').replace(' - YouTube Music', '')
            return title
    except Exception as e:
        logger.error(f"Fallback title failed for {url}: {e}")
    
    return f"Title not available ({url})"

@backoff.on_exception(backoff.expo, Exception, max_tries=5, max_time=60)
def search_youtube_broad(query, max_results=10):
    search_url = f"https://html.duckduckgo.com/html/?q={quote_plus(query + ' youtube')}"
    headers = {
        'User-Agent': random.choice(USER_AGENTS)
    }
    
    response = requests.get(search_url, headers=headers, timeout=30, proxies=get_proxies())
    response.raise_for_status()
    
    pattern = r'href="([^"]*youtube\.com/watch[^"]*)"'
    youtube_urls = re.findall(pattern, response.text)
    
    pattern_short = r'href="([^"]*youtu\.be/[^"]*)"'
    youtube_urls.extend(re.findall(pattern_short, response.text))
    
    urls = []
    seen = set()
    
    for url in youtube_urls:
        if url.startswith('//duckduckgo.com/l/?'):
            try:
                parsed = urllib.parse.urlparse(url)
                params = urllib.parse.parse_qs(parsed.query)
                if 'uddg' in params:
                    url = params['uddg'][0]
            except:
                continue
        
        if url.startswith('//'):
            url = 'https:' + url
        elif not url.startswith('http'):
            url = 'https://' + url
            
        video_id = None
        if 'youtube.com/watch' in url:
            try:
                parsed = urllib.parse.urlparse(url)
                params = urllib.parse.parse_qs(parsed.query)
                if 'v' in params:
                    video_id = params['v'][0]
            except:
                continue
        elif 'youtu.be/' in url:
            try:
                video_id = url.split('youtu.be/')[1].split('?')[0].split('&')[0]
            except:
                continue
        
        if video_id and video_id not in seen:
            seen.add(video_id)
            normalized_url = f'https://www.youtube.com/watch?v={video_id}'
            urls.append(normalized_url)
            
            if len(urls) >= max_results:
                break
    
    return urls

@backoff.on_exception(backoff.expo, Exception, max_tries=5, max_time=60)
def search_youtube_precise(query, max_results=10):
    url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)} site:youtube.com OR site:music.youtube.com"
    headers = {'User-Agent': random.choice(USER_AGENTS)}
    
    response = requests.get(url, headers=headers, timeout=30, proxies=get_proxies())
    response.raise_for_status()
    
    pattern = r'<a[^>]+class="result__a"[^>]+href="([^"]+)"'
    raw_urls = re.findall(pattern, response.text)
    
    urls = []
    seen = set()
    
    for u in raw_urls:
        if u.startswith("//"):
            u = "https:" + u
        if "uddg=" in u:
            parsed = urllib.parse.urlparse(u)
            qs = urllib.parse.parse_qs(parsed.query)
            if "uddg" in qs:
                u = urllib.parse.unquote(qs["uddg"][0])
        
        if ("youtube.com" in u or "youtu.be" in u) and u not in seen:
            seen.add(u)
            urls.append(u)
            if len(urls) >= max_results:
                break
    
    return urls

@backoff.on_exception(backoff.expo, Exception, max_tries=5, max_time=60)
def get_playlist_videos(playlist_url, max_results=50):
    ydl_opts = {
        'quiet': True,
        'no_warnings': True,
        'user_agent': random.choice(USER_AGENTS),
        'extract_flat': True,
        'playlistend': max_results,
        'proxy': 'socks5://127.0.0.1:9050' if TOR_ENABLED else None,
    }
    if COOKIE_ENABLED and COOKIE_FILE.exists():
        ydl_opts['cookiefile'] = str(COOKIE_FILE)
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(playlist_url, download=False)
        return [entry['url'] for entry in info['entries'] if entry and 'url' in entry]

@backoff.on_exception(backoff.expo, Exception, max_tries=5, max_time=60)
def get_channel_videos(channel_url, max_results=50):
    ydl_opts = {
        'quiet': True,
        'no_warnings': True,
        'user_agent': random.choice(USER_AGENTS),
        'extract_flat': True,
        'playlistend': max_results,
        'proxy': 'socks5://127.0.0.1:9050' if TOR_ENABLED else None,
    }
    if COOKIE_ENABLED and COOKIE_FILE.exists():
        ydl_opts['cookiefile'] = str(COOKIE_FILE)
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(channel_url, download=False)
        return [entry['url'] for entry in info['entries'] if entry and 'url' in entry]

@backoff.on_exception(backoff.expo, Exception, max_tries=5, max_time=300)
def download_single_video(url, audio, video, transcripts, audio_dir, video_dir, trans_dir, audio_format, current_ip, no_overwrite=False):
    result = {
        'url': url,
        'title': get_video_title(url),
        'status': 'pending',
        'size_mb': 0,
        'duration': 0,
        'retries': 0,
        'ip': current_ip
    }
    
    try:
        ydl_opts = {
            'quiet': False,
            'no_warnings': False,
            'user_agent': random.choice(USER_AGENTS),
            'retries': 10,
            'fragment_retries': 10,
            'sleep_interval': 1,
            'max_sleep_interval': 5,
            'no_overwrites': no_overwrite,
            'continuedl': True,
            'nopart': False,
            'socket_timeout': 30,
            'proxy': 'socks5://127.0.0.1:9050' if TOR_ENABLED else None,
        }
        if COOKIE_ENABLED and COOKIE_FILE.exists():
            ydl_opts['cookiefile'] = str(COOKIE_FILE)
        
        start_time = time.time()
        
        if audio and audio_dir:
            ydl_opts['format'] = 'bestaudio'
            ydl_opts['postprocessors'] = [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': audio_format,
                'preferredquality': '0',
            }]
            ydl_opts['outtmpl'] = str(audio_dir / '%(title)s.%(ext)s')
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                if info and 'filesize' in info:
                    result['size_mb'] = round(info['filesize'] / (1024 * 1024), 2)
        
        if video and video_dir:
            ydl_opts.pop('postprocessors', None)
            ydl_opts['format'] = 'bestvideo+bestaudio/best'
            ydl_opts['merge_output_format'] = 'mp4'
            ydl_opts['outtmpl'] = str(video_dir / '%(title)s.%(ext)s')
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                if info and 'filesize' in info:
                    result['size_mb'] = round(info['filesize'] / (1024 * 1024), 2)
        
        if transcripts and trans_dir:
            ydl_opts.pop('postprocessors', None)
            ydl_opts['writesubtitles'] = True
            ydl_opts['writeautomaticsub'] = True
            ydl_opts['subtitleslangs'] = ['en']
            ydl_opts['skip_download'] = True
            ydl_opts['outtmpl'] = str(trans_dir / '%(title)s.%(ext)s')
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])
        
        result['duration'] = time.time() - start_time
        result['status'] = 'success'
        
    except Exception as e:
        logger.error(f"Download failed for {url}: {e}")
        result['status'] = 'failed'
        result['error'] = str(e)
    
    return result

def process_download_job(job_id, query, urls, audio, video, transcripts, audio_format, concurrent, delay, no_overwrite):
    job = jobs[job_id]
    job['status'] = 'downloading'
    job['start_time'] = time.time()
    save_job(job_id)
    
    subdir = sanitize_dirname(query)
    audio_dir = OUTPUT_AUDIO / subdir if audio else None
    video_dir = OUTPUT_VIDEO / subdir if video else None
    trans_dir = OUTPUT_TRANSCRIPTS / subdir if transcripts else None
    
    if audio_dir:
        audio_dir.mkdir(parents=True, exist_ok=True)
    if video_dir:
        video_dir.mkdir(parents=True, exist_ok=True)
    if trans_dir:
        trans_dir.mkdir(parents=True, exist_ok=True)
    
    job['total_videos'] = len(urls)
    job['completed_videos'] = 0
    job['failed_videos'] = 0
    job['results'] = []
    
    current_ip = get_ip()
    
    with ThreadPoolExecutor(max_workers=concurrent) as executor:
        futures = []
        for url in urls:
            future = executor.submit(
                download_single_video,
                url, audio, video, transcripts,
                audio_dir, video_dir, trans_dir,
                audio_format, current_ip, no_overwrite
            )
            futures.append(future)
            if delay > 0:
                time.sleep(delay)
        
        for future in futures:
            result = future.result()
            job['results'].append(result)
            if result['status'] == 'success':
                job['completed_videos'] += 1
            else:
                job['failed_videos'] += 1
            
            job['progress'] = int((job['completed_videos'] + job['failed_videos']) / job['total_videos'] * 100)
            job['message'] = f"Completed {job['completed_videos']}/{job['total_videos']} videos"
            save_job(job_id)
    
    job['status'] = 'complete'
    job['elapsed'] = time.time() - job['start_time']
    job['message'] = f"Download complete: {job['completed_videos']} succeeded, {job['failed_videos']} failed"
    save_job(job_id)

def run_batch_mode(txt_file, delay=5.0, max_results=5, search_type='broad', no_overwrite=False, format='mp3'):
    ensure_dirs()
    if not Path(txt_file).exists():
        logger.error(f"TXT file not found: {txt_file}")
        return
    with open(txt_file, 'r') as f:
        artists = [line.strip() for line in f if line.strip()]
    for artist in artists:
        logger.info(f"Processing artist: {artist}")
        query = f"{artist} music"
        if search_type == 'broad':
            urls = search_youtube_broad(query, max_results)
        else:
            urls = search_youtube_precise(query, max_results)
        if not urls:
            logger.warning(f"No videos found for {artist}")
            continue
        subdir = sanitize_dirname(artist)
        audio_dir = OUTPUT_AUDIO / subdir
        audio_dir.mkdir(parents=True, exist_ok=True)
        current_ip = get_ip()
        for url in urls:
            logger.info(f"Downloading {url} for {artist}")
            download_single_video(url, True, False, False, audio_dir, None, None, format, current_ip, no_overwrite)
            time.sleep(delay)
        logger.info(f"Completed {artist}")

class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    max_results: Optional[int] = Field(50, ge=1, le=100)
    search_type: str = Field('broad', pattern='^(broad|precise|playlist|channel)$')

class SearchResponse(BaseModel):
    query: str
    results: List[str]
    titles: Dict[str, str]
    count: int
    subdir: str

class DownloadRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    audio: bool = True
    video: bool = False
    transcripts: bool = False
    format: str = Field('mp3', pattern='^(mp3|aac|flac|wav|ogg|opus|m4a)$')
    max_results: Optional[int] = Field(10, ge=1, le=100)
    concurrent_downloads: Optional[int] = Field(3, ge=1, le=10)
    delay: Optional[float] = Field(0.0, ge=0.0, le=10.0)
    search_type: str = Field('broad', pattern='^(broad|precise|playlist|channel|direct)$')
    urls: Optional[List[str]] = None
    no_overwrite: bool = False

class DownloadResponse(BaseModel):
    job_id: str
    query: str
    status: str
    message: str

class StatusResponse(BaseModel):
    message: str
    current_ip: str
    cookies_found: bool

class ProgressResponse(BaseModel):
    job_id: str
    query: str
    status: str
    progress: int
    message: str
    total_videos: int
    completed_videos: int
    failed_videos: int
    elapsed: float
    results: List[dict]

# Database connection
conn = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    global conn
    conn = sqlite3.connect(str(DB_FILE), check_same_thread=False)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS jobs
                 (job_id TEXT PRIMARY KEY, data TEXT)''')
    conn.commit()
    rows = c.execute('SELECT * FROM jobs').fetchall()
    for row in rows:
        jobs[row[0]] = json.loads(row[1])
    ensure_dirs()
    logger.info("GhostTube V5.6 starting...")
    if COOKIE_FILE.exists():
        logger.info(f"Cookie file found: {COOKIE_FILE}")
    else:
        logger.info("No cookie file found (YT_cookies.txt)")
    
    yield
    
    # Shutdown
    if conn:
        conn.close()
    logger.info("GhostTube V5.6 shutting down...")

app = FastAPI(title="GhostTube V5.6 API", version="5.6", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/audio", StaticFiles(directory=OUTPUT_AUDIO), name="audio")

def save_job(job_id):
    data = json.dumps(jobs[job_id])
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO jobs (job_id, data) VALUES (?, ?)", (job_id, data))
    conn.commit()

@app.get("/", response_class=HTMLResponse)
async def root():
    return HTML_CONTENT

@app.get("/api/status", response_model=StatusResponse)
async def status():
    ip = get_ip()
    return StatusResponse(
        message="Running",
        current_ip=ip,
        cookies_found=COOKIE_FILE.exists()
    )

@app.get("/api/genres")
async def genres():
    return sorted([str(d.relative_to(OUTPUT_AUDIO)) for d in OUTPUT_AUDIO.rglob('*') if d.is_dir()])

@app.get("/api/audio_files")
async def get_audio_files(genre: str = 'all'):
    if genre == 'all':
        return [str(f.relative_to(OUTPUT_AUDIO)) for f in OUTPUT_AUDIO.rglob('*') if f.is_file() and f.suffix in ['.mp3', '.aac', '.flac', '.wav', '.ogg', '.opus', '.m4a']]
    else:
        genre_dir = OUTPUT_AUDIO / genre
        if not genre_dir.exists() or not genre_dir.is_dir():
            return []
        return [str(f.relative_to(OUTPUT_AUDIO)) for f in genre_dir.rglob('*') if f.is_file() and f.suffix in ['.mp3', '.aac', '.flac', '.wav', '.ogg', '.opus', '.m4a']]

@app.post("/api/toggle_tor")
async def toggle_tor_post():
    global TOR_ENABLED
    TOR_ENABLED = not TOR_ENABLED
    return {"status": "on" if TOR_ENABLED else "off"}

@app.get("/api/toggle_tor")
async def toggle_tor_get():
    return {"status": "on" if TOR_ENABLED else "off"}

@app.post("/api/toggle_cookie")
async def toggle_cookie_post():
    global COOKIE_ENABLED
    COOKIE_ENABLED = not COOKIE_ENABLED
    return {"status": "on" if COOKIE_ENABLED else "off"}

@app.get("/api/toggle_cookie")
async def toggle_cookie_get():
    return {"status": "on" if COOKIE_ENABLED else "off"}

@app.post("/api/search", response_model=SearchResponse)
async def api_search(req: SearchRequest):
    try:
        results = []
        
        if req.search_type == 'broad':
            results = search_youtube_broad(req.query, req.max_results)
        elif req.search_type == 'precise':
            results = search_youtube_precise(req.query, req.max_results)
        elif req.search_type == 'playlist':
            results = get_playlist_videos(req.query, req.max_results)
        elif req.search_type == 'channel':
            results = get_channel_videos(req.query, req.max_results)
        
        if not results:
            raise HTTPException(404, f"No videos found using {req.search_type} search")
        
        titles = {}
        for url in results:
            titles[url] = get_video_title(url)
        
        return SearchResponse(
            query=req.query,
            results=results,
            titles=titles,
            count=len(results),
            subdir=sanitize_dirname(req.query)
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Search failed: {e}")
        raise HTTPException(500, str(e))

@app.post("/api/download", response_model=DownloadResponse)
async def api_download(req: DownloadRequest, background_tasks: BackgroundTasks):
    if not (req.audio or req.video or req.transcripts):
        raise HTTPException(400, "Select at least one download type")
    
    try:
        urls = []
        
        if req.search_type == 'direct':
            if req.urls:
                urls = req.urls
            else:
                if 'list=' in req.query:
                    urls = get_playlist_videos(req.query, req.max_results)
                elif '/c/' in req.query or '/channel/' in req.query or '/user/' in req.query or '/@' in req.query:
                    urls = get_channel_videos(req.query, req.max_results)
                else:
                    urls = [req.query] if req.query.startswith('http') else []
        elif req.search_type == 'broad':
            urls = search_youtube_broad(req.query, req.max_results)
        elif req.search_type == 'precise':
            urls = search_youtube_precise(req.query, req.max_results)
        elif req.search_type == 'playlist':
            urls = get_playlist_videos(req.query, req.max_results)
        elif req.search_type == 'channel':
            urls = get_channel_videos(req.query, req.max_results)
        
        if not urls:
            raise HTTPException(404, f"No videos found using {req.search_type} method")
        
        job_id = str(uuid.uuid4())
        jobs[job_id] = {
            'job_id': job_id,
            'query': req.query,
            'status': 'queued',
            'progress': 0,
            'message': 'Initializing download...',
            'total_videos': len(urls),
            'completed_videos': 0,
            'failed_videos': 0,
            'start_time': 0,
            'elapsed': 0,
            'results': []
        }
        save_job(job_id)
        
        background_tasks.add_task(
            process_download_job,
            job_id, req.query, urls,
            req.audio, req.video, req.transcripts,
            req.format, req.concurrent_downloads, req.delay, req.no_overwrite
        )
        
        return DownloadResponse(
            job_id=job_id,
            query=req.query,
            status='queued',
            message=f'Download queued for {len(urls)} videos using {req.search_type} method'
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Download endpoint failed: {e}")
        raise HTTPException(500, str(e))

@app.get("/api/progress/{job_id}", response_model=ProgressResponse)
async def get_progress(job_id: str):
    if job_id not in jobs:
        raise HTTPException(404, "Job not found")
    
    job = jobs[job_id]
    return ProgressResponse(
        job_id=job['job_id'],
        query=job['query'],
        status=job['status'],
        progress=job['progress'],
        message=job['message'],
        total_videos=job['total_videos'],
        completed_videos=job['completed_videos'],
        failed_videos=job['failed_videos'],
        elapsed=job['elapsed'],
        results=job.get('results', [])
    )

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="GhostTube V5.6 - Run server or batch mode")
    parser.add_argument("--batch", action="store_true", help="Run in batch mode from TXT file")
    parser.add_argument("--txt-file", type=str, help="Path to TXT file with artist names (one per line)")
    parser.add_argument("--delay", type=float, default=5.0, help="Delay (seconds) between downloads (default: 5.0)")
    parser.add_argument("--max-results", type=int, default=5, help="Max videos per artist (default: 5)")
    parser.add_argument("--search-type", choices=["broad", "precise"], default="broad", help="Search type (default: broad)")
    parser.add_argument("--no-overwrite", action="store_true", help="Skip existing files (no overwrite)")
    parser.add_argument("--format", default="mp3", choices=["mp3", "aac", "flac", "wav", "ogg", "opus", "m4a"], help="Audio format (default: mp3)")

    args = parser.parse_args()

    if args.batch:
        if not args.txt_file:
            parser.error("--txt-file is required for batch mode")
        run_batch_mode(args.txt_file, args.delay, args.max_results, args.search_type, args.no_overwrite, args.format)
    else:
        import uvicorn
        uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")
