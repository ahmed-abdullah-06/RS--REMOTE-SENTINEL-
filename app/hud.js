// ============================================================
//  RS — JARVIS HUD  ·  frontend logic + arc reactor animation
// ============================================================

// --- API origin: same origin when served by Flask (works behind
// --- ngrok), local fallback when opened as a file:// page.
const API = (location.protocol === 'http:' || location.protocol === 'https:')
    ? location.origin
    : 'http://127.0.0.1:5000';

const $ = (id) => document.getElementById(id);

const state = {
    busy: false,
    muted: false,
    wake: false,
    mode: 'idle',          // idle | thinking | alert
    lastAlertId: 0,
    lastInput: '',
    lastResponse: '',
    modeUntil: 0,
    preset: 'chat',        // active agent preset (header selector)
};

// ══════════════ HELPERS ══════════════
function escapeHtml(s) {
    return String(s)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function md(text) {
    return escapeHtml(text)
        .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
        .replace(/`(.+?)`/g, '<code>$1</code>')
        .replace(/\n/g, '<br>');
}

function clip(s, n) {
    s = String(s).replace(/\s+/g, ' ').trim();
    return s.length > n ? s.slice(0, n) + '…' : s;
}

function setMode(mode, sub) {
    state.mode = mode;
    document.querySelector('.core').classList.toggle('thinking', mode === 'thinking');
    const labels = {
        idle:      ['STANDBY',   'AWAITING COMMAND'],
        thinking:  ['PROCESSING', 'AGENT LOOP ACTIVE'],
        listening: ['LISTENING', 'SPEAK NOW, SIR'],
        alert:     ['ATTENTION', 'PROACTIVE ALERT'],
    };
    const [a, b] = labels[mode] || labels.idle;
    $('coreState').textContent = a;
    $('coreSub').textContent = sub || b;
}

function feedLine(html, cls) {
    const box = $('feed');
    const first = box.querySelector('.feed-line.dim');
    if (first) first.remove();
    const div = document.createElement('div');
    div.className = 'feed-line ' + (cls || '');
    div.innerHTML = html;
    box.appendChild(div);
    while (box.children.length > 60) box.removeChild(box.firstChild);
    box.scrollTop = box.scrollHeight;
}

function toast(title, text, warn) {
    const box = $('toasts');
    const el = document.createElement('div');
    el.className = 'toast' + (warn ? ' warn' : '');
    el.innerHTML = `<b>${escapeHtml(title)}</b>${escapeHtml(text)}`;
    box.appendChild(el);
    setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 400); }, 6500);
    while (box.children.length > 4) box.firstChild.remove();
}

// ══════════════ CLOCK ══════════════
function tickClock() {
    const n = new Date();
    $('clock').textContent = n.toLocaleTimeString('en-GB');
    $('dateline').textContent = n.toLocaleDateString('en-US', {
        weekday: 'short', year: 'numeric', month: 'short', day: '2-digit'
    });
}
setInterval(tickClock, 1000); tickClock();

// ══════════════ BOOT SEQUENCE ══════════════
async function bootSequence() {
    const lines = [
        'INITIALIZING RS KERNEL v3.0.0',
        'MOUNTING MEMORY BANK …',
        'LINKING NEURAL CORE — LOCAL-FIRST ROUTER',
        'REGISTERING AGENT TOOLS … OK',
        'PROACTIVE MONITOR … ACTIVE',
        'WAKE WORD “HEY RS” … STANDBY',
    ];
    const box = $('bootLines');

    let mem = '0';
    try {
        const d = await (await fetch(`${API}/stats`)).json();
        mem = d.memories;
        $('chipTools').textContent = `${d.tools} TOOLS`;
        lines[3] = `REGISTERING ${d.tools} AGENT TOOLS … OK`;
    } catch (e) {}

    lines[1] = `MOUNTING MEMORY BANK — ${mem} ENTRIES RESTORED`;
    let i = 0;
    const step = () => {
        if (i < lines.length) {
            const div = document.createElement('div');
            div.textContent = lines[i];
            box.appendChild(div);
            $('bootFill').style.width = `${Math.round(((i + 1) / lines.length) * 100)}%`;
            i++;
            setTimeout(step, 190);
        } else {
            const div = document.createElement('div');
            div.className = 'ok';
            div.textContent = 'RS ONLINE — GOOD DAY, SIR';
            box.appendChild(div);
            setTimeout(() => $('boot').classList.add('hide'), 700);
        }
    };
    step();
}
$('boot').addEventListener('click', () => $('boot').classList.add('hide'));

// ══════════════ ARC REACTOR ══════════════
const cv = $('reactor');
const ctx = cv.getContext('2d');
let spin = 0, pulse = 0, W = 0, H = 0, DPR = 1;

function resize() {
    DPR = Math.min(window.devicePixelRatio || 1, 2);
    W = cv.clientWidth; H = cv.clientHeight;
    cv.width = W * DPR; cv.height = H * DPR;
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
}
window.addEventListener('resize', resize); resize();

function ring(r, width, color, glow) {
    ctx.beginPath();
    ctx.arc(W / 2, H / 2, r, 0, Math.PI * 2);
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.shadowColor = glow || color;
    ctx.shadowBlur = glow ? 14 : 0;
    ctx.stroke();
    ctx.shadowBlur = 0;
}

function segmented(r, a0, a1, width, color) {
    ctx.beginPath();
    ctx.arc(W / 2, H / 2, r, a0, a1);
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.lineCap = 'butt';
    ctx.shadowColor = color;
    ctx.shadowBlur = 16;
    ctx.stroke();
    ctx.shadowBlur = 0;
}

function drawReactor() {
    const thinking = state.mode === 'thinking';
    const speed = thinking ? 2.6 : 1;
    spin  += 0.0042 * speed;
    pulse += thinking ? 0.055 : 0.028;

    ctx.clearRect(0, 0, W, H);
    const cx = W / 2, cy = H / 2;
    const R  = Math.max(90, Math.min(W, H) * 0.33);
    const p  = (Math.sin(pulse) + 1) / 2;           // 0..1
    const cyan = thinking ? 'rgba(157,244,255,' : 'rgba(53,224,255,';

    // ── outer containment ring ──
    ring(R * 1.30, 1, 'rgba(53,224,255,.16)');

    // ── corner brackets (rotating slowly) ──
    ctx.save();
    ctx.translate(cx, cy); ctx.rotate(-spin * 0.5);
    for (let i = 0; i < 4; i++) {
        ctx.rotate(Math.PI / 2);
        ctx.beginPath();
        ctx.moveTo(R * 1.42, -R * 0.18);
        ctx.lineTo(R * 1.42, R * 0.18);
        ctx.strokeStyle = 'rgba(53,224,255,.35)';
        ctx.lineWidth = 2;
        ctx.stroke();
    }
    ctx.restore();

    // ── heavy segmented arcs (3 × 80°) ──
    for (let i = 0; i < 3; i++) {
        const a = spin * 1.4 + i * (Math.PI * 2 / 3);
        segmented(R * 1.18, a, a + 1.4, 6, cyan + (0.55 + 0.3 * p) + ')');
    }

    // ── tick ring ──
    ctx.save(); ctx.translate(cx, cy); ctx.rotate(-spin * 1.9);
    for (let i = 0; i < 72; i++) {
        const a = i * (Math.PI * 2 / 72);
        const long = i % 6 === 0;
        const r1 = R * 1.02, r2 = R * (long ? 0.94 : 0.985);
        ctx.beginPath();
        ctx.moveTo(Math.cos(a) * r1, Math.sin(a) * r1);
        ctx.lineTo(Math.cos(a) * r2, Math.sin(a) * r2);
        ctx.strokeStyle = long ? 'rgba(157,244,255,.75)' : 'rgba(53,224,255,.32)';
        ctx.lineWidth = long ? 1.8 : 1;
        ctx.stroke();
    }
    ctx.restore();

    // ── dashed orbit ──
    ctx.save();
    ctx.setLineDash([3, 12]);
    ring(R * 0.86, 1.4, 'rgba(53,224,255,.45)');
    ctx.setLineDash([]);
    ctx.restore();

    // ── radar sweep ──
    ctx.save();
    ctx.translate(cx, cy); ctx.rotate(spin * 2.4);
    for (let i = 0; i < 26; i++) {
        const a0 = -i * 0.035, a1 = a0 - 0.035;
        ctx.beginPath();
        ctx.moveTo(0, 0);
        ctx.arc(0, 0, R * 0.84, a1, a0);
        ctx.closePath();
        ctx.fillStyle = `rgba(53,224,255,${0.10 * (1 - i / 26)})`;
        ctx.fill();
    }
    ctx.beginPath(); ctx.moveTo(0, 0);
    ctx.lineTo(Math.cos(0) * R * 0.84, Math.sin(0) * R * 0.84);
    ctx.strokeStyle = 'rgba(157,244,255,.7)'; ctx.lineWidth = 1.4; ctx.stroke();
    ctx.restore();

    // ── orbiting nodes ──
    for (let i = 0; i < 3; i++) {
        const a = spin * (1.6 + i * 0.7) + i * 2.1;
        const r = R * (0.86 + i * 0.16);
        const x = cx + Math.cos(a) * r, y = cy + Math.sin(a) * r;
        ctx.beginPath(); ctx.arc(x, y, 3.4, 0, Math.PI * 2);
        ctx.fillStyle = '#9df4ff';
        ctx.shadowColor = '#35e0ff'; ctx.shadowBlur = 14;
        ctx.fill(); ctx.shadowBlur = 0;
    }

    // ── reticle crosshair ──
    ctx.strokeStyle = 'rgba(53,224,255,.30)'; ctx.lineWidth = 1;
    [[cx - R * 1.5, cy, cx - R * 1.36, cy], [cx + R * 1.36, cy, cx + R * 1.5, cy],
     [cx, cy - R * 1.5, cx, cy - R * 1.36], [cx, cy + R * 1.36, cx, cy + R * 1.5]]
        .forEach(([x1, y1, x2, y2]) => {
            ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
        });

    // ── core reactor ──
    const coreR = R * 0.30 * (1 + p * 0.07);
    const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, coreR * 2.4);
    g.addColorStop(0, `rgba(230,253,255,${0.92})`);
    g.addColorStop(0.28, `rgba(53,224,255,${0.55 + 0.3 * p})`);
    g.addColorStop(1, 'rgba(53,224,255,0)');
    ctx.beginPath(); ctx.arc(cx, cy, coreR * 2.4, 0, Math.PI * 2);
    ctx.fillStyle = g; ctx.fill();

    ring(coreR, 2.2, `rgba(157,244,255,${0.75 + 0.25 * p})`);

    // hexagon inside the core
    ctx.save(); ctx.translate(cx, cy); ctx.rotate(-spin * 3);
    ctx.beginPath();
    for (let i = 0; i < 6; i++) {
        const a = i * Math.PI / 3;
        const x = Math.cos(a) * coreR * 0.62, y = Math.sin(a) * coreR * 0.62;
        i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    }
    ctx.closePath();
    ctx.strokeStyle = 'rgba(230,253,255,.85)'; ctx.lineWidth = 1.5;
    ctx.shadowColor = '#35e0ff'; ctx.shadowBlur = 12;
    ctx.stroke(); ctx.shadowBlur = 0;
    ctx.restore();

    requestAnimationFrame(drawReactor);
}
requestAnimationFrame(drawReactor);

// ══════════════ WAVEFORM ══════════════
const waveBox = $('wave');
const bars = [];
for (let i = 0; i < 44; i++) {
    const b = document.createElement('i');
    waveBox.appendChild(b); bars.push(b);
}
let wavePhase = 0;
setInterval(() => {
    wavePhase += 0.35;
    const active = state.mode === 'thinking' || state.busy;
    bars.forEach((b, i) => {
        const env = Math.sin((i / bars.length) * Math.PI);        // fade at edges
        const base = Math.sin(wavePhase + i * 0.55) * 0.5 + 0.5;
        const noise = active ? Math.random() : 0.28;
        const h = 4 + (base * 0.6 + noise * 0.7) * env * (active ? 40 : 16);
        b.style.height = `${h}px`;
        b.style.opacity = active ? 1 : 0.45;
    });
}, 110);

// ══════════════ TELEMETRY ══════════════
function setGauge(key, pct) {
    if (pct === null || pct === undefined) return;
    const box = document.querySelector(`.gauge[data-key="${key}"]`);
    box.querySelector('.fill').style.width = `${Math.max(0, Math.min(100, pct))}%`;
    box.classList.toggle('hot', pct >= 80 && pct < 92);
    box.classList.toggle('crit', pct >= 92);
}

async function loadTelemetry() {
    try {
        const t = await (await fetch(`${API}/telemetry`)).json();
        $('tCpu').textContent   = `${t.cpu}%`;
        $('tRam').textContent   = `${t.ram}%`;
        $('tDisk').textContent  = `${t.disk}%`;
        setGauge('cpu', t.cpu); setGauge('ram', t.ram); setGauge('disk', t.disk);

        if (t.battery === null) {
            $('lblBat').textContent = 'BATTERY — DESKTOP';
            $('tBat').textContent = 'N/A';
            $('bBat').style.width = '0%';
        } else {
            $('lblBat').textContent = t.charging ? 'BATTERY ⚡ CHARGING' : 'BATTERY';
            $('tBat').textContent = `${t.battery}%`;
            setGauge('bat', t.battery);
        }
        $('tUptime').textContent = t.uptime;
        $('tNet').textContent    = t.online ? 'ONLINE' : 'OFFLINE';
        $('tRem').textContent    = t.reminders;
    } catch (e) {}
}

async function loadStatsLite() {
    try {
        const d = await (await fetch(`${API}/stats`)).json();
        $('tMemories').textContent = d.memories;
        $('tVersion').textContent  = d.version;
        $('tDl').textContent       = d.downloads;
        $('chipTools').textContent = `${d.tools} TOOLS`;
    } catch (e) {}
}

async function ping() {
    try {
        const d = await (await fetch(`${API}/ping`)).json();
        const chip = $('chipOnline');
        chip.textContent = '◉ ONLINE';
        chip.className = 'chip ok';
        $('chipModel').textContent = '◈ ' + (d.model || 'unknown').replace('openai/', '');
    } catch (e) {
        const chip = $('chipOnline');
        chip.textContent = '◌ OFFLINE';
        chip.className = 'chip alert';
    }
}

ping(); loadTelemetry(); loadStatsLite();
setInterval(ping, 8000);
setInterval(loadTelemetry, 3000);
setInterval(loadStatsLite, 20000);

// ══════════════ ALERTS ══════════════
async function pollAlerts() {
    try {
        const d = await (await fetch(`${API}/alerts?since=${state.lastAlertId}`)).json();
        (d.alerts || []).forEach(a => {
            state.lastAlertId = Math.max(state.lastAlertId, a.id);
            toast(a.kind === 'reminder' ? 'REMINDER' : 'SYSTEM ALERT', a.text, true);
            feedLine(`⚠ ${escapeHtml(a.text)}`, 'warn');
            setMode('alert', 'PROACTIVE ALERT');
            state.modeUntil = Date.now() + 3000;
        });
    } catch (e) {}
}
pollAlerts();
setInterval(pollAlerts, 5000);
setInterval(() => {
    if (state.mode === 'alert' && Date.now() > state.modeUntil) setMode('idle');
}, 1000);

// ══════════════ CHAT ══════════════
function bubble(kind, who, html) {
    const chat = $('chat');
    const el = document.createElement('div');
    el.className = `msg ${kind}`;
    el.innerHTML = `<div class="who">${who}</div><div class="body">${html}</div>`;
    chat.appendChild(el);
    chat.scrollTop = chat.scrollHeight;
    return el;
}

function stepLine(text, cls) {
    const chat = $('chat');
    const el = document.createElement('div');
    el.className = `step ${cls || ''}`;
    el.textContent = text;
    chat.appendChild(el);
    chat.scrollTop = chat.scrollHeight;
    return el;
}

function renderSteps(steps) {
    (steps || []).forEach(s => {
        if (s.type === 'tool') {
            const args = JSON.stringify(s.args || {});
            stepLine(`⌁ ${s.name}(${clip(args, 64)})`, '');
            feedLine(`⌁ <b>${escapeHtml(s.name)}</b> ${escapeHtml(clip(args, 54))}`, 'tool');
        } else if (s.type === 'result') {
            stepLine(`✓ ${clip(s.result, 110)}`, 'ok');
        }
    });
}

const RS = {
    async send(text) {
        text = (text !== undefined ? text : $('cmd').value).trim();
        if (!text || state.busy) return;

        state.lastInput = text;
        $('cmd').value = '';
        bubble('user', 'YOU', md(text));
        feedLine(`▸ <b>${escapeHtml(clip(text, 60))}</b>`, 'dim');

        state.busy = true;
        setMode('thinking');

        const chat = $('chat');
        const typ = document.createElement('div');
        typ.className = 'msg rs typing';
        typ.innerHTML = '<div class="who">RS</div><div class="body"><span class="dots"><i></i><i></i><i></i></span></div>';
        chat.appendChild(typ); chat.scrollTop = chat.scrollHeight;

        try {
            const res  = await fetch(`${API}/chat`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    message: text,
                    source: state.muted ? 'silent' : 'hud',
                    preset: state.preset,
                })
            });
            const data = await res.json();
            typ.remove();

            renderSteps(data.steps);
            state.lastResponse = data.response || '';
            bubble('rs', `RS · ${data.type || 'agent'}`, md(state.lastResponse));
            feedLine(`◂ <b>RS</b> responded`, 'ok');

        } catch (e) {
            typ.remove();
            bubble('rs', 'RS', 'Connection error — is the Python server running, sir?');
            feedLine('◂ connection error', 'warn');
        }

        state.busy = false;
        if (state.mode !== 'alert') setMode('idle');
    },

    mic() {
        const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!SR) {
            toast('VOICE', 'Speech recognition needs Chrome/Edge.', true);
            return;
        }
        const btn = $('micBtn');
        if (btn.classList.contains('live')) { btn._rec && btn._rec.stop(); return; }

        const rec = new SR();
        btn._rec = rec;
        rec.lang = 'en-US'; rec.interimResults = false; rec.maxAlternatives = 1;
        rec.onstart = () => { btn.classList.add('live'); setMode('listening'); };
        rec.onresult = (e) => {
            const said = e.results[0][0].transcript;
            $('cmd').value = said;
            RS.send(said);
        };
        rec.onerror = (e) => toast('MIC', `Recognition error: ${e.error}`, true);
        rec.onend = () => {
            btn.classList.remove('live');
            if (state.mode === 'listening') setMode('idle');
        };
        rec.start();
    },
};
window.RS = RS;

// quick-command chips
document.querySelectorAll('#quick button').forEach(b => {
    b.addEventListener('click', () => RS.send(b.dataset.cmd));
});

// ══════════════ HEADER BUTTONS ══════════════
$('btnMute').addEventListener('click', () => {
    state.muted = !state.muted;
    $('btnMute').textContent = state.muted ? '🔇 MUTED' : '🔊 VOICE';
    $('btnMute').classList.toggle('off', state.muted);
});

$('btnWake').addEventListener('click', async () => {
    try {
        const method = state.wake ? 'DELETE' : 'POST';
        const r = await fetch(`${API}/wake`, { method });
        const d = await r.json();
        state.wake = !!d.active;
        $('btnWake').textContent = state.wake ? '🎙 WAKE ON' : '🎙 WAKE';
        $('btnWake').classList.toggle('ok', state.wake);
        feedLine(state.wake ? 'always-on wake word <b>armed</b>'
                            : 'wake word disarmed', state.wake ? 'ok' : 'dim');
    } catch (e) {
        toast('WAKE', 'Could not reach the server.', true);
    }
});

$('btnClose').addEventListener('click', () => {
    if (window.pywebview && window.pywebview.api) window.pywebview.api.close();
    else window.close();
});

// ══════════════ LAB — presets · skills · learning · system ══════════════
const LAB = {
    // ── agent presets (header selector) ──
    async presets() {
        try {
            const d = await (await fetch(`${API}/agents`)).json();
            const sel = $('presetSel');
            const keep = state.preset;
            sel.innerHTML = '';
            (d.agents || []).forEach(a => {
                const o = document.createElement('option');
                o.value = a.name;
                o.textContent = `AGENT: ${String(a.name).toUpperCase()}`;
                o.title = a.description || '';
                sel.appendChild(o);
            });
            const names = (d.agents || []).map(a => a.name);
            sel.value = names.includes(keep) ? keep : (d.active || 'chat');
            state.preset = sel.value;

            sel.onchange = () => {
                state.preset = sel.value;
                const desc = sel.options[sel.selectedIndex].title || '';
                feedLine(`agent preset → <b>${escapeHtml(state.preset)}</b>`, 'tool');
                toast('PRESET ACTIVE',
                      `${state.preset.toUpperCase()} — ${clip(desc, 74)}`);
            };
        } catch (e) {
            console.warn('agents load failed', e);
        }
    },

    // ── drawer plumbing ──
    open()  { $('drawer').hidden = false; },
    close() { $('drawer').hidden = true; },

    tab(name) {
        document.querySelectorAll('.tab').forEach(t =>
            t.classList.toggle('on', t.dataset.tab === name));
        ['skills', 'learn', 'system'].forEach(p => {
            $('page-' + p).hidden = (p !== name);
        });
        if (name === 'skills') LAB.skills();
        if (name === 'learn')  LAB.traces(false);
        if (name === 'system') LAB.doctor();
    },

    // ── skills marketplace ──
    async skills() {
        const box = $('skillList');
        try {
            const d = await (await fetch(`${API}/skills`)).json();
            LAB.renderSkills(d);
        } catch (e) {
            box.innerHTML = '<div class="feed-line warn">// could not reach the server</div>';
        }
    },

    renderSkills(d) {
        const box = $('skillList');
        box.innerHTML = '';
        const list = d.installed || [];

        list.forEach(s => {
            const div = document.createElement('div');
            div.className = 'item ' + (s.error ? 'err' : 'ok');
            div.innerHTML =
                `<div class="body"><b>${escapeHtml(s.name)}</b>` +
                `<span class="meta"> · ${escapeHtml(s.source || 'local')}</span><br>` +
                `<span class="meta">${escapeHtml(s.description || 'no description')}</span><br>` +
                `<span class="tools">${escapeHtml((s.tools || []).join(', ') || 'no tools')}</span></div>`;
            if (!s.error) {
                const btn = document.createElement('button');
                btn.className = 'mini';
                btn.textContent = 'REMOVE';
                btn.onclick = () => LAB.skillAction('uninstall', s.name);
                div.appendChild(btn);
            }
            box.appendChild(div);
        });

        if (!list.length) {
            box.innerHTML = '<div class="feed-line dim">// no skills installed yet</div>';
        }
        $('skillCount').textContent =
            `${list.length} skill(s) installed · ${d.tool_count || 0} brain tools registered` +
            ` · catalog: ${(d.catalog || []).length} known source(s)`;
        if (d.tool_count) $('chipTools').textContent = `${d.tool_count} TOOLS`;
    },

    async skillAction(action, source) {
        try {
            const r = await fetch(`${API}/skills`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ action, source }),
            });
            const d = await r.json();
            const ok = !!d.ok;
            toast(action.toUpperCase(), clip(d.message || (ok ? 'done' : 'failed'), 120), !ok);
            feedLine(`skill ${escapeHtml(action)} <b>${escapeHtml(source)}</b> ${ok ? 'ok' : 'failed'}`,
                     ok ? 'ok' : 'warn');
            if (d.tool_count) $('chipTools').textContent = `${d.tool_count} TOOLS`;
        } catch (e) {
            toast('SKILLS', 'Request failed — is the server up?', true);
        }
        LAB.skills();
    },

    // ── learning loop (traces) ──
    async traces(learn) {
        const box = $('traceSummary');
        box.innerHTML = '<div class="feed-line dim">// reading traces…</div>';
        try {
            const url = `${API}/traces` + (learn ? '?learn=1' : '');
            const d = await (await fetch(url)).json();
            LAB.renderTraces(d);
        } catch (e) {
            box.innerHTML = '<div class="feed-line warn">// could not reach the server</div>';
        }
    },

    renderTraces(d) {
        const box = $('traceSummary');
        const notes = $('traceNotes');
        box.innerHTML = '';

        if (!d.runs) {
            box.innerHTML = `<div class="feed-line dim">// ${escapeHtml(d.note || 'no traces yet')}</div>`;
        } else {
            const rows = [
                ['RUNS', `${d.runs} · ${d.success_pct}% ok · ${d.local_pct}% local`],
                ['LATENCY', `avg ${(d.avg_latency_ms / 1000).toFixed(1)}s · p95 ${(d.p95_latency_ms / 1000).toFixed(1)}s`],
                ['TOKENS', `${d.total_tokens} total · ${d.avg_tokens} avg/run`],
                ['COST', `$${d.total_cost_usd}`],
                ['ENGINES', Object.entries(d.by_engine || {})
                    .map(([k, v]) => `${k}:${v.runs}`).join('  ')],
                ['PRESETS', Object.entries(d.by_preset || {})
                    .map(([k, v]) => `${k}:${v}`).join('  ')],
                ['TOOLS', Object.entries(d.tools || {}).slice(0, 6)
                    .map(([k, v]) => `${k}(${v.calls})`).join(', ') || '—'],
                ['SUMMARY', d.summary || '—'],
            ];
            rows.forEach(([label, value]) => {
                const div = document.createElement('div');
                div.className = 'item';
                div.innerHTML = `<div class="body"><b>${escapeHtml(label)}</b><br>` +
                                `<span class="meta">${escapeHtml(String(value))}</span></div>`;
                box.appendChild(div);
            });
        }

        notes.innerHTML = '';
        const list = Array.isArray(d.notes) ? d.notes : [];
        if (!list.length) {
            notes.innerHTML = '<div class="feed-line dim">// nothing learned yet</div>';
        } else {
            list.forEach(n => {
                const div = document.createElement('div');
                div.className = 'item ok';
                div.innerHTML = `<div class="body"><span class="meta">${escapeHtml(String(n))}</span></div>`;
                notes.appendChild(div);
            });
        }
    },

    // ── system doctor ──
    async doctor() {
        const box = $('doctorBox');
        try {
            const d = await (await fetch(`${API}/doctor`)).json();
            LAB.renderDoctor(d);
        } catch (e) {
            box.innerHTML = '<div class="feed-line warn">// could not reach the server</div>';
        }
    },

    renderDoctor(d) {
        const box = $('doctorBox');
        box.innerHTML = '';

        const add = (label, value, cls) => {
            const div = document.createElement('div');
            div.className = 'item' + (cls ? ' ' + cls : '');
            div.innerHTML = `<div class="body"><b>${escapeHtml(label)}</b><br>` +
                            `<span class="meta">${escapeHtml(String(value))}</span></div>`;
            box.appendChild(div);
        };

        add('ENGINE', `${d.policy || '?'}  ·  ${d.model || 'unknown model'}`, 'ok');
        if (d.model) {
            $('chipModel').textContent = `◈ ${d.model}`;
            $('chipModel').title = `engine policy: ${d.policy || '?'}`;
        }

        Object.entries(d).forEach(([k, v]) => {
            if (k === 'policy' || k === 'model') return;
            const text = (v !== null && typeof v === 'object')
                ? JSON.stringify(v) : String(v);
            add(k.toUpperCase(), clip(text, 420));
        });
    },

    // ── actions ──
    async digest() {
        const b = $('btnDigest');
        b.disabled = true;
        toast('DIGEST', 'Building your briefing…');
        try {
            const r = await fetch(`${API}/digest`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ speak: false }),
            });
            const d = await r.json();
            if (d.error) {
                toast('DIGEST', d.error, true);
                feedLine('digest failed', 'warn');
            } else {
                toast('DIGEST', clip(d.spoken || d.text || 'done', 150));
                feedLine('morning digest <b>built</b>', 'ok');
                bubble('rs', 'DIGEST', md(d.text || d.spoken || ''));
            }
        } catch (e) {
            toast('DIGEST', 'Request failed.', true);
        }
        b.disabled = false;
    },

    async monitor() {
        const b = $('btnMonitor');
        b.disabled = true;
        try {
            const st = await (await fetch(`${API}/monitor`)).json();
            const action = st.running ? 'stop' : 'start';
            const r = await fetch(`${API}/monitor`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ action }),
            });
            const d = await r.json();
            toast('MONITOR', clip(d.message || action, 120));
            feedLine(`monitor agent <b>${escapeHtml(action)}</b>`, 'ok');
            LAB.renderMonitor(d.status || {});
        } catch (e) {
            toast('MONITOR', 'Request failed.', true);
        }
        b.disabled = false;
        LAB.doctor();
    },

    renderMonitor(s) {
        $('btnMonitor').textContent = s.running ? '◼ STOP MONITOR' : '◉ START MONITOR';
        $('btnMonitor').classList.toggle('danger', !!s.running);
    },
};
window.LAB = LAB;

// drawer wiring
$('btnLab').addEventListener('click', () => { LAB.open(); LAB.tab('skills'); });
$('drawerClose').addEventListener('click', () => LAB.close());
$('drawer').addEventListener('click', e => {
    if (e.target === $('drawer')) LAB.close();
});
document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !$('drawer').hidden) LAB.close();
});
document.querySelectorAll('.tab').forEach(t => {
    t.addEventListener('click', () => LAB.tab(t.dataset.tab));
});

$('skillInstall').addEventListener('click', () => {
    const src = $('skillSrc').value.trim();
    if (!src) { toast('SKILLS', 'Paste a github:owner/repo, URL or folder first.', true); return; }
    LAB.skillAction('install', src);
    $('skillSrc').value = '';
});
$('skillSync').addEventListener('click', () => LAB.skillAction('sync', ''));
$('btnLearn').addEventListener('click', () => LAB.traces(true));
$('btnTraces').addEventListener('click', () => LAB.traces(false));
$('btnDoctor').addEventListener('click', () => LAB.doctor());
$('btnDigest').addEventListener('click', () => LAB.digest());
$('btnMonitor').addEventListener('click', () => LAB.monitor());

// ══════════════ START ══════════════
bootSequence();
LAB.presets();
LAB.doctor();   // fills the MODEL chip and warms the SYSTEM tab
