// Powder & Lawine – Frontend ohne Build-Schritt. Liest nur die vom Daten-Job erzeugten JSONs.
// Aufbau: Übersicht (schnell erfassbar) -> Gebietsseite (Kurzfassung oben, Details aufklappbar).

const app = document.getElementById('app');
const banner = document.getElementById('banner');
const standEl = document.getElementById('stand');

const STUFE_NAME = { 1: 'gering', 2: 'mäßig', 3: 'erheblich', 4: 'groß', 5: 'sehr groß' };
const PROBLEM = {
  new_snow: 'Neuschnee', wind_slab: 'Triebschnee', persistent_weak_layers: 'Altschnee', wet_snow: 'Nassschnee',
  gliding_snow: 'Gleitschnee', cornices: 'Wechten', no_distinct_avalanche_problem: 'Kein ausgeprägtes Lawinenproblem',
  favourable_situation: 'Günstige Situation',
};
const PROBLEM_KURZ = {
  new_snow: 'Frischer Schnee ist noch nicht mit der Schneedecke verbunden.',
  wind_slab: 'Vom Wind verfrachteter Schnee bildet störanfällige Schneebretter.',
  persistent_weak_layers: 'Schwache Schicht tief in der Schneedecke – schwer zu erkennen, Lawinen können groß werden.',
  wet_snow: 'Durchfeuchtung schwächt die Schneedecke, vor allem im Tagesverlauf.',
  gliding_snow: 'Die ganze Schneedecke gleitet auf glattem Untergrund – Gleitschneerisse meiden.',
  cornices: 'Wechten an Graten können abbrechen.',
};
const STABIL = { good: 'gut', fair: 'mittel', poor: 'schwach', very_poor: 'sehr schwach' };
const HAEUFIG = { none: 'keine', few: 'einzelne', some: 'einige', many: 'viele' };
const GROESSE = { 1: 'klein', 2: 'mittel', 3: 'groß', 4: 'sehr groß', 5: 'extrem groß' };
const ASPEKTE = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
const ASP_DE = { N: 'N', NE: 'NO', E: 'O', SE: 'SO', S: 'S', SW: 'SW', W: 'W', NW: 'NW' };
const TENDENZ = { decreasing: 'abnehmend', steady: 'gleichbleibend', increasing: 'zunehmend' };
const AMPEL = { gruen: 'Powder-Tag', gelb: 'Mittel', weiss: 'Wenig Neuschnee', grau: 'Keine Messung' };

const TZ = 'Europe/Vienna';
const fmtZeit = new Intl.DateTimeFormat('de-AT', { timeZone: TZ, weekday: 'short', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
const fmtUhr = new Intl.DateTimeFormat('de-AT', { timeZone: TZ, hour: '2-digit', minute: '2-digit' });
const fmtTag = new Intl.DateTimeFormat('de-AT', { timeZone: TZ, day: '2-digit', month: '2-digit' });
const fmtWochentag = new Intl.DateTimeFormat('de-AT', { timeZone: TZ, weekday: 'long', day: 'numeric', month: 'long' });
const fmtDatum = new Intl.DateTimeFormat('de-AT', { day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'UTC' });

let uebersicht = null;
let sortBy = localStorage.getItem('sort2') || 'schnee';
const ZEITRAEUME = ['1', '6', '12', '24', '48'];
const favoriten = new Set((() => { try { return JSON.parse(localStorage.getItem('favoriten') || '[]'); } catch { return []; } })());
function favUmschalten(id) {
  if (favoriten.has(id)) favoriten.delete(id); else favoriten.add(id);
  localStorage.setItem('favoriten', JSON.stringify([...favoriten]));
}
const START_ZR = ['6', '12', '24'];
let startZr = START_ZR.includes(localStorage.getItem('startzr')) ? localStorage.getItem('startzr') : '12';
const startZuwachs = (g) => g[`zuwachs_${startZr}h`];
let zeitraum = ZEITRAEUME.includes(localStorage.getItem('zeitraum')) ? localStorage.getItem('zeitraum') : '24';

// ---------- Hilfen ----------
function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function zeit(iso) {
  if (!iso) return 'keine Daten';
  if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) return fmtDatum.format(new Date(iso + 'T00:00:00Z'));
  const d = new Date(iso);
  return fmtTag.format(new Date()) === fmtTag.format(d) ? `heute ${fmtUhr.format(d)}` : fmtZeit.format(d);
}
function alterMin(iso) { return iso ? (Date.now() - new Date(iso).getTime()) / 60000 : Infinity; }
function vorMin(iso) {
  const m = Math.round(alterMin(iso));
  if (!isFinite(m)) return 'unbekannt';
  if (m < 2) return 'gerade eben';
  if (m < 60) return `vor ${m} min`;
  if (m < 60 * 24) return `vor ${Math.round(m / 60)} h`;
  return zeit(iso);
}
const einst = () => uebersicht?.einstellungen || {};
const maxAlter = () => einst().aktualitaet?.station_max_alter_min ?? 60;
const rauschen = () => einst().neuschnee?.rauschen_cm ?? 2;
const veraltet = (iso) => alterMin(iso) > maxAlter();
const schwelle = (k, d) => einst().powder_ampel?.[k] ?? d;

function hoehe(h, wg) {
  if (h == null) return '';
  if (h === 'treeline') return wg ? `Waldgrenze (≈ ${wg} m)` : 'Waldgrenze';
  return `${h} m`;
}
function num(v, digits = 0) {
  return v == null ? null : Number(v).toLocaleString('de-AT', { maximumFractionDigits: digits, minimumFractionDigits: digits });
}
// Zuwachs als ganze Zahl für die Anzeige (Messrauschen -> 0)
function cm(z) {
  if (!z || z.wert_cm == null) return null;
  if (z.status === 'rauschen') return 0;
  return Math.round(z.wert_cm);
}
function cmText(v) { return v == null ? '–' : v > 0 ? `+${v}` : `${v}`; }
function richtung(grad) { return grad == null ? '' : ['N', 'NO', 'O', 'SO', 'S', 'SW', 'W', 'NW'][Math.round(grad / 45) % 8]; }
function windPfeil(grad) {
  return grad == null ? '' : `<span class="arrow" style="transform:rotate(${grad}deg)" aria-hidden="true">↓</span>`;
}
function lvl(stufe) {
  if (!stufe) return '<span class="lvl none" title="keine Daten">–</span>';
  return `<span class="lvl l${stufe}" title="Gefahrenstufe ${stufe} – ${STUFE_NAME[stufe]}">${stufe}</span>`;
}
// Zweigeteiltes Stufen-Symbol: oben = oberhalb der Höhengrenze, unten = darunter
function lvlSplit(l) {
  if (!l || l.max == null) return '<div class="lsplit none" title="kein Lagebericht">–</div>';
  if (l.oben == null || l.unten == null || l.oben === l.unten) return `<div class="lsplit one l${l.max}" title="Stufe ${l.max} – ${STUFE_NAME[l.max]}">${l.max}</div>`;
  return `<div class="lsplit" title="oben ${l.oben} – ${STUFE_NAME[l.oben]}, unten ${l.unten} – ${STUFE_NAME[l.unten]}">
    <span class="l${l.oben}">${l.oben}</span><span class="l${l.unten}">${l.unten}</span></div>`;
}
function ampelDot(a) { return a ? `<i class="dot a-${a.stufe}" aria-hidden="true"></i>` : ''; }
function ampelKurz(a) {
  if (!a) return '';
  let zusatz = '';
  if (a.stufe === 'gelb') {
    zusatz = [...a.gruende.filter((g) => g.ok === false && g.kriterium !== 'schnee' && g.kurz).map((g) => g.kurz),
      ...a.gruende.filter((g) => g.ok == null && g.kriterium !== 'schnee').map((g) => (g.kriterium === 'wind' ? 'Wind unbekannt' : 'Temperatur unbekannt'))].join(', ');
  }
  if (a.stufe === 'grau') zusatz = 'keine Schneestation';
  return `${ampelDot(a)}${AMPEL[a.stufe] || ''}${zusatz ? ` <span class="muted">· ${esc(zusatz)}</span>` : ''}`;
}
function snowKlasse(v) {
  if (v == null) return 'nodata';
  if (v >= schwelle('gruen_zuwachs_24h_cm', 20)) return 'viel';
  if (v >= schwelle('gelb_zuwachs_24h_cm', 10)) return 'mittel';
  return '';
}

async function getJSON(url) {
  const r = await fetch(url, { cache: 'no-cache' });
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return r.json();
}
function setBanner(msgs) { banner.innerHTML = msgs.map((m) => `<div class="banner">${m}</div>`).join(''); }
function globaleWarnungen(generatedAt) {
  const msgs = [];
  if (!navigator.onLine) msgs.push('Offline – du siehst die zuletzt geladenen Daten.');
  const maxSeite = einst().aktualitaet?.seite_max_alter_min ?? 60;
  if (alterMin(generatedAt) > maxSeite) msgs.push(`Daten zuletzt aktualisiert ${zeit(generatedAt)} – älter als ${maxSeite} min.`);
  return msgs;
}
function setStand(iso) {
  if (!standEl) return;
  standEl.textContent = iso ? `Stand ${vorMin(iso)}` : '';
  standEl.classList.toggle('alt', alterMin(iso) > (einst().aktualitaet?.seite_max_alter_min ?? 60));
}

// ---------- Übersicht ----------
function sortWert(g) {
  if (sortBy === 'gefahr') return (g.lawine?.max ?? -1) * 1000 + (cm(startZuwachs(g)) ?? -1);
  return cm(startZuwachs(g)) ?? -Infinity;
}
function zeile(g) {
  const z = startZuwachs(g);
  const v = cm(z);
  const abg = g.lawine && (g.lawine.abgelaufen || alterMin(g.lawine.gueltig_bis) > 0);
  const meta = [
    g.hs_berg ? `Schneehöhe ${num(g.hs_berg.hs_cm)} cm auf ${g.hs_berg.seehoehe_m} m` : null,
  ].filter(Boolean).join(' · ');
  const p24 = g.prognose?.zeitraeume?.['24'];
  const prog = p24 && p24.p50_mm >= 1 ? `<div class="row-prog">❄ Modell: ${num(p24.p50_mm, 0)} mm Schneefall in 24 h erwartet</div>` : '';
  return `<a class="row" href="#/gebiet/${encodeURIComponent(g.id)}">
    ${lvlSplit(g.lawine)}
    <div class="row-main">
      <div class="row-title">${esc(g.name)}</div>
      <div class="row-sub">${ampelKurz(g.ampel)}${abg ? ' <span class="pill warnpill">Bericht abgelaufen</span>' : ''}</div>
      ${meta ? `<div class="row-meta">${meta}</div>` : ''}
      ${prog}
    </div>
    <div class="row-snow ${snowKlasse(v)}">
      <div class="snow-num">${v == null ? '–' : cmText(v)}${v == null ? '' : '<small>cm</small>'}</div>
      <div class="snow-lbl">${v == null ? 'keine Daten' : z.nachbar ? `Nachbarst. · ${startZr} h` : `${startZr} h`}</div>
    </div>
    <span class="chev" aria-hidden="true">›</span>
  </a>`;
}
function renderUebersicht() {
  const list = [...uebersicht.gebiete];
  if (sortBy === 'name') list.sort((a, b) => a.name.localeCompare(b.name, 'de'));
  else list.sort((a, b) => sortWert(b) - sortWert(a));
  const seg = (k, t) => `<button data-sort="${k}" class="${sortBy === k ? 'on' : ''}" aria-pressed="${sortBy === k}">${t}</button>`;
  app.innerHTML = `
    <div class="page-head"><h1>Skigebiete</h1><p class="muted">${esc(fmtWochentag.format(new Date()))}</p></div>
    <div class="ctrl-row">
      <div class="seg" role="group" aria-label="Sortieren">${seg('schnee', 'Neuschnee')}${seg('gefahr', 'Lawinengefahr')}${seg('name', 'A–Z')}</div>
      <div class="seg zr" role="group" aria-label="Neuschnee-Zeitraum">${START_ZR.map((k) => `<button data-startzr="${k}" class="${startZr === k ? 'on' : ''}" aria-pressed="${startZr === k}">${k} h</button>`).join('')}</div>
    </div>
    ${(() => {
      const fav = list.filter((g) => favoriten.has(g.id)), rest = list.filter((g) => !favoriten.has(g.id));
      if (!fav.length) return `<div class="list">${list.map(zeile).join('')}</div><p class="fine">Tipp: Mit ☆ auf der Seite eines Skigebiets setzt du es als Favorit hier ganz nach oben.</p>`;
      return `<h2 class="list-h">★ Favoriten</h2><div class="list">${fav.map(zeile).join('')}</div>
        ${rest.length ? `<h2 class="list-h">Weitere Skigebiete</h2><div class="list">${rest.map(zeile).join('')}</div>` : ''}`;
    })()}
    <div class="legend-line">
      <span><span class="lsplit mini"><span class="l3">3</span><span class="l2">2</span></span> Lawinengefahr oben / unten</span>
      <span><b>+15</b> cm Neuschnee in ${startZr} h</span>
      <a href="#/info">Wie lese ich das?</a>
    </div>
    <p class="fine">Neuschnee = Zunahme der automatisch gemessenen Schneehöhe an der Station mit dem meisten Zuwachs im Gebiet – kein amtlich gemessener Neuschnee.</p>`;
  app.querySelectorAll('[data-sort]').forEach((b) => b.addEventListener('click', () => {
    sortBy = b.dataset.sort; localStorage.setItem('sort2', sortBy); renderUebersicht();
  }));
  app.querySelectorAll('[data-startzr]').forEach((b) => b.addEventListener('click', () => {
    startZr = b.dataset.startzr; localStorage.setItem('startzr', startZr); renderUebersicht();
  }));
  setBanner(globaleWarnungen(uebersicht.generated_at));
  setStand(uebersicht.generated_at);
}

// ---------- Gebietsseite: Kacheln ----------
function berg(oben, unten) {
  const c = (s) => `var(--l${s || 0})`;
  const inner = oben === unten
    ? `<polygon points="8,76 60,6 112,76" fill="${c(oben)}"/>`
    : `<polygon points="34,41 60,6 86,41" fill="${c(oben)}"/><polygon points="8,76 34,41 86,41 112,76" fill="${c(unten)}"/>
       <line x1="20" y1="41" x2="100" y2="41" class="berg-linie"/>`;
  return `<svg class="berg" viewBox="0 0 120 80" aria-hidden="true">${inner}<polygon points="8,76 60,6 112,76" fill="none" class="berg-rand"/></svg>`;
}
function lawineGesamt(lawine) {
  const lw = lawine.filter((l) => !l.fehlt && l.gefahr);
  if (!lw.length) return null;
  const mx = (f) => Math.max(...lw.map((l) => f(l.gefahr) ?? 0)) || null;
  const gr = lw.map((l) => (Array.isArray(l.gefahr.grenze) ? l.gefahr.grenze[0] : l.gefahr.grenze)).find(Boolean) || null;
  return { oben: mx((g) => g.oben), unten: mx((g) => g.unten), max: mx((g) => g.max), grenze: gr,
    gueltig_bis: lw.map((l) => l.gueltig_bis).sort()[0],
    abgelaufen: lw.some((l) => l.abgelaufen || alterMin(l.gueltig_bis) > 0),
    tageszeit: lw.some((l) => l.gefahr.tageszeit_unterschiedlich), mehrere: new Set(lw.map((l) => l.gefahr.max)).size > 1 };
}
function besterZuwachs(d, h) {
  const eigene = d.zusammenfassung.hat_eigene_schneestation;
  let b = null;
  for (const st of d.stationen) {
    if (st.rolle === 'nachbar' && eigene) continue;
    const x = cm(st.schnee?.zuwachs?.[h]);
    if (x != null && (b == null || x > b)) b = x;
  }
  return b;
}
function kachelSchnee(d) {
  const z = d.zusammenfassung.zuwachs_24h;
  const v = cm(z);
  return `<div class="tile">
    <div class="tile-lbl">Neuschnee 24 h</div>
    <div class="tile-big ${snowKlasse(v)}">${v == null ? '–' : cmText(v)}${v == null ? '' : '<small>cm</small>'}</div>
    <div class="tile-sub">${z ? `gemessen ${esc(z.station)}, ${z.seehoehe_m} m${z.nachbar ? ' · <b>Nachbarstation</b>' : ''}` : 'keine Messung im Gebiet'}</div>
    <div class="tile-row">${['1', '6', '12', '48'].map((h) => `<span><small>${h} h</small><b>${cmText(besterZuwachs(d, h))}</b></span>`).join('')}</div>
  </div>`;
}
function kachelLawine(d) {
  const g = lawineGesamt(d.lawine);
  if (!g) return '<div class="tile"><div class="tile-lbl">Lawinengefahr</div><div class="tile-big nodata">–</div><div class="tile-sub">kein Lagebericht gefunden</div></div>';
  const gr = hoehe(g.grenze, d.gebiet.waldgrenze_m);
  const zwei = g.oben !== g.unten;
  return `<div class="tile">
    <div class="tile-lbl">Lawinengefahr</div>
    <div class="lw-flex">${berg(g.oben, g.unten)}
      <div class="lw-txt">${zwei
        ? `<div class="lw-line">${lvl(g.oben)} <b>${STUFE_NAME[g.oben]}</b></div><div class="lw-cap">über ${esc(gr)}</div>
           <div class="lw-line">${lvl(g.unten)} ${STUFE_NAME[g.unten]}</div><div class="lw-cap">darunter</div>`
        : `<div class="lw-line">${lvl(g.max)} <b>${STUFE_NAME[g.max]}</b></div><div class="lw-cap">alle Höhenlagen</div>`}
      </div></div>
    <div class="tile-sub">${g.abgelaufen ? '<b class="warntext">Bericht abgelaufen</b>' : `gültig bis ${zeit(g.gueltig_bis)}`}${g.tageszeit ? ' · im Tagesverlauf verschieden' : ''}${g.mehrere ? ' · höchste Stufe der Regionen' : ''}</div>
  </div>`;
}
function kachelAmpel(d) {
  const a = d.zusammenfassung.ampel;
  if (!a) return '';
  const icon = (ok) => (ok === true ? '<b class="ok">✓</b>' : ok === false ? '<b class="no">✗</b>' : '<b class="q">?</b>');
  return `<div class="tile">
    <div class="tile-lbl">Powder-Ampel</div>
    <div class="ampel-big">${ampelDot(a)} ${esc(AMPEL[a.stufe] || '?')}</div>
    <ul class="checks">${a.gruende.map((g) => `<li>${icon(g.ok)} ${esc(g.kurz || g.text.split(' – ')[0])}</li>`).join('')}</ul>
    <div class="tile-sub">Bewertet nur den Schnee, nie das Gelände. <a href="#/info">Regel</a></div>
  </div>`;
}

// ---------- Neuschnee nach Höhe ----------
function neuschneeNachHoehe(d) {
  const sts = d.stationen.filter((s) => s.schnee).sort((a, b) => (b.seehoehe_m ?? 0) - (a.seehoehe_m ?? 0));
  if (!sts.length) return '<p class="muted">Keine Station mit Schneehöhenmessung.</p>';
  const werte = sts.map((s) => cm(s.schnee.zuwachs?.[zeitraum]));
  const max = Math.max(10, ...werte.filter((v) => v != null));
  const seg = (k) => `<button data-zr="${k}" class="${zeitraum === k ? 'on' : ''}" aria-pressed="${zeitraum === k}">${k} h</button>`;
  return `<div class="seg small" role="group" aria-label="Zeitraum">${ZEITRAEUME.map(seg).join('')}</div>
    <div class="hbars">${sts.map((s, i) => {
      const v = werte[i];
      const pct = v == null ? 0 : (Math.max(v, 0) / max) * 100;
      const tags = [s.rolle === 'nachbar' ? '<span class="pill warnpill">Nachbarstation</span>' : '',
        veraltet(s.schnee.measured_at) ? `<span class="pill warnpill" title="Messung älter als ${maxAlter()} min">Messung alt</span>` : ''].join('');
      return `<div class="hbar ${s.rolle === 'nachbar' ? 'nb' : ''}">
        <div class="hbar-alt">${s.seehoehe_m ?? '?'}<small> m</small></div>
        <div class="hbar-body">
          <div class="hbar-name">${esc(s.name)} ${tags}</div>
          <div class="hbar-track"><div class="hbar-fill ${snowKlasse(v)}" style="width:${pct.toFixed(1)}%"></div></div>
        </div>
        <div class="hbar-val">${v == null ? '<span class="nd">keine Daten</span>' : `<b>${cmText(v)}</b> cm`}<small>${s.schnee.hs_cm != null ? `${num(s.schnee.hs_cm)} cm gesamt` : ''}</small></div>
      </div>`;
    }).join('')}</div>
    <p class="fine">Zunahme der gemessenen Schneehöhe in ${zeitraum} h, Stationen nach Höhe sortiert. Setzung und Wind beeinflussen den Wert; unter ${rauschen()} cm wird 0 gezeigt. <a href="#/info">Mehr dazu</a></p>`;
}

// ---------- Lawinenlage ----------
function rose(aspects) {
  const set = new Set(aspects || []);
  const c = 50, r = 38;
  const pt = (deg, rad) => [c + rad * Math.sin((deg * Math.PI) / 180), c - rad * Math.cos((deg * Math.PI) / 180)];
  const sectors = ASPEKTE.map((a, i) => {
    const d = i * 45;
    const [x1, y1] = pt(d - 22.5, r); const [x2, y2] = pt(d + 22.5, r);
    return `<path d="M${c},${c} L${x1.toFixed(1)},${y1.toFixed(1)} A${r},${r} 0 0 1 ${x2.toFixed(1)},${y2.toFixed(1)} Z" class="${set.has(a) ? 'on' : ''}"/>`;
  }).join('');
  const [nx, ny] = pt(0, r + 8);
  const txt = aspects?.length ? `Betroffene Hangrichtungen: ${aspects.map((a) => ASP_DE[a] || a).join(', ')}` : 'keine Hangrichtungen angegeben';
  return `<svg class="rose" viewBox="0 0 100 100" role="img" aria-label="${esc(txt)}"><title>${esc(txt)}</title>${sectors}<text x="${nx}" y="${ny + 4}">N</text></svg>`;
}
function hoehenText(unten, oben, wg) {
  if (unten && oben) return `zwischen ${hoehe(unten, wg)} und ${hoehe(oben, wg)}`;
  if (unten) return `oberhalb ${hoehe(unten, wg)}`;
  if (oben) return `unterhalb ${hoehe(oben, wg)}`;
  return 'alle Höhenlagen';
}
function problemKarte(p, wg) {
  const extra = [
    p.zeitraum === 'earlier' ? 'vormittags' : p.zeitraum === 'later' ? 'nachmittags' : null,
    p.groesse ? `Lawinen ${GROESSE[p.groesse] || p.groesse}` : null,
    p.haeufigkeit ? `${HAEUFIG[p.haeufigkeit] || p.haeufigkeit} Gefahrenstellen` : null,
    p.stabilitaet ? `Schneedecke ${STABIL[p.stabilitaet] || p.stabilitaet}` : null,
  ].filter(Boolean);
  return `<div class="prob">
    ${p.expositionen?.length ? rose(p.expositionen) : ''}
    <div class="prob-body">
      <div class="prob-title">${esc(PROBLEM[p.typ] || p.typ)}</div>
      <div class="prob-where">${p.expositionen?.length ? `<b>${p.expositionen.map((a) => ASP_DE[a] || a).join(', ')}</b> · ` : ''}${esc(hoehenText(p.hoehe_unten, p.hoehe_oben, wg))}</div>
      ${PROBLEM_KURZ[p.typ] ? `<div class="prob-why">${PROBLEM_KURZ[p.typ]}</div>` : ''}
      ${extra.length ? `<div class="prob-extra">${esc(extra.join(' · '))}</div>` : ''}
    </div></div>`;
}
function gruppiereBerichte(lawine) {
  const out = [];
  for (const l of lawine) {
    const g = !l.fehlt && out.find((x) => !x.fehlt && x.bulletin_id && x.bulletin_id === l.bulletin_id && x.quelle === l.quelle);
    if (g) g.regionen.push({ id: l.region_id, name: l.region_name });
    else out.push({ ...l, regionen: [{ id: l.region_id, name: l.region_name }] });
  }
  return out;
}
function absatz(t) { return `<p>${esc(t).replace(/\n\n/g, '</p><p>').replace(/\n/g, '<br>')}</p>`; }
function berichtBlock(l, d, mehrere) {
  const wg = d.gebiet.waldgrenze_m;
  const titel = l.regionen.map((r) => esc(r.name || r.id)).join(', ');
  if (l.fehlt) return `<div class="card"><h3>${titel}</h3><p class="muted">Kein Lagebericht für diese Region gefunden.</p></div>`;
  const t = l.texte || {};
  const tend = (l.tendenz || []).filter((x) => x.text || x.typ);
  const g = l.gefahr;
  const gr = Array.isArray(g.grenze) ? g.grenze[0] : g.grenze;
  const stufenText = g.oben === g.unten || !gr ? `Stufe ${g.max}` : `Stufe ${g.oben} über ${hoehe(gr, wg)}, darunter ${g.unten}`;
  return `<div class="card">
    ${mehrere ? `<h3>${titel} <span class="muted small">· ${esc(stufenText)}</span></h3>` : ''}
    ${t.highlights ? `<p class="lead">${esc(t.highlights)}</p>` : ''}
    ${l.probleme?.length ? `<div class="probs">${l.probleme.map((p) => problemKarte(p, wg)).join('')}</div>` : '<p class="muted">Keine Lawinenprobleme angegeben.</p>'}
    <details class="more"><summary>Ganzen Lagebericht lesen</summary>
      ${t.lawinenaktivitaet ? `<h4>Gefahrenbeurteilung</h4>${t.lawinenaktivitaet_titel ? `<p><b>${esc(t.lawinenaktivitaet_titel)}</b></p>` : ''}${absatz(t.lawinenaktivitaet)}` : ''}
      ${t.schneedecke ? `<h4>Schneedecke</h4>${absatz(t.schneedecke)}` : ''}
      ${tend.length ? `<h4>Tendenz</h4>${tend.map((x) => `<p>${x.typ ? `<b>${TENDENZ[x.typ] || esc(x.typ)}</b>${x.text ? ': ' : ''}` : ''}${esc(x.text || '')}</p>`).join('')}` : ''}
      ${t.wetter ? `<h4>Wetter</h4>${absatz(t.wetter)}` : ''}
      <p class="fine">${esc(l.quelle)} · veröffentlicht ${zeit(l.veroeffentlicht)} · gültig ${zeit(l.gueltig_von)} bis ${zeit(l.gueltig_bis)}${l.ausserplanmaessig ? ' · außerplanmäßig' : ''} · ${l.regionen.map((r) => esc(r.id)).join(', ')}</p>
    </details>
  </div>`;
}
function triebschneeZeile(t) {
  if (!t) return '';
  const txt = t.status === 'ok'
    ? `Wind der letzten 24 h vor allem aus <b>${esc(t.aus)}</b> → frischer Triebschnee vermutlich an <b>${t.lee_bereich.map(esc).join(', ')}</b>-Hängen.`
    : esc(t.text);
  return `<div class="hint-line">${t.status === 'ok' ? `<span class="arrow big" style="transform:rotate(${t.grad}deg)" aria-hidden="true">↓</span>` : '<span class="hint-icon" aria-hidden="true">≈</span>'}
    <div><b>Triebschnee</b> <span class="pill">abgeleitet</span><br>${txt}
    <div class="fine">Aus gemessenem Wind (ab ${t.mindestwind_kmh} km/h) berechnet, keine Beobachtung. Triebschnee sammelt sich auch in Rinnen und hinter Kämmen.</div></div></div>`;
}

// ---------- Diagramme (aufklappbar) ----------
const fmtStunde = new Intl.DateTimeFormat('de-AT', { timeZone: TZ, weekday: 'short', hour: '2-digit', minute: '2-digit' });
const fmtTagKurz = new Intl.DateTimeFormat('de-AT', { timeZone: TZ, weekday: 'short', day: '2-digit', month: '2-digit' });
const fmtH23 = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, hour: 'numeric', hourCycle: 'h23' });
function niceTicks(min, max, n = 4) {
  if (min === max) { min -= 1; max += 1; }
  const step0 = (max - min) / n;
  const mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0);
  const lo = Math.floor(min / step) * step, hi = Math.ceil(max / step) * step;
  const out = []; for (let v = lo; v <= hi + step / 2; v += step) out.push(+v.toFixed(6));
  return out;
}
let diagrammDaten = null;
function diagramm(id, titel, einheit, reihen, t0, t1, W, nullLinie = false, opt = {}) {
  const H = 160, L = 36, R = 8, T = 8, B = 22;
  const vals = reihen.flatMap((r) => r.punkte.map((p) => p[1]).filter((v) => v != null));
  if (!vals.length) return `<div class="chart"><h4>${titel}</h4><p class="muted">keine Daten</p></div>`;
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (nullLinie) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
  const ticks = niceTicks(lo, hi); lo = ticks[0]; hi = ticks[ticks.length - 1];
  const x = (t) => L + ((t - t0) / (t1 - t0)) * (W - L - R);
  const y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const grid = ticks.map((v) => `<line class="g${v === 0 && nullLinie ? ' zero' : ''}" x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/><text class="yl" x="${L - 5}" y="${y(v) + 4}">${v.toLocaleString('de-AT')}</text>`).join('');
  let xt = opt.xt;
  if (!xt) { xt = []; for (let t = Math.ceil(t0 / 3600e3) * 3600e3; t <= t1; t += 3600e3) if (Number(fmtH23.format(t)) === 0) xt.push([t, fmtTagKurz.format(t)]); }
  const xlab = xt.map(([t, lab]) => `<line class="g" x1="${x(t)}" x2="${x(t)}" y1="${T}" y2="${H - B}"/><text class="xl" x="${x(t) + 3}" y="${H - 6}">${lab}</text>`).join('');
  const lines = reihen.map((r) => {
    let dd = '', prev = false;
    for (const [t, v] of r.punkte) { if (v == null) { prev = false; continue; } dd += `${prev ? 'L' : 'M'}${x(t).toFixed(1)},${y(v).toFixed(1)}`; prev = true; }
    return `<path class="ln" d="${dd}" style="stroke:var(--series-${r.farbe})"/>`;
  }).join('');
  const legende = reihen.length > 1 ? `<div class="clegend">${reihen.map((r) => `<span><i style="background:var(--series-${r.farbe})"></i>${esc(r.name)}</span>`).join('')}</div>` : '';
  return `<div class="chart" data-chart="${id}"><h4>${titel} <small class="muted">${einheit}</small></h4>${legende}
    <div class="plot"><svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(titel)}, ${esc(opt.aria || 'letzte 72 Stunden')}">
      ${grid}${xlab}${lines}<line class="cross" x1="0" x2="0" y1="${T}" y2="${H - B}" style="display:none"/></svg><div class="tip" hidden></div></div></div>`;
}
function favKnopf(id) {
  const an = favoriten.has(id);
  return `<button class="fav${an ? ' on' : ''}" aria-pressed="${an}" title="${an ? 'Aus Favoriten entfernen' : 'Als Favorit merken'}">${an ? '★' : '☆'}<span>${an ? 'Favorit' : 'Merken'}</span></button>`;
}
let saisonDaten = null;
const fmtMonat = new Intl.DateTimeFormat('de-AT', { timeZone: TZ, month: 'short' });
function saisonHTML(d, el) {
  const st = d.saison.stationen.slice(0, 8);
  const tag = (iso) => Date.parse(`${iso}T12:00:00Z`);
  const jetzt = Date.parse(d.generated_at);
  const reihen = st.map((s, i) => {
    const punkte = s.werte.map(([dd, v]) => [tag(dd), v]);
    const live = d.stationen.find((x) => x.ref === s.ref)?.schnee;
    if (live?.hs_cm != null) punkte.push([jetzt, live.hs_cm]);
    return { name: `${s.name} ${s.seehoehe_m ?? ''} m${s.rolle === 'nachbar' ? ' (Nachbar)' : s.rolle === 'tal' ? ' (Tal)' : ''}`, farbe: i + 1, punkte };
  });
  const t0 = tag(d.saison.beginn), t1 = jetzt;
  const xt = []; const m = new Date(t0);
  for (let k = 0; k < 9; k++) { const t = Date.UTC(m.getUTCFullYear(), m.getUTCMonth() + k, 1, 12); if (t >= t0 && t <= t1) xt.push([t, fmtMonat.format(t)]); }
  const W = Math.max(280, Math.min(1000, Math.round(el.clientWidth - 4)));
  saisonDaten = { saison: reihen, t0, t1, W };
  return `${diagramm('saison', 'Schneehöhe', 'cm', reihen, t0, t1, W, true, { xt, aria: 'seit Saisonbeginn' })}
    <p class="fine">Ein Wert pro Tag (Median aller Messungen des Tages, Ausreißer gefiltert), der letzte Punkt ist die aktuelle Messung. Lücken = keine Daten. Beginnt eine Linie später, hat die Station vorher keine Schneehöhe gemessen. Quelle: lange Zeitreihen des LWD Tirol bzw. von GeoSphere, einmal täglich geladen.</p>`;
}
function diagrammeHTML(sts, el) {
  const farbe = new Map();
  sts.forEach((s) => { if (s.serie && !farbe.has(s.ref) && farbe.size < 8) farbe.set(s.ref, farbe.size + 1); });
  const mit = sts.filter((s) => s.serie && farbe.has(s.ref));
  if (!mit.length) return '<p class="muted">keine Daten</p>';
  const t1 = Math.max(...mit.flatMap((s) => s.serie.t.map((t) => Date.parse(t)))), t0 = t1 - 72 * 3600e3;
  const reihe = (feld) => mit.filter((s) => (s.serie[feld] || []).some((v) => v != null))
    .map((s) => ({ name: `${s.name} ${s.seehoehe_m ?? ''} m${s.rolle === 'nachbar' ? ' (Nachbar)' : ''}`, farbe: farbe.get(s.ref),
      punkte: s.serie.t.map((t, i) => [Date.parse(t), s.serie[feld][i]]).filter(([t]) => t >= t0) }));
  const W = Math.max(280, Math.min(1000, Math.round(el.clientWidth - 4)));
  diagrammDaten = { hs: reihe('hs_cm'), ta: reihe('ta_c'), vw: reihe('vw_kmh'), t0, t1, W };
  return `${diagramm('hs', 'Schneehöhe', 'cm', diagrammDaten.hs, t0, t1, W)}
    ${diagramm('ta', 'Temperatur', '°C', diagrammDaten.ta, t0, t1, W, true)}
    ${diagramm('vw', 'Wind', 'km/h, 10-min-Mittel', diagrammDaten.vw, t0, t1, W, true)}
    <p class="fine">Stundenmedian der Messwerte. Lücken = keine Daten. Tippen zeigt die Werte.</p>`;
}
function diagrammHover(root, daten = diagrammDaten, schritt = 3600e3, fmt = fmtStunde) {
  root.querySelectorAll('[data-chart]').forEach((el) => {
    const reihen = daten[el.dataset.chart];
    const svg = el.querySelector('svg'), tip = el.querySelector('.tip'), cross = el.querySelector('.cross');
    if (!reihen?.length || !svg) return;
    const { t0, t1, W } = daten; const L = 36, R = 8;
    const einheit = { hs: 'cm', ta: '°C', vw: 'km/h', saison: 'cm' }[el.dataset.chart];
    const move = (ev) => {
      const box = svg.getBoundingClientRect();
      const vx = ((ev.clientX - box.left) / box.width) * W;
      const ziel = t0 + ((vx - L) / (W - L - R)) * (t1 - t0);
      const alle = [...new Set(reihen.flatMap((r) => r.punkte.map(([tt]) => tt)))];
      const th = schritt === 3600e3 ? Math.round(ziel / 3600e3) * 3600e3 : alle.reduce((a, b) => (Math.abs(b - ziel) < Math.abs(a - ziel) ? b : a), alle[0]);
      if (th < t0 || th > t1) return;
      const xx = L + ((th - t0) / (t1 - t0)) * (W - L - R);
      cross.setAttribute('x1', xx); cross.setAttribute('x2', xx); cross.style.display = '';
      tip.innerHTML = `<div class="muted">${fmt.format(th)}</div>${reihen.map((r) => {
        const v = r.punkte.find(([tt]) => tt === th)?.[1];
        return `<div><i style="background:var(--series-${r.farbe})"></i>${esc(r.name)}: <b>${v == null ? 'keine Daten' : v.toLocaleString('de-AT', { maximumFractionDigits: 1 }) + ' ' + einheit}</b></div>`;
      }).join('')}`;
      tip.hidden = false;
      const px = (xx / W) * box.width;
      tip.style.left = `${Math.min(Math.max(px - tip.offsetWidth / 2, 0), box.width - tip.offsetWidth)}px`;
    };
    svg.addEventListener('pointermove', move); svg.addEventListener('pointerdown', move);
    svg.addEventListener('pointerleave', () => { tip.hidden = true; cross.style.display = 'none'; });
  });
}

// ---------- Tabellen (aufklappbar) ----------
function zuwachsZelle(z) {
  if (!z || z.wert_cm == null) return '<span class="nd">–</span>';
  if (z.status === 'rauschen') return `<span class="muted" title="${num(z.wert_cm, 1)} cm – im Messrauschen">0</span>`;
  return `${cmText(Math.round(z.wert_cm))}${z.ausreisser_im_zeitraum ? '<sup title="Ausreißer herausgefiltert">*</sup>' : ''}`;
}
function messTabellen(sts) {
  const stunden = einst().neuschnee?.zeitraeume_h ?? [1, 3, 6, 12, 24, 48, 72];
  const hoch = (a, b) => (b.seehoehe_m ?? 0) - (a.seehoehe_m ?? 0);
  const sn = sts.filter((s) => s.schnee).sort(hoch);
  const we = sts.filter((s) => s.wind || s.temperatur).sort(hoch);
  const name = (s) => `<b>${esc(s.name)}</b><br><small class="muted">${s.seehoehe_m ?? '?'} m · ${esc(s.betreiber || '')}${s.rolle === 'nachbar' ? ' · Nachbarstation' : ''}</small>`;
  const t1 = sn.length ? `<h4>Neuschnee je Zeitraum (cm)</h4><div class="tablewrap"><table class="t">
    <thead><tr><th class="stick">Station</th><th>Gesamt</th>${stunden.map((h) => `<th>${h} h</th>`).join('')}<th>Messung</th></tr></thead>
    <tbody>${sn.map((s) => `<tr><td class="stick">${name(s)}</td><td>${num(s.schnee.hs_cm) ?? '–'}</td>
      ${stunden.map((h) => `<td>${zuwachsZelle(s.schnee.zuwachs?.[String(h)])}</td>`).join('')}
      <td class="small ${veraltet(s.schnee.measured_at) ? 'warntext' : ''}">${zeit(s.schnee.measured_at)}${s.schnee.quelle === 'stationsdatei' ? '<br>ohne Zeitreihe' : ''}</td></tr>`).join('')}</tbody></table></div>
    <p class="fine">– = keine Daten · 0 = unter ${rauschen()} cm (Messrauschen) · * = Ausreißer herausgefiltert</p>` : '';
  const w = (s) => {
    if (!s.wind) return '<td>–</td><td>–</td>';
    if (s.wind.verdacht) return `<td colspan="2" class="warntext small">${esc(s.wind.text)}</td>`;
    return `<td>${num(s.wind.aktuell_kmh) ?? '–'} ${windPfeil(s.wind.richtung_grad)}<small class="muted"> ${richtung(s.wind.richtung_grad)}</small>${s.wind.boe_kmh != null ? `<br><small class="muted">Böe ${num(s.wind.boe_kmh)}</small>` : ''}</td>
      <td>${num(s.wind.max_24h_kmh) ?? '–'}${s.wind.max_boe_24h_kmh != null ? `<br><small class="muted">Böe ${num(s.wind.max_boe_24h_kmh)}</small>` : ''}</td>`;
  };
  const t = (s) => (s.temperatur ? `<td>${num(s.temperatur.aktuell_c, 1) ?? '–'}</td><td>${num(s.temperatur.min_24h_c, 1) ?? '–'} / ${num(s.temperatur.max_24h_c, 1) ?? '–'}</td>` : '<td>–</td><td>–</td>');
  const t2 = we.length ? `<h4>Wind (km/h) und Temperatur (°C)</h4><div class="tablewrap"><table class="t">
    <thead><tr><th class="stick">Station</th><th>Wind jetzt</th><th>Max 24 h</th><th>Temp.</th><th>Min / Max 24 h</th><th>Messung</th></tr></thead>
    <tbody>${we.map((s) => `<tr><td class="stick">${name(s)}</td>${w(s)}${t(s)}<td class="small">${zeit(s.wind?.measured_at || s.temperatur?.measured_at)}</td></tr>`).join('')}</tbody></table></div>
    <p class="fine">Wind = 10-min-Mittel, Böe = Spitze, Pfeil = Windrichtung.</p>` : '';
  return t1 + t2;
}
function stationsListe(sts) {
  const rolle = { schnee: 'Schneestation', tal: 'Talstation', wind: 'Wind', nachbar: 'Nachbarstation' };
  return `<ul class="stlist">${sts.map((s) => `<li><b>${esc(s.name)}</b> · ${rolle[s.rolle] || s.rolle}${s.seehoehe_m != null ? ` · ${s.seehoehe_m} m` : ''}
    ${s.betreiber ? `· ${s.betreiber_link ? `<a href="${esc(s.betreiber_link)}" rel="noopener">${esc(s.betreiber)}</a>` : esc(s.betreiber)}` : ''}
    ${s.lizenz ? `· ${s.lizenz_link ? `<a href="${esc(s.lizenz_link)}" rel="noopener">${esc(s.lizenz)}</a>` : esc(s.lizenz)}` : ''}
    ${s.hinweis ? `<br><small class="muted">${esc(s.hinweis)}</small>` : ''}
    ${s.fehlt ? `<br><small class="warntext">${esc(s.fehler || 'Station nicht gefunden')}</small>` : ''}
    ${s.zeitreihe_fehler ? `<br><small class="warntext">${esc(s.zeitreihe_fehler)}</small>` : ''}</li>`).join('')}</ul>`;
}

// ---------- Gebietsseite ----------
let aktiveKarte = null;
function zeitraumKnoepfe(d) {
  app.querySelectorAll('[data-zr]').forEach((b) => b.addEventListener('click', () => {
    zeitraum = b.dataset.zr; localStorage.setItem('zeitraum', zeitraum);
    document.getElementById('hoehe').innerHTML = neuschneeNachHoehe(d);
    zeitraumKnoepfe(d);
  }));
}
function prognoseKarte(p) {
  if (!p) return '<section><h2>Prognose <span class="modell-tag">Modell</span></h2><div class="card prog"><p class="muted">Keine Prognose verfügbar (Quelle nicht erreichbar).</p></div></section>';
  const [f0, f1] = p.cm_pro_mm || [0.7, 1.5];
  const spalte = (h) => {
    const z = p.zeitraeume[h];
    if (!z) return `<div class="prog-col"><div class="prog-h">${h} h</div><div class="prog-mm">–</div><div class="prog-rng">keine Daten</div></div>`;
    const cmLo = Math.round(z.p50_mm * f0), cmHi = Math.round(z.p50_mm * f1);
    return `<div class="prog-col"><div class="prog-h">nächste ${h} h</div>
      <div class="prog-mm">${num(z.p50_mm, z.p50_mm < 10 ? 1 : 0)}<small>mm</small></div>
      <div class="prog-rng">Spanne ${num(z.p10_mm, 0)}–${num(z.p90_mm, 0)} mm</div>
      <div class="prog-cm">${z.p50_mm < 0.5 ? 'kein nennenswerter Schneefall' : `≈ ${cmLo}–${cmHi} cm`}</div></div>`;
  };
  const sg = p.schneefallgrenze_24h_m;
  const ort = p.punkt?.station ? `bei ${esc(p.punkt.station)} (${p.punkt.seehoehe_m} m)` : 'am Bezugspunkt des Gebiets';
  return `<section><h2>Prognose <span class="modell-tag">Modell</span></h2>
    <div class="card prog">
      <div class="prog-grid">${Object.keys(p.zeitraeume).map(spalte).join('')}</div>
      ${sg ? `<p class="prog-sg">Schneefallgrenze nächste 24 h: <b>${sg[0]}–${sg[1]} m</b></p>` : ''}
      <p class="fine">Vorhergesagter Schneefall als <b>Wasser in mm</b> ${ort}, mittlerer Wert und Spanne (10.–90. Perzentil) des Ensemble-Modells. Die cm-Angabe ist nur eine <b>grobe Ableitung</b> (1 mm ≈ ${num(f0, 1)}–${num(f1, 1)} cm, je nach Temperatur und Wind). Keine Messung. Quelle: <a href="${esc(p.quelle_url)}" target="_blank" rel="noopener">${esc(p.quelle)}</a>, ${esc(p.lizenz)}, Modelllauf ${esc(zeit(p.modelllauf))}.</p>
    </div></section>`;
}
function betreiberLink(sb) {
  if (!sb?.url) return '';
  let host = '';
  try { host = new URL(sb.url).hostname.replace(/^www\./, ''); } catch { return ''; }
  return `<a class="extlink" href="${esc(sb.url)}" target="_blank" rel="noopener noreferrer">
    <div><div class="extlink-title">Schneebericht des Skigebiets</div>
    <div class="extlink-sub">Angaben laut ${esc(host)} – nicht gemessen von LWD/GeoSphere, von der App nicht geprüft.${sb.hinweis ? ` ${esc(sb.hinweis)}` : ''}</div></div>
    <span class="chev" aria-hidden="true">↗</span></a>`;
}
async function renderGebiet(id) {
  app.innerHTML = '<div class="skeleton"></div>';
  let d;
  try { d = await getJSON(`data/gebiete/${encodeURIComponent(id)}.json`); } catch (e) {
    app.innerHTML = `<div class="card"><p>Gebiet konnte nicht geladen werden (${esc(e.message)}).</p><p><a href="#/">Zur Übersicht</a></p></div>`;
    return;
  }
  if (aktiveKarte) { try { aktiveKarte.remove(); } catch { /* egal */ } aktiveKarte = null; }
  const s = d.zusammenfassung;
  const gruppen = gruppiereBerichte(d.lawine);
  const lg = lawineGesamt(d.lawine);
  const regionen = [...new Set(d.lawine.filter((l) => !l.fehlt).map((l) => l.region_name || l.region_id))];
  app.innerHTML = `
    <a href="#/" class="back">‹ Alle Gebiete</a>
    <div class="page-head"><div class="h1-row"><h1>${esc(d.gebiet.name)}</h1>${favKnopf(d.gebiet.id)}</div><p class="muted">${regionen.map(esc).join(' · ')}</p></div>
    ${s.hat_eigene_schneestation ? '' : '<div class="banner">Im Gebiet gibt es keine Schneestation. Schneewerte stammen von einer Nachbarstation und sind <b>nicht repräsentativ</b>.</div>'}
    <div class="tiles">${kachelSchnee(d)}${kachelLawine(d)}${kachelAmpel(d)}</div>
    ${s.ampel?.lawinen_hinweis && lg?.max >= 3 ? `<div class="alert"><b>Stufe ${lg.max} – ${STUFE_NAME[lg.max]}.</b> Viel Neuschnee bedeutet hier auch erhöhte Lawinengefahr abseits der Piste.</div>` : ''}

    ${prognoseKarte(s.prognose)}

    <section><h2>Neuschnee nach Höhe</h2><div class="card" id="hoehe">${neuschneeNachHoehe(d)}</div></section>
    ${betreiberLink(d.gebiet.schneebericht)}

    ${d.saison?.stationen?.length ? `<section><h2>Schneehöhe seit Saisonbeginn</h2><div class="card" id="saison"></div></section>` : ''}

    <section><h2>Lawinenlage</h2>
      ${gruppen.map((l) => berichtBlock(l, d, gruppen.length > 1)).join('')}
      <div class="card">${triebschneeZeile(s.triebschnee)}</div>
    </section>

    <section><h2>Wo ist es heute kritisch?</h2>
      <div id="karte" class="card"><p class="muted">Karte wird geladen, sobald du hierher scrollst …</p></div>
    </section>

    <section class="collapsibles">
      <details class="more card" id="verlauf"><summary>Verlauf der letzten 72 Stunden</summary><div class="inner"></div></details>
      <details class="more card"><summary>Alle Messwerte</summary>${messTabellen(d.stationen)}</details>
      <details class="more card"><summary>Stationen und Quellen</summary>${stationsListe(d.stationen)}</details>
    </section>
    <p class="fine">Stand der Daten: ${zeit(d.generated_at)}</p>`;
  zeitraumKnoepfe(d);
  const favKlick = (ev) => {
    favUmschalten(d.gebiet.id);
    ev.currentTarget.outerHTML = favKnopf(d.gebiet.id);
    app.querySelector('.fav').addEventListener('click', favKlick);
  };
  app.querySelector('.fav')?.addEventListener('click', favKlick);
  const saisonEl = document.getElementById('saison');
  if (saisonEl) { saisonEl.innerHTML = saisonHTML(d, saisonEl); diagrammHover(saisonEl, saisonDaten, 86400e3, fmtTagKurz); }
  const verlauf = document.getElementById('verlauf');
  verlauf.addEventListener('toggle', () => {
    if (verlauf.open && !verlauf.dataset.done) {
      const inner = verlauf.querySelector('.inner');
      inner.innerHTML = diagrammeHTML(d.stationen, inner);
      diagrammHover(inner); verlauf.dataset.done = '1';
    }
  });
  karteSpaeter(d);
  setBanner(globaleWarnungen(d.generated_at));
  setStand(d.generated_at);
  window.scrollTo(0, 0);
}
function karteSpaeter(d) {
  const el = document.getElementById('karte');
  if (!el) return;
  const start = async () => {
    const mod = await import('./karte.js');
    aktiveKarte = await mod.karteAnzeigen(el, d, zeit);
  };
  if (!('IntersectionObserver' in window)) { start(); return; }
  const io = new IntersectionObserver((es) => { if (es.some((x) => x.isIntersecting)) { io.disconnect(); start(); } }, { rootMargin: '300px' });
  io.observe(el);
}

// ---------- Info ----------
function renderInfo() {
  const e = einst();
  const pa = e.powder_ampel || {};
  const rw = e.hangkarte?.richtwerte_grad || {};
  app.innerHTML = `<a href="#/" class="back">‹ Alle Gebiete</a><div class="page-head"><h1>So liest du die App</h1></div>
  <div class="card prose"><h3>Neuschnee</h3>
    <p>Automatische Wetterstationen messen die <b>Gesamtschneehöhe</b>. „Neuschnee 24 h“ ist, um wie viel diese Schneehöhe in den letzten 24 Stunden gestiegen ist. In der Übersicht steht der höchste Wert aller Stationen im Gebiet, standardmäßig für die letzten 12 Stunden (umschaltbar auf 6 oder 24 h); auf der Gebietsseite siehst du jede Station nach Höhe.</p>
    <p>Das ist <b>nicht</b> der offiziell von Hand gemessene Neuschnee. Der echte Neuschnee ist meist etwas mehr, weil sich der Schnee setzt. Wind kann an der Station Schnee wegblasen oder anhäufen. Der Sensor schwankt um 1–2 cm, deshalb werden Werte unter ${rauschen()} cm als 0 gezeigt.</p>
    <p class="fine">Berechnung: Schneehöhe jetzt = Median der letzten ${e.neuschnee?.glaettung_jetzt_fenster_min ?? 30} min; Schneehöhe vor x h = Median ±${(e.neuschnee?.glaettung_fenster_min ?? 60) / 2} min. Sprünge über ${e.neuschnee?.ausreisser_schwelle_cm ?? 15} cm werden als Ausreißer herausgefiltert.</p></div>
  <div class="card prose"><h3>Prognose <span class="modell-tag">Modell</span></h3>
    <p>Die Prognose stammt aus dem Ensemble-Wettermodell von GeoSphere Austria (1 km Raster, alle 3 Stunden neu gerechnet). Sie ist <b>keine Messung</b>. Das Modell liefert Schneefall als <b>Wasser in mm</b>. Die große Zahl ist der mittlere Wert, die Spanne zeigt, wie unsicher das Modell ist (10.–90. Perzentil der Modellvarianten).</p>
    <p>Die cm-Angabe ist nur eine Faustregel: 1 mm Wasser ergibt je nach Temperatur und Wind etwa 0,7 bis 1,5 cm Neuschnee. Kalter, windstiller Schnee ist lockerer (mehr cm), Wind und Temperaturen um 0 °C machen ihn dichter (weniger cm). Gerechnet wird an der höchsten Schneestation des Gebiets, damit du Prognose und Messung direkt vergleichen kannst.</p></div>
  <div class="card prose"><h3>Lawinengefahr</h3>
    <p>Die Stufe kommt aus dem offiziellen Lawinenlagebericht (Tirol bzw. Vorarlberg). Das zweigeteilte Symbol zeigt oben die Stufe oberhalb der Höhengrenze (oft die Waldgrenze), unten die Stufe darunter.</p>
    <p>${[1, 2, 3, 4, 5].map((s) => `${lvl(s)} ${STUFE_NAME[s]}`).join(' &nbsp; ')}</p>
    <p>Die <b>Lawinenprobleme</b> sagen, welche Gefahr typisch ist und wo. Die Windrose zeigt die betroffenen Hangrichtungen (orange = betroffen, Norden oben).</p></div>
  <div class="card prose"><h3>Karte „Wo ist es heute kritisch?“</h3>
    <p><span class="sw" style="background:var(--k-orange)"></span> <b>Orange</b>: Hänge über 30°, deren Hangrichtung <b>und</b> Höhe im heutigen Lagebericht als betroffen genannt sind.</p>
    <p><span class="sw" style="background:var(--k-rot)"></span> <b>Rot</b>: zusätzlich steiler als der Richtwert für die Stufe in dieser Höhe (Faustregel: Stufe 2 über ${rw['2']}°, Stufe 3 über ${rw['3']}°, Stufe 4 über ${rw['4']}°).</p>
    <p><b>Nicht markiert heißt nicht sicher.</b> Die Karte ist eine statistische Planungshilfe aus Lagebericht und Gelände, keine Einzelhangbeurteilung. Der Lawinenwarndienst bewertet keine Einzelhänge.
    Sie ersetzt keine Beurteilung vor Ort, keine Ausbildung und keine Ausrüstung (LVS-Gerät, Sonde, Schaufel). Das Geländeraster (10 m) zeigt keine kleinen Rinnen oder Wechten.</p>
    <p>Die Ansicht „Hangneigung“ zeigt nur die Steilheit (gelb 30–35°, orange 35–40°, rot über 40°), unabhängig vom Lagebericht.</p></div>
  <div class="card prose"><h3>Powder-Ampel</h3>
    <p><i class="dot a-gruen"></i> <b>Powder-Tag</b>: mindestens ${pa.gruen_zuwachs_24h_cm} cm Neuschnee an einer Station im Gebiet, Wind unter ${pa.wind_max_24h_kmh} km/h, kälter als ${(pa.temperatur_max_c ?? 0) - (pa.temperatur_um_null_c ?? 1)} °C.<br>
    <i class="dot a-gelb"></i> <b>Mittel</b>: ${pa.gelb_zuwachs_24h_cm}–${pa.gruen_zuwachs_24h_cm} cm, oder Wind/Temperatur passen nicht.<br>
    <i class="dot a-weiss"></i> <b>Wenig Neuschnee</b>: unter ${pa.gelb_zuwachs_24h_cm} cm. &nbsp; <i class="dot a-grau"></i> <b>Keine Messung</b> im Gebiet.</p>
    <p>Die Ampel bewertet nur den Schnee – <b>nie</b>, ob Gelände sicher ist.</p></div>
  <div class="card prose"><h3>Quellen</h3>
    <p>Nur offizielle Daten: Messstationen über <a href="https://lawinen.report" rel="noopener">lawinen.report</a> (LWD Tirol, Hydrographischer Dienst Tirol, GeoSphere Austria, ÖBB, TIWAG u. a.; Lizenz je Station),
    Lawinenlagebericht Tirol (Euregio, CC BY 4.0) und Vorarlberg (über avalanche.report), Regionsgrenzen <a href="https://regions.avalanches.org" rel="noopener">EAWS</a>,
    Gelände <a href="https://www.bev.gv.at" rel="noopener">BEV</a> (CC BY 4.0), Grundkarte <a href="https://basemap.at" rel="noopener">basemap.at</a> (CC BY 4.0),
    Pisten © <a href="https://www.openstreetmap.org/copyright" rel="noopener">OpenStreetMap</a>-Mitwirkende (ODbL), SNOWGRID GeoSphere Austria (Modell, CC BY 4.0), Karte mit MapLibre GL JS (BSD-3-Clause).</p>
    <p class="fine">Keine Gewähr für Richtigkeit und Aktualität.</p></div>`;
  setBanner([]);
  window.scrollTo(0, 0);
}

// ---------- Router ----------
async function route() {
  const h = location.hash || '#/';
  if (!uebersicht) {
    try { uebersicht = await getJSON('data/uebersicht.json'); } catch (e) {
      app.innerHTML = `<div class="card"><p>Daten konnten nicht geladen werden (${esc(e.message)}).</p></div>`;
      return;
    }
  }
  const m = h.match(/^#\/gebiet\/(.+)$/);
  if (m) return renderGebiet(decodeURIComponent(m[1]));
  if (h === '#/info') return renderInfo();
  return renderUebersicht();
}
window.addEventListener('hashchange', route);
window.addEventListener('online', route);
window.addEventListener('offline', route);
document.addEventListener('visibilitychange', async () => {
  if (document.visibilityState === 'visible' && alterMin(uebersicht?.generated_at) > 15) {
    try { uebersicht = await getJSON('data/uebersicht.json'); route(); } catch { /* offline */ }
  }
});
route();
if ('serviceWorker' in navigator && location.protocol !== 'file:') navigator.serviceWorker.register('sw.js').catch(() => {});
