// Loop player for the Trame sonore player (runs as gr.HTML js_on_load; `element` is the component).
// Web Audio loops an AudioBuffer sample-accurately, so the loop seam is heard exactly as cut.
const state = {
  ctx: null, gain: null, buffer: null, source: null,
  src: null, peaks: [], peaksText: null, playing: false, startedAt: 0, offset: 0, volume: 0.8, volumeOpen: false,
};

// Drawn icons (a text glyph keeps its font's spacing and is never truly centred).
const SVG = (body) => `<svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true">${body}</svg>`;
const ICONS = {
  play: SVG('<path d="M8.5 5.5v13l10.5-6.5z"/>'), // nudged right: a triangle's visual centre is left of its box's
  pause: SVG('<rect x="6.5" y="5.5" width="4" height="13" rx="1"/><rect x="13.5" y="5.5" width="4" height="13" rx="1"/>'),
  mute: SVG('<path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M16 9l5 6M21 9l-5 6" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/>'),
  low: SVG('<path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M16 9.5a3.5 3.5 0 0 1 0 5" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/>'),
  high: SVG('<path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M16 9.5a3.5 3.5 0 0 1 0 5M18.5 7a7 7 0 0 1 0 10" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/>'),
};

function setIcon(button, name) {
  if (button && button.dataset.icon !== name) {
    button.dataset.icon = name;
    button.innerHTML = ICONS[name];
  }
}

function audioContext() {
  if (!state.ctx) {
    state.ctx = new AudioContext();
    state.gain = state.ctx.createGain();
    state.gain.gain.value = state.volume;
    state.gain.connect(state.ctx.destination);
  }
  return state.ctx;
}

function position() {
  if (!state.buffer) return 0;
  if (!state.playing) return state.offset;
  return (state.offset + state.ctx.currentTime - state.startedAt) % state.buffer.duration;
}

function stop() {
  if (state.playing) state.offset = position();
  if (state.source) {
    try { state.source.stop(); } catch (e) {}
    state.source.disconnect();
    state.source = null;
  }
  state.playing = false;
}

// One sound at a time: the loop, or one excerpt of a theme (plain <audio> elements).
function pauseExcerpts(except) {
  document.querySelectorAll(".theme audio").forEach((audio) => { if (audio !== except) audio.pause(); });
}

function play() {
  if (!state.buffer) return;
  pauseExcerpts();
  const ctx = audioContext();
  ctx.resume();
  const source = ctx.createBufferSource();
  source.buffer = state.buffer;
  source.loop = true;
  source.connect(state.gain);
  state.startedAt = ctx.currentTime;
  source.start(0, state.offset);
  state.source = source;
  state.playing = true;
}

function seek(fraction) {
  if (!state.buffer) return;
  const wasPlaying = state.playing;
  stop();
  state.offset = Math.min(Math.max(fraction, 0), 0.9999) * state.buffer.duration;
  if (wasPlaying) play();
}

function fmt(seconds) {
  const s = Math.floor(seconds);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function draw() {
  const root = element.querySelector(".tp");
  if (root) {
    const canvas = root.querySelector(".tp-wave");
    const ratio = window.devicePixelRatio || 1;
    const width = Math.max(1, Math.round(canvas.clientWidth * ratio));
    const height = Math.max(1, Math.round(canvas.clientHeight * ratio));
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    const g = canvas.getContext("2d");
    const style = getComputedStyle(element);
    const wave = style.getPropertyValue("--neutral-500").trim() || "#9ca3af";
    const played = style.getPropertyValue("--color-accent").trim() || "#06b6d4";
    const duration = state.buffer ? state.buffer.duration : 0;
    const progress = duration ? position() / duration : 0;
    g.clearRect(0, 0, width, height);
    const n = state.peaks.length;
    const step = width / Math.max(n, 1);
    const bar = Math.max(1, step * 0.6);
    for (let i = 0; i < n; i++) {
      const h = Math.max(1, state.peaks[i] * height * 0.95);
      g.fillStyle = (i + 0.5) / n <= progress ? played : wave;
      g.fillRect(i * step, (height - h) / 2, bar, h);
    }
    const button = root.querySelector(".tp-play");
    setIcon(button, state.playing ? "pause" : "play");
    button.disabled = !state.buffer;
    const time = root.querySelector(".tp-time");
    const text = state.buffer ? `${fmt(position())} / ${fmt(duration)}` : "loading...";
    if (time.textContent !== text) time.textContent = text;
  }
  requestAnimationFrame(draw);
}

async function load(src) {
  try {
    const response = await fetch(src);
    const buffer = await audioContext().decodeAudioData(await response.arrayBuffer());
    if (state.src === src) state.buffer = buffer;
  } catch (e) {
    console.error("Loop player: cannot load", src, e);
  }
}

// Gradio updates the template in place when the chapter changes: sync() follows the
// data attributes, and events are delegated to `element`, so nothing is bound twice.
function sync() {
  const root = element.querySelector(".tp");
  if (!root) return;
  const peaks = root.dataset.peaks || "";
  if (peaks !== state.peaksText) {
    state.peaksText = peaks;
    state.peaks = peaks.split(",").filter(Boolean).map(Number);
  }
  const src = root.dataset.src || "";
  if (src !== state.src) {
    stop();
    state.src = src;
    state.buffer = null;
    state.offset = 0;
    if (src) load(src);
  }
  const volume = root.querySelector(".tp-volume");
  if (volume && Number(volume.value) !== state.volume) volume.value = state.volume;
  root.classList.toggle("volume-open", state.volumeOpen);
  setIcon(root.querySelector(".tp-volume-button"), state.volume === 0 ? "mute" : state.volume < 0.5 ? "low" : "high");
  setIcon(root.querySelector(".tp-play"), state.playing ? "pause" : "play");
}

function setVolumeOpen(open) {
  state.volumeOpen = open;
  sync();
}

element.addEventListener("click", (event) => {
  if (event.target.closest(".tp-volume-button")) {
    setVolumeOpen(!state.volumeOpen);
    return;
  }
  if (!event.target.closest(".tp-volume-pop") && state.volumeOpen) setVolumeOpen(false);
  if (event.target.closest(".tp-play")) {
    state.playing ? stop() : play();
  } else if (event.target.closest(".tp-wave")) {
    const box = event.target.closest(".tp-wave").getBoundingClientRect();
    seek((event.clientX - box.left) / box.width);
  }
});
element.addEventListener("input", (event) => {
  if (!event.target.closest(".tp-volume")) return;
  state.volume = Number(event.target.value);
  if (state.gain) state.gain.gain.value = state.volume;
  sync();
});

document.addEventListener("click", (event) => {
  if (state.volumeOpen && !element.contains(event.target)) setVolumeOpen(false);
});

document.addEventListener("play", (event) => { // "play" does not bubble: caught on its way down
  if (!event.target.closest?.(".theme")) return;
  stop();
  pauseExcerpts(event.target);
}, true);

element.loopPlayer = { state, position, play, stop, seek }; // for inspection from the console
new MutationObserver(sync).observe(element, { childList: true, subtree: true, attributes: true, attributeFilter: ["data-src", "data-peaks"] });
sync();
requestAnimationFrame(draw);
