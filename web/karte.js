// Hangkarte und Schneeverteilung (Phase 3). Wird erst auf der Gebietsseite geladen.
// Gelände: web/gelaende/<id>.png (R = Neigung °, G = Expositionssektor, B = Höhe/20 m), vorberechnet aus dem BEV-DGM.

const SEKTOR = ['N', 'NO', 'O', 'SO', 'S', 'SW', 'W', 'NW'];
const CAAML_SEKTOR = { N: 0, NE: 1, E: 2, SE: 3, S: 4, SW: 5, W: 6, NW: 7 };
const NEIGUNG_FARBE = [[242, 230, 0], [255, 140, 0], [214, 0, 28]]; // 30–35, 35–40, > 40
const ORANGE = [255, 150, 0];
const ROT = [215, 0, 90];
const SG_STUFEN = [[20, '#dbe9f6'], [50, '#a6c8e6'], [100, '#5d9bd3'], [150, '#2a6fb5'], [Infinity, '#0b3c7d']];

let maplibreLaden = null;
function ladeMaplibre() {
  if (window.maplibregl) return Promise.resolve();
  if (!maplibreLaden) {
    maplibreLaden = new Promise((res, rej) => {
      const css = document.createElement('link');
      css.rel = 'stylesheet'; css.href = 'vendor/maplibre-gl.css';
      document.head.appendChild(css);
      const s = document.createElement('script');
      s.src = 'vendor/maplibre-gl.js'; s.onload = res; s.onerror = () => rej(new Error('MapLibre nicht ladbar'));
      document.head.appendChild(s);
    });
  }
  return maplibreLaden;
}

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function hoeheM(h, waldgrenze) {
  if (h == null) return null;
  return h === 'treeline' ? waldgrenze : Number(h);
}
const mercX = (lng) => (lng + 180) / 360;
const mercY = (lat) => { const s = Math.sin((lat * Math.PI) / 180); return 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI); };

async function ladeGelaende(id) {
  const [meta, blob] = await Promise.all([
    fetch(`gelaende/${id}.json`).then((r) => { if (!r.ok) throw new Error('Gelände fehlt'); return r.json(); }),
    fetch(`gelaende/${id}.png`).then((r) => { if (!r.ok) throw new Error('Gelände fehlt'); return r.blob(); }),
  ]);
  const bmp = await createImageBitmap(blob, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' });
  const c = document.createElement('canvas');
  c.width = bmp.width; c.height = bmp.height;
  const ctx = c.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(bmp, 0, 0);
  const px = ctx.getImageData(0, 0, c.width, c.height).data;
  const n = c.width * c.height;
  const neigung = new Uint8Array(n), sektor = new Uint8Array(n), hoehe = new Uint16Array(n);
  for (let i = 0; i < n; i++) {
    neigung[i] = px[i * 4]; sektor[i] = px[i * 4 + 1]; hoehe[i] = px[i * 4 + 2] * 20;
  }
  return { meta, w: c.width, h: c.height, neigung, sektor, hoehe };
}

// Lawinenlage des Gebiets für die Karte zusammenfassen (konservativ: Maximum über Regionen und Tageszeiten)
export function lageFuerKarte(detail) {
  const wg = detail.gebiet.waldgrenze_m;
  const lw = (detail.lawine || []).filter((l) => !l.fehlt && l.gefahr);
  const baender = lw.map((l) => {
    const g = l.gefahr;
    const gr = Array.isArray(g.grenze) ? g.grenze[0] : g.grenze;
    return { grenze: hoeheM(gr, wg), oben: g.oben, unten: g.unten };
  });
  const probleme = [];
  for (const l of lw) {
    for (const p of l.probleme || []) {
      if (!p.expositionen?.length) continue;
      const key = `${p.typ}|${p.expositionen.join(',')}|${p.hoehe_unten}|${p.hoehe_oben}`;
      if (probleme.some((x) => x.key === key)) continue;
      probleme.push({
        key, typ: p.typ, sektoren: new Set(p.expositionen.map((a) => CAAML_SEKTOR[a]).filter((x) => x != null)),
        unten: hoeheM(p.hoehe_unten, wg), oben: hoeheM(p.hoehe_oben, wg),
        roh_unten: p.hoehe_unten, roh_oben: p.hoehe_oben, expositionen: p.expositionen,
      });
    }
  }
  return { baender, probleme, waldgrenze: wg, abgelaufen: lw.some((l) => l.abgelaufen || Date.parse(l.gueltig_bis) < Date.now()) };
}

function stufeBei(hoehe, baender) {
  let s = 0;
  for (const b of baender) {
    const v = b.grenze == null ? Math.max(b.oben ?? 0, b.unten ?? 0) : hoehe >= b.grenze ? (b.oben ?? 0) : (b.unten ?? 0);
    if (v > s) s = v;
  }
  return s;
}

function inKern(i, g, probs) {
  const sek = g.sektor[i];
  if (sek > 7) return false;
  const z = g.hoehe[i];
  if (!z) return false;
  for (const p of probs) {
    if (!p.sektoren.has(sek)) continue;
    if (p.unten != null && z < p.unten) continue;
    if (p.oben != null && z > p.oben) continue;
    return true;
  }
  return false;
}

function zeichne(g, ziel, modus, lage, aktiveProbleme, richtwerte) {
  const ctx = ziel.getContext('2d');
  const img = ctx.createImageData(g.w, g.h);
  const d = img.data;
  const probs = lage.probleme.filter((p) => aktiveProbleme.has(p.key));
  for (let i = 0; i < g.w * g.h; i++) {
    const s = g.neigung[i];
    if (s === 255) continue;
    let c = null;
    if (modus === 'neigung') {
      if (s > 40) c = NEIGUNG_FARBE[2]; else if (s > 35) c = NEIGUNG_FARBE[1]; else if (s >= 30) c = NEIGUNG_FARBE[0];
    } else if (modus === 'kritisch') {
      if (s >= 30 && inKern(i, g, probs)) {
        const rw = richtwerte[String(stufeBei(g.hoehe[i], lage.baender))];
        c = rw != null && s > rw ? ROT : ORANGE;
      }
    }
    if (c) { d[i * 4] = c[0]; d[i * 4 + 1] = c[1]; d[i * 4 + 2] = c[2]; d[i * 4 + 3] = 255; }
  }
  ctx.putImageData(img, 0, 0);
}

function sgFarbe(cm) { return SG_STUFEN.find(([max]) => cm < max)[1]; }

function snowgridGeojson(sg) {
  const feats = (sg?.punkte || []).map(([lon, lat, cm]) => {
    const dlat = 0.5 / 111.2, dlon = 0.5 / (111.2 * Math.cos((lat * Math.PI) / 180));
    return { type: 'Feature', properties: { cm, farbe: sgFarbe(cm) },
      geometry: { type: 'Polygon', coordinates: [[[lon - dlon, lat - dlat], [lon + dlon, lat - dlat], [lon + dlon, lat + dlat], [lon - dlon, lat + dlat], [lon - dlon, lat - dlat]]] } };
  });
  return { type: 'FeatureCollection', features: feats };
}

const PROBLEM = { new_snow: 'Neuschnee', wind_slab: 'Triebschnee', persistent_weak_layers: 'Altschnee', wet_snow: 'Nassschnee', gliding_snow: 'Gleitschnee', cornices: 'Wechten' };
const ASP_DE = { N: 'N', NE: 'NO', E: 'O', SE: 'SO', S: 'S', SW: 'SW', W: 'W', NW: 'NW' };

function hoehenTxt(p, wg) {
  const t = (h) => (h === 'treeline' ? `Waldgrenze (≈ ${wg} m)` : `${h} m`);
  if (p.roh_unten && p.roh_oben) return `${t(p.roh_unten)}–${t(p.roh_oben)}`;
  if (p.roh_unten) return `über ${t(p.roh_unten)}`;
  if (p.roh_oben) return `unter ${t(p.roh_oben)}`;
  return 'alle Höhen';
}

export async function karteAnzeigen(container, detail, fmtZeit) {
  const id = detail.gebiet.id;
  const lage = lageFuerKarte(detail);
  const richtwerte = detail.hangkarte?.richtwerte_grad || { 2: 40, 3: 35, 4: 30, 5: 30 };
  const aktive = new Set(lage.probleme.map((p) => p.key));
  let modus = 'kritisch';
  const ebenen = { pisten: true, stationen: true, snowgrid: false, ortho: false };

  const optProbleme = lage.probleme.length
    ? lage.probleme.map((p) => `<label><input type="checkbox" data-p="${esc(p.key)}" checked> ${esc(PROBLEM[p.typ] || p.typ)}: ${p.expositionen.map((x) => ASP_DE[x] || x).join(', ')} · ${esc(hoehenTxt(p, lage.waldgrenze))}</label>`).join('')
    : '<p class="small muted">Der Bericht nennt keine Lawinenprobleme mit Hangrichtungen – deshalb ist nichts markiert.</p>';
  container.innerHTML = `
    <div class="pflicht" role="note"><b>Planungshilfe, keine Einzelhangbeurteilung.</b> Die Karte kombiniert Lagebericht und Gelände statistisch.
      Der Lawinenwarndienst bewertet keine Einzelhänge. Sie ersetzt keine Beurteilung vor Ort, keine Ausbildung und keine Ausrüstung (LVS-Gerät, Sonde, Schaufel).
      <b>Nicht markiert heißt nicht sicher.</b></div>
    ${lage.abgelaufen ? '<div class="banner">Der Lagebericht ist abgelaufen – die Markierung beruht auf einem alten Bericht.</div>' : ''}
    <div class="seg small" role="group" aria-label="Kartenansicht">
      <button data-m="kritisch">Lawinenlage</button><button data-m="neigung">Hangneigung</button><button data-m="aus">Nur Karte</button>
    </div>
    <div class="mapbox"><div id="map"></div><div class="maplade">Karte wird geladen …</div></div>
    <div class="legende" id="legende"></div>
    <div class="klickinfo" id="klickinfo">Tippe auf einen Hang, um Steilheit, Hangrichtung und Höhe zu sehen.</div>
    <details class="more optionen"><summary>Ebenen und Einstellungen</summary>
      <div class="gruppe">Auf der Karte</div>
      <label><input type="checkbox" data-e="stationen" checked> Schneestationen (Neuschnee 24 h)</label>
      <label><input type="checkbox" data-e="pisten" checked> Pisten und Lifte</label>
      <label><input type="checkbox" data-e="ortho"> Luftbild</label>
      ${detail.snowgrid ? `<label><input type="checkbox" data-e="snowgrid"> Schneehöhe laut Modell SNOWGRID (Stand ${fmtZeit(detail.snowgrid.datum)}, keine Messung)</label>` : ''}
      <div class="gruppe">Lawinenprobleme, die markiert werden</div>
      ${optProbleme}
      <p class="fine">„Waldgrenze“ ist hier als ${lage.waldgrenze} m angenommen. Bei mehreren Regionen oder Stufen im Tagesverlauf gilt die höhere.
        Gelände: BEV-Höhenmodell, 10-m-Raster, Stand bis 2020 – kleine Rinnen, Kuppen und Wechten fehlen.</p>
    </details>`;

  let g;
  try {
    await ladeMaplibre();
    g = await ladeGelaende(id);
  } catch (e) {
    container.querySelector('.mapbox').innerHTML = `<p class="warn">Karte nicht verfügbar: ${esc(e.message)}</p>`;
    return;
  }
  const canvas = document.createElement('canvas');
  canvas.width = g.w; canvas.height = g.h;
  const ecken = g.meta.ecken;
  const [w, s, e, n] = g.meta.bbox;

  const map = new maplibregl.Map({
    container: container.querySelector('#map'),
    attributionControl: false,
    bounds: [[w, s], [e, n]], maxBounds: [[w - 0.05, s - 0.03], [e + 0.05, n + 0.03]], maxZoom: 17, minZoom: 10,
    style: {
      version: 8,
      sources: {
        grau: { type: 'raster', tileSize: 256, maxzoom: 19, tiles: ['https://mapsneu.wien.gv.at/basemap/bmapgrau/normal/google3857/{z}/{y}/{x}.png'] },
        ortho: { type: 'raster', tileSize: 256, maxzoom: 19, tiles: ['https://mapsneu.wien.gv.at/basemap/bmaporthofoto30cm/normal/google3857/{z}/{y}/{x}.jpeg'] },
        relief: { type: 'raster', tileSize: 256, maxzoom: 18, tiles: ['https://mapsneu.wien.gv.at/basemap/bmapgelaende/grau/google3857/{z}/{y}/{x}.jpeg'] },
      },
      layers: [
        { id: 'grau', type: 'raster', source: 'grau' },
        { id: 'relief', type: 'raster', source: 'relief', paint: { 'raster-opacity': 0.35 } },
        { id: 'ortho', type: 'raster', source: 'ortho', layout: { visibility: 'none' } },
      ],
    },
  });
  map.addControl(new maplibregl.NavigationControl({ showCompass: true }), 'top-right');
  map.addControl(new maplibregl.ScaleControl({ unit: 'metric' }), 'bottom-left');
  map.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: [
    'Grundkarte: <a href="https://basemap.at">basemap.at</a> (CC BY 4.0)',
    'Gelände: <a href="https://www.bev.gv.at">BEV</a> DGM (CC BY 4.0)',
    'Pisten: © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>-Mitwirkende (ODbL)',
    'Lagebericht: Lawinenwarndienste',
  ] }));

  const neuZeichnen = () => {
    if (modus !== 'aus') zeichne(g, canvas, modus, lage, aktive, richtwerte);
    const src = map.getSource('gelaende');
    if (src) { src.play(); src.pause(); }
    if (map.getLayer('gelaende')) map.setLayoutProperty('gelaende', 'visibility', modus === 'aus' ? 'none' : 'visible');
    legende();
  };

  const legende = () => {
    const sw = (rgb) => `<i style="background:rgb(${rgb.join(',')})"></i>`;
    let h = '';
    if (modus === 'kritisch') {
      const stufe1 = lage.baender.length && lage.baender.every((b) => (b.oben ?? 1) <= 1 && (b.unten ?? 1) <= 1);
      h = `<div>${sw(ORANGE)} steiler als 30° <b>und</b> Hangrichtung + Höhe laut Lagebericht betroffen</div>
        <div>${sw(ROT)} dazu steiler als der Richtwert der heutigen Stufe (Stufe 2: ${richtwerte['2']}°, 3: ${richtwerte['3']}°, 4: ${richtwerte['4']}°)</div>
        ${stufe1 ? '<div class="small muted">Stufe 1: Kein Richtwert – trotzdem Vorsicht in extrem steilem Gelände.</div>' : ''}`;
    }
    if (modus === 'neigung') h = `<div>${sw(NEIGUNG_FARBE[0])} 30–35° ${sw(NEIGUNG_FARBE[1])} 35–40° ${sw(NEIGUNG_FARBE[2])} über 40°</div><div class="small muted">Nur Steilheit, unabhängig vom Lagebericht.</div>`;
    if (ebenen.pisten) h += `<div class="small muted"><span class="ln" style="border-color:#1f6feb"></span>leicht <span class="ln" style="border-color:#d62828"></span>mittel <span class="ln" style="border-color:#111"></span>schwer <span class="ln dash" style="border-color:#ff8c00"></span>Skiroute <span class="ln dash" style="border-color:#666"></span>Lift</div>`;
    if (ebenen.snowgrid && detail.snowgrid) h += `<div class="small"><b>Modell, keine Messung</b> (Stand ${fmtZeit(detail.snowgrid.datum)}): ${SG_STUFEN.map(([max, c], k) => `<i style="background:${c}"></i>${k === 0 ? `< ${max}` : max === Infinity ? `≥ ${SG_STUFEN[k - 1][0]}` : `${SG_STUFEN[k - 1][0]}–${max}`}`).join(' ')} cm</div>`;
    container.querySelector('#legende').innerHTML = h;
  };

  map.on('load', async () => {
    container.querySelector('.maplade')?.remove();
    // Quellenangabe eingeklappt starten (ⓘ zum Aufklappen), damit sie auf dem Handy die Karte nicht verdeckt
    container.querySelectorAll('.maplibregl-ctrl-attrib').forEach((el) => el.classList.remove('maplibregl-compact-show'));
    zeichne(g, canvas, modus, lage, aktive, richtwerte);
    map.addSource('gelaende', { type: 'canvas', canvas, coordinates: ecken, animate: false });
    map.addLayer({ id: 'gelaende', type: 'raster', source: 'gelaende', paint: { 'raster-opacity': 0.62, 'raster-resampling': 'nearest', 'raster-fade-duration': 0 } });

    if (detail.snowgrid) {
      map.addSource('snowgrid', { type: 'geojson', data: snowgridGeojson(detail.snowgrid) });
      map.addLayer({ id: 'snowgrid', type: 'fill', source: 'snowgrid', layout: { visibility: 'none' },
        paint: { 'fill-color': ['get', 'farbe'], 'fill-opacity': 0.55, 'fill-outline-color': 'rgba(0,0,0,0.25)' } });
    }

    try {
      const pist = await fetch(`gelaende/${id}-pisten.geojson`).then((r) => (r.ok ? r.json() : null));
      if (pist) {
        map.addSource('pisten', { type: 'geojson', data: pist });
        const farbe = ['match', ['get', 'schwierigkeit'], ['novice', 'easy'], '#1f6feb', 'intermediate', '#d62828', ['advanced', 'expert'], '#111111', 'freeride', '#ff8c00', '#888888'];
        map.addLayer({ id: 'pisten', type: 'line', source: 'pisten', filter: ['all', ['==', ['get', 'art'], 'piste'], ['!=', ['get', 'schwierigkeit'], 'freeride'], ['==', ['geometry-type'], 'LineString']],
          paint: { 'line-color': farbe, 'line-width': 2.5 } });
        map.addLayer({ id: 'routen', type: 'line', source: 'pisten', filter: ['all', ['==', ['get', 'art'], 'piste'], ['==', ['get', 'schwierigkeit'], 'freeride']],
          paint: { 'line-color': '#ff8c00', 'line-width': 2.5, 'line-dasharray': [2, 1.5] } });
        map.addLayer({ id: 'lifte', type: 'line', source: 'pisten', filter: ['==', ['get', 'art'], 'lift'],
          paint: { 'line-color': '#555', 'line-width': 1.5, 'line-dasharray': [3, 2] } });
      }
    } catch { /* Pisten optional */ }

    // Stationen als HTML-Marker (keine Schriftarten-Server nötig)
    const marker = [];
    for (const st of detail.stationen) {
      if (st.lon == null || st.lat == null || st.fehlt) continue;
      if (!st.schnee) continue; // nur Stationen mit Schneemessung, Windstationen stehen in den Tabellen
      const z = st.schnee?.zuwachs?.['24'];
      const el = document.createElement('div');
      el.className = `stmark r-${st.rolle}${z?.wert_cm != null && z.status !== 'rauschen' && z.wert_cm >= 20 ? ' viel' : ''}`;
      const hs = st.schnee?.hs_cm != null ? `${Math.round(st.schnee.hs_cm)} cm` : '';
      const zt = z?.wert_cm != null ? (z.status === 'rauschen' ? '≈ 0' : `${z.wert_cm > 0 ? '+' : ''}${Math.round(z.wert_cm)}`) : '';
      const wnd = st.wind?.aktuell_kmh != null ? `${st.wind.aktuell_kmh} km/h` : '';
      el.innerHTML = zt ? `<b>${zt} cm</b><small>${st.seehoehe_m ?? ''} m</small>` : `<b>${hs || wnd || '–'}</b><small>${st.seehoehe_m ?? ''} m</small>`;
      el.title = `${st.name} (${st.seehoehe_m} m, ${st.betreiber})`;
      const m = new maplibregl.Marker({ element: el, anchor: 'bottom' }).setLngLat([st.lon, st.lat])
        .setPopup(new maplibregl.Popup({ offset: 18 }).setHTML(`<b>${esc(st.name)}</b>${st.rolle === 'nachbar' ? ' (Nachbarstation)' : ''}<br>${st.seehoehe_m} m · ${esc(st.betreiber || '')}<br>
          Schneehöhe: ${hs || 'keine Daten'}<br>Zuwachs 24 h: ${zt ? zt + ' cm' : 'keine Daten'}<br>Wind: ${wnd || 'keine Daten'}<br>
          <small>${st.schnee?.measured_at ? 'Messung ' + fmtZeit(st.schnee.measured_at) : ''}</small>`))
        .addTo(map);
      marker.push(m);
    }
    const setStationen = (an) => marker.forEach((m) => { m.getElement().style.display = an ? '' : 'none'; });

    const sichtbar = () => {
      for (const l of ['pisten', 'routen', 'lifte']) if (map.getLayer(l)) map.setLayoutProperty(l, 'visibility', ebenen.pisten ? 'visible' : 'none');
      if (map.getLayer('snowgrid')) map.setLayoutProperty('snowgrid', 'visibility', ebenen.snowgrid ? 'visible' : 'none');
      map.setLayoutProperty('ortho', 'visibility', ebenen.ortho ? 'visible' : 'none');
      setStationen(ebenen.stationen);
      legende();
    };
    container.querySelectorAll('[data-e]').forEach((cb) => cb.addEventListener('change', () => { ebenen[cb.dataset.e] = cb.checked; sichtbar(); }));
    sichtbar();
    neuZeichnen();
  });

  const modusButtons = () => container.querySelectorAll('[data-m]').forEach((b) => b.classList.toggle('on', b.dataset.m === modus));
  container.querySelectorAll('[data-m]').forEach((b) => b.addEventListener('click', () => { modus = b.dataset.m; modusButtons(); neuZeichnen(); }));
  container.querySelectorAll('[data-p]').forEach((cb) => cb.addEventListener('change', () => {
    if (cb.checked) aktive.add(cb.dataset.p); else aktive.delete(cb.dataset.p);
    neuZeichnen();
  }));
  modusButtons();

  // Klick: Werte an dieser Stelle
  map.on('click', (ev) => {
    const { lng, lat } = ev.lngLat;
    const x = Math.floor(((mercX(lng) - mercX(w)) / (mercX(e) - mercX(w))) * g.w);
    const y = Math.floor(((mercY(lat) - mercY(n)) / (mercY(s) - mercY(n))) * g.h);
    const info = container.querySelector('#klickinfo');
    if (x < 0 || y < 0 || x >= g.w || y >= g.h) { info.textContent = 'Außerhalb des Geländeausschnitts.'; return; }
    const i = y * g.w + x;
    if (g.neigung[i] === 255) { info.textContent = 'Keine Geländedaten an dieser Stelle.'; return; }
    const sek = g.sektor[i];
    const stufe = stufeBei(g.hoehe[i], lage.baender);
    const kern = inKern(i, g, lage.probleme.filter((p) => aktive.has(p.key)));
    const rw = richtwerte[String(stufe)];
    info.innerHTML = `<b>${g.neigung[i]}°</b> steil · Hangrichtung <b>${sek <= 7 ? SEKTOR[sek] : 'eben'}</b> · ca. <b>${g.hoehe[i]} m</b> · Stufe ${stufe || '–'} in dieser Höhe<br>
      ${kern ? 'Hangrichtung und Höhe <b>im Lagebericht genannt</b>' : 'Hangrichtung/Höhe im Lagebericht nicht genannt'}${kern && rw != null && g.neigung[i] > rw ? ` · <b>steiler als Richtwert ${rw}°</b>` : ''}
      <span class="muted small">– statistische Einordnung, keine Hangbeurteilung</span>`;
  });
  return map;
}
