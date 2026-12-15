/* Smart Heating sidebar panel. No external card or helper entities required. */
const PROFILES = ["normal", "night", "comfort", "eco", "away"];
const INTEGRATION_VERSION = "0.6.0";
const PROFILE_LABELS = {schedule: "Zeitplan", normal: "Normal", night: "Nacht", comfort: "Komfort", eco: "Eco", away: "Abwesend"};
const PROFILE_COLORS = {normal: "#d79b24", night: "#5c67a9", comfort: "#bb4269", eco: "#4e9677", away: "#64859a"};
const OVERRIDE_SOURCE_LABELS = {w100: "Aqara W100", thermostat: "Thermostat / externe Änderung", manual: "Manuell gesetztes Ziel", external: "Externe Automation", presence: "Raumanwesenheit", safety: "Sicherheitsregel"};
const DAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"];
const TEMPERATURE_KEYS = ["normal_temperature", "night_temperature", "comfort_temperature", "eco_temperature", "away_temperature"];
const TEMPERATURE_LABELS = {normal_temperature: "Normal-Grundwert", night_temperature: "Nacht", comfort_temperature: "Komfort", eco_temperature: "Eco", away_temperature: "Abwesend"};
const isExternalTemperatureSource = (entity) => {
  const options = entity.attributes?.options || [];
  if (options.includes("remote_temperature")) return true;
  const label = `${entity.entity_id || ""} ${entity.attributes?.friendly_name || ""}`.toLowerCase();
  return options.includes("external") && label.includes("temperature") && (label.includes("sensor") || label.includes("source"));
};

class SmartHeatingPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: "open"});
    this.tab = "overview";
    this.selectedRoom = null;
    this.selectedDay = (new Date().getDay() + 6) % 7;
    this.lastLocalDay = this.selectedDay;
    this.modalRoom = null;
    this.modalTemperatureDraft = null;
    this.scheduleDraft = null;
    this.entityPickerDrafts = {};
    this.entityPickerQueries = {};
    this.globalSettingsDraft = null;
    this.roomSettingsDrafts = {};
    this.externalTemperatureSyncDrafts = {};
    this.w100RoomIdsDraft = null;
    this.learningRangeHours = 24;
    this.learningHistory = null;
    this.learningHistoryKey = null;
    this.learningHistoryLoading = false;
    this.learningHistoryError = null;
    this.learningHistoryLoadedAt = 0;
    this._historyRequest = 0;
    this.shadowRoot.addEventListener("click", (event) => this._click(event));
    this.shadowRoot.addEventListener("change", (event) => this._change(event));
    this.shadowRoot.addEventListener("input", (event) => this._input(event));
    this.shadowRoot.addEventListener("pointerdown", (event) => this._pointerDown(event));
    this.shadowRoot.addEventListener("pointermove", (event) => this._pointerMove(event));
    this.shadowRoot.addEventListener("pointerup", (event) => this._pointerUp(event));
    this.shadowRoot.addEventListener("pointercancel", (event) => this._pointerUp(event));
  }

  connectedCallback() {
    this._clockTimer = setInterval(() => {
      const currentDay = (new Date().getDay() + 6) % 7;
      if (currentDay !== this.lastLocalDay) {
        this.lastLocalDay = currentDay;
        this.selectedDay = currentDay;
      }
      if (this.tab === "schedule" || (this.tab === "settings" && this.temporaryNormal)) this._render();
    }, 60_000);
  }

  disconnectedCallback() {
    clearInterval(this._clockTimer);
    this._historyRequest += 1;
  }

  set hass(hass) {
    this._hass = hass;
    this._readRooms();
    this._render();
  }

  _readRooms() {
    const groups = new Map();
    const states = Object.values(this._hass?.states || {});
    for (const entity of states) {
      const a = entity.attributes || {};
      const id = a.smart_heating_room_id;
      if (!id) continue;
      if (!groups.has(id)) groups.set(id, {id, metrics: {}});
      const room = groups.get(id);
      if (a.smart_heating_metric) {
        room.metrics[a.smart_heating_metric] = entity;
        room.metricEntityIds = room.metricEntityIds || {};
        room.metricEntityIds[a.smart_heating_metric] = entity.entity_id;
        room.meta = a;
      }
      if (a.smart_heating_control) room.controlEntity = entity.entity_id;
    }
    this.rooms = [...groups.values()].map((room) => {
      const meta = room.meta || {};
      room.name = meta.room_name || "Raum";
      room.sensor = meta.room_sensor_entity;
      room.climate = meta.climate_entity;
      room.w100SetpointEntity = meta.w100_binding?.entity_id || null;
      room.w100Session = meta.temporary_target || meta.temporary_normal || null;
      room.schedule = meta.weekly_schedule || this._defaultSchedule();
      room.roomSettings = meta.room_settings || {};
      room.profileTemps = meta.profile_temperatures || {};
      room.controlEnabled = Boolean(meta.control_enabled);
      room.officePilot = Boolean(meta.room_settings?.office_pilot ?? meta.office_pilot);
      room.profile = meta.profile || "comfort";
      room.target = this._number(room.metrics.target_temperature?.state);
      room.current = this._number(room.metrics.current_temperature?.state);
      room.thermostatCurrent = this._number(meta.thermostat_local_temperature);
      room.sensorDifference = this._number(meta.external_sensor_minus_thermostat_c);
      room.externalHeatingRequestEntity = meta.external_heating_request_entity || null;
      room.externalHeatingTargetEntity = meta.external_heating_target_entity || null;
      room.externalHeatingStatus = meta.external_heating_request_status || "not_configured";
      room.demand = room.metrics.demand?.state === "True" || room.metrics.demand?.state === "true" || room.metrics.demand?.state === "on";
      room.decision = room.metrics.decision?.state || "Noch keine Daten";
      room.overrideSource = meta.override_source;
      room.overrideExpires = meta.override_expires_at;
      room.windowBlocked = Boolean(meta.window_blocked);
      room.masterBlocked = Boolean(meta.master_heating_blocked);
      room.outdoorBlocked = Boolean(meta.outdoor_heating_blocked);
      room.householdAway = Boolean(meta.household_away);
      room.roomUnoccupied = Boolean(meta.room_unoccupied);
      return room;
    });
    if (this.globalSettingsDraft && this.rooms.length && this.rooms.every((room) => Object.entries(this.globalSettingsDraft).every(([key, value]) => Number(room.profileTemps[key]) === Number(value)))) this.globalSettingsDraft = null;
    for (const [roomId, draft] of Object.entries(this.roomSettingsDrafts)) {
      const savedRoom = this.rooms.find((room) => room.id === roomId);
      if (savedRoom && Object.entries(draft).every(([key, value]) => Number(savedRoom.roomSettings[key]) === Number(value))) delete this.roomSettingsDrafts[roomId];
    }
    this.personEntities = states.filter((entity) => entity.entity_id.startsWith("person."));
    this.binarySensorEntities = states.filter((entity) => entity.entity_id.startsWith("binary_sensor."));
    this.householdPresenceEntities = states.find((entity) => entity.attributes?.household_presence_entities)?.attributes.household_presence_entities || [];
    const globalMeta = states.find((entity) => entity.attributes?.w100_binding)?.attributes;
    this.w100Binding = globalMeta?.w100_binding || {entity_id: null, room_ids: []};
    this.globalSafety = states.find((entity) => entity.attributes?.global_safety_settings)?.attributes.global_safety_settings || {};
    if (!Array.isArray(this.w100Binding.room_ids)) this.w100Binding.room_ids = [];
    this.temporaryNormal = globalMeta?.temporary_normal || null;
    this.climateEntities = states.filter((entity) => entity.entity_id.startsWith("climate."));
    this.numberEntities = states.filter((entity) => entity.entity_id.startsWith("input_number."));
    this.temperatureInputEntities = states.filter((entity) => {
      const id = entity.entity_id || "";
      const attrs = entity.attributes || {};
      const unitOk = ["°C", "C", "℃"].includes(attrs.unit_of_measurement);
      return unitOk && ((id.startsWith("number.") && attrs.device_class === "temperature") || (id.startsWith("input_number.") && [undefined, null, "temperature"].includes(attrs.device_class)));
    });
    this.temperatureSourceSelectEntities = states.filter((entity) => (entity.entity_id || "").startsWith("select.") && isExternalTemperatureSource(entity));
    this.masterEntities = states.filter((entity) => ["input_boolean.", "switch.", "binary_sensor."].some((prefix) => entity.entity_id.startsWith(prefix)));
    this.outdoorEntities = states.filter((entity) => entity.entity_id.startsWith("sensor.") && entity.attributes?.device_class === "temperature" && ["°C", "C", "℃"].includes(entity.attributes?.unit_of_measurement));
    if (this.w100RoomIdsDraft === null) this.w100RoomIdsDraft = [...this.w100Binding.room_ids];
    if (!this.selectedRoom || !this.rooms.some((r) => r.id === this.selectedRoom)) this.selectedRoom = this.rooms[0]?.id || null;
    this.profileSelect = states.find((e) => e.attributes?.smart_heating_global_profile)?.entity_id;
    if (this.scheduleDraft?.roomId) {
      const savedRoom = this.rooms.find((room) => room.id === this.scheduleDraft.roomId);
      if (savedRoom && this.scheduleDraft.pending && JSON.stringify(savedRoom.schedule) === JSON.stringify(this.scheduleDraft.schedule)) {
        this.scheduleDraft.pending = false;
        this.scheduleDraft.dirty = false;
      }
      if (savedRoom && !this.scheduleDraft.dirty) this.scheduleDraft.schedule = structuredClone(savedRoom.schedule);
    }
  }

  _number(value) {
    const number = Number(value);
    return Number.isFinite(number) ? number : null;
  }

  _defaultSchedule() {
    return Object.fromEntries(DAYS.map((_, day) => [String(day), [{start: "00:00", profile: "comfort"}]]));
  }

  _esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (char) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;"})[char]);
  }

  _entityPicker(key, entities, selected, placeholder) {
    const chosen = new Set(this.entityPickerDrafts[key] || selected || []);
    const sorted = [...entities].sort((a, b) => {
      const nameA = (a.attributes?.friendly_name || a.entity_id).toLocaleLowerCase();
      const nameB = (b.attributes?.friendly_name || b.entity_id).toLocaleLowerCase();
      return nameA.localeCompare(nameB, "de");
    });
    const chips = [...chosen].map((id) => {
      const entity = entities.find((item) => item.entity_id === id);
      const name = entity?.attributes?.friendly_name || id;
      return `<button type="button" class="entity-chip" data-action="remove-picker-item" data-picker-key="${this._esc(key)}" data-entity-id="${this._esc(id)}" title="${this._esc(name)} entfernen">${this._esc(name)} <span aria-hidden="true">×</span></button>`;
    }).join("");
    const query = (this.entityPickerQueries[key] || "").trim().toLocaleLowerCase();
    const rows = sorted.map((entity) => {
      const name = entity.attributes?.friendly_name || entity.entity_id;
      const searchText = `${name} ${entity.entity_id}`.toLocaleLowerCase();
      return `<label class="entity-option" data-entity-option data-search-text="${this._esc(searchText)}" ${query && !searchText.includes(query) ? "hidden" : ""}><input type="checkbox" value="${this._esc(entity.entity_id)}" data-picker-option="${this._esc(key)}" ${chosen.has(entity.entity_id) ? "checked" : ""}><span><b>${this._esc(name)}</b><small>${this._esc(entity.entity_id)}</small></span></label>`;
    }).join("");
    return `<div class="entity-picker" data-entity-picker="${this._esc(key)}"><div class="picker-top"><span data-picker-count>${chosen.size} ausgewählt</span><input type="search" data-picker-search="${this._esc(key)}" data-focus-key="picker-${this._esc(key)}" value="${this._esc(this.entityPickerQueries[key] || "")}" placeholder="${this._esc(placeholder)}" autocomplete="off"></div><div class="entity-chips" data-picker-chips>${chips || `<span class="picker-empty">Noch nichts ausgewählt</span>`}</div><div class="entity-options" role="group" aria-label="${this._esc(placeholder)}">${rows || `<div class="picker-empty">Keine passenden Entitäten gefunden.</div>`}<div class="picker-empty" data-picker-no-match hidden>Keine Treffer. Prüfe den Suchbegriff.</div></div></div>`;
  }

  _refreshPickerSummary(key) {
    const picker = this.shadowRoot.querySelector(`[data-entity-picker="${CSS.escape(key)}"]`);
    if (!picker) return;
    const selected = [...picker.querySelectorAll(`[data-picker-option="${CSS.escape(key)}"]:checked`)];
    this.entityPickerDrafts[key] = selected.map((input) => input.value);
    const count = picker.querySelector("[data-picker-count]");
    if (count) count.textContent = `${selected.length} ausgewählt`;
    const chips = picker.querySelector("[data-picker-chips]");
    if (chips) chips.innerHTML = selected.length ? selected.map((input) => {
      const label = input.closest(".entity-option").querySelector("b")?.textContent || input.value;
      return `<button type="button" class="entity-chip" data-action="remove-picker-item" data-picker-key="${this._esc(key)}" data-entity-id="${this._esc(input.value)}" title="${this._esc(label)} entfernen">${this._esc(label)} <span aria-hidden="true">×</span></button>`;
    }).join("") : `<span class="picker-empty">Noch nichts ausgewählt</span>`;
  }

  _fmt(value) {
    return value == null ? "—" : `${value.toFixed(1).replace(".", ",")} °C`;
  }

  _selected() { return this.rooms.find((room) => room.id === this.selectedRoom); }

  _render() {
    const focused = this.shadowRoot.activeElement;
    const focusKey = focused?.dataset?.focusKey;
    const caret = focused && "selectionStart" in focused ? focused.selectionStart : null;
    const room = this._selected();
    const stateMode = this._hass?.states?.[this.profileSelect]?.state || "schedule";
    this.shadowRoot.innerHTML = `<style>${this._styles()}</style>
      <main class="page">
        <header class="top"><div class="brand"><div class="brand-icon">♨</div><div><div class="eyebrow">SMART HEATING</div><h1>Heizung</h1></div></div><a class="home-button" href="/" aria-label="Zur Home-Assistant-Startseite">← Zur Startseite</a><div class="top-right"><span class="version-badge">v${INTEGRATION_VERSION}</span><span class="live-dot"></span><span>${this.rooms.length} ${this.rooms.length === 1 ? "Raum" : "Räume"}</span></div></header>
        <nav class="tabs"><button data-action="tab" data-tab="overview" class="${this.tab === "overview" ? "active" : ""}">Übersicht</button><button data-action="tab" data-tab="schedule" class="${this.tab === "schedule" ? "active" : ""}">Wochenplan</button><button data-action="tab" data-tab="learning" class="${this.tab === "learning" ? "active" : ""}">Lernen & Verlauf</button><button data-action="tab" data-tab="settings" class="${this.tab === "settings" ? "active" : ""}">Profile & Temperaturen</button></nav>
        ${this.rooms.length ? this._content(room, stateMode) : `<section class="empty"><div class="empty-icon">♨</div><h2>Noch keine Räume eingerichtet</h2><p>Lege unter <b>Einstellungen → Geräte & Dienste → Integration hinzufügen</b> zuerst den Raum an, den du als Pilot übernehmen möchtest. Dort ordnest du die Geräte und Sensoren zu.</p></section>`}
        ${this.modalRoom ? this._modal(this.rooms.find((item) => item.id === this.modalRoom), stateMode) : ""}
        <div class="toast" aria-live="polite"></div>
      </main>`;
    if (focusKey) {
      const next = this.shadowRoot.querySelector(`[data-focus-key="${CSS.escape(focusKey)}"]`);
      next?.focus();
      if (caret !== null) next?.setSelectionRange?.(caret, caret);
    }
    const dialog = this.shadowRoot.querySelector(".detail-dialog");
    if (dialog) {
      dialog.addEventListener("cancel", (event) => {
        event.preventDefault();
        this.modalRoom = null;
        this.modalTemperatureDraft = null;
        this._render();
      });
      dialog.addEventListener("click", (event) => {
        if (event.target !== dialog) return;
        this.modalRoom = null;
        this.modalTemperatureDraft = null;
        dialog.close();
        this._render();
      });
      if (!dialog.open) dialog.showModal();
    }
  }

  _content(room, mode) {
    if (this.tab === "schedule") return this._scheduleView(room);
    if (this.tab === "learning") return this._learningView(room);
    if (this.tab === "settings") return this._settingsView(room, mode);
    return this._overviewView(mode);
  }

  _overviewView(mode) {
    const currentProfile = PROFILE_LABELS[mode] || "Zeitplan";
    return `<section class="hero"><div><div class="eyebrow">HAUSWEITES PROFIL</div><h2>${currentProfile}</h2><p>${mode === "schedule" ? "Jeder Raum folgt seinem eigenen Wochenplan." : "Dieses Profil übersteuert die Wochenpläne in allen Räumen."}</p></div><div class="mode-buttons">${["schedule", ...PROFILES].map((p) => `<button data-action="profile" data-profile="${p}" class="mode-chip ${mode === p ? "chosen" : ""}"><i style="--color:${PROFILE_COLORS[p] || "#55b7af"}"></i>${PROFILE_LABELS[p]}</button>`).join("")}</div></section>
      <section class="section-heading"><div><div class="eyebrow">DEINE RÄUME</div><h2>Raumübersicht</h2></div><button class="text-button" data-action="tab" data-tab="settings">Temperaturen einstellen ↗</button></section>
      <div class="rooms-grid">${this.rooms.map((item) => this._roomCard(item)).join("")}</div>`;
  }

  _roomCard(room) {
    const activeOverride = Boolean(room.overrideSource);
    const statusText = room.masterBlocked ? "Zentrale Heizsperre aktiv" : room.windowBlocked ? "Fenster offen / Kontakt nicht verfügbar" : room.outdoorBlocked ? "Außentemperatur zu hoch / Sensor prüfen" : room.householdAway ? "Alle ausgewählten Personen abwesend" : room.roomUnoccupied ? "Raum unbelegt" : activeOverride ? "Manuell" : PROFILE_LABELS[room.profile] || room.profile;
    return `<article class="room-card ${room.officePilot ? "pilot" : ""}" data-action="room" data-room="${this._esc(room.id)}">
      <div class="card-head"><div class="room-mark">${room.officePilot ? "⌂" : "◌"}</div><div class="room-title"><h3>${this._esc(room.name)}</h3><span>${room.officePilot ? "PILOTRAUM" : "RAUM"}</span></div><button class="switch ${room.controlEnabled ? "on" : ""}" title="Regelung ${room.controlEnabled ? "aktiv" : "inaktiv"}" data-action="toggle" data-room="${this._esc(room.id)}"><i></i></button></div>
      <div class="temperatures"><div><span>RAUM</span><strong>${this._fmt(room.current)}</strong></div><div class="divider"></div><div><span>ZIEL</span><strong>${this._fmt(room.target)}</strong></div></div>
      <div class="card-foot"><span class="status ${room.demand ? "heating" : "idle"}"><i></i>${room.demand ? "Heizbedarf" : "Kein Heizbedarf"}</span><span>${this._esc(statusText)}</span><button class="room-open" type="button" data-action="room" data-room="${this._esc(room.id)}">Details öffnen ↗</button></div>
    </article>`;
  }

  _scheduleView(room) {
    const schedule = this.scheduleDraft?.roomId === room.id ? this.scheduleDraft.schedule : room.schedule;
    const stages = schedule[String(this.selectedDay)] || [{start: "00:00", profile: "comfort"}];
    const times = stages.map((s) => this._minutes(s.start));
    const sourceDays = DAYS.map((day, i) => `<option value="${i}">${day}</option>`).join("");
    const now = new Date();
    const nowDay = (now.getDay() + 6) % 7;
    const nowMinutes = now.getHours() * 60 + now.getMinutes();
    const nowMarker = nowDay === this.selectedDay ? `<div class="now-marker ${nowMinutes > 1260 ? "near-end" : ""}" style="left:${nowMinutes / 1440 * 100}%" title="Jetzt ${now.toLocaleTimeString("de-DE", {hour:"2-digit", minute:"2-digit"})}"><span>${now.toLocaleTimeString("de-DE", {hour:"2-digit", minute:"2-digit"})}</span></div>` : "";
    return `<section class="page-intro"><div><div class="eyebrow">SHC-ÄHNLICHER ZEITPLAN</div><h2>Wochenplan</h2><p>Jede Uhrzeit startet ein Profil bis zum nächsten Eintrag. Der letzte Abschnitt läuft bis 00:00 des Folgetags.</p></div><label class="room-picker">Raum<select data-action="select-room">${this.rooms.map((item) => `<option value="${this._esc(item.id)}" ${item.id === room.id ? "selected" : ""}>${this._esc(item.name)}</option>`).join("")}</select></label></section>
      <div class="day-tabs">${DAYS.map((day, i) => `<button data-action="day" data-day="${i}" class="${i === this.selectedDay ? "active" : ""}">${day.slice(0, 2)}</button>`).join("")}</div>
      <section class="schedule-card"><div class="schedule-title"><div><h3>${DAYS[this.selectedDay]}</h3><span>${stages.length} ${stages.length === 1 ? "Zeitstufe" : "Zeitstufen"}</span></div><button class="save-button" data-action="save-schedule" data-room="${this._esc(room.id)}">Änderungen speichern</button></div>
      <div class="copy-day"><div><b>Tagesplan übernehmen</b><span>Kopiere diesen Tag einzeln oder auf alle Wochentage. Änderungen gelten erst nach „Änderungen speichern“.</span></div><div><select aria-label="Quelltag auswählen" data-copy-source-day><option value="">Tag auswählen …</option>${DAYS.map((day, i) => i === this.selectedDay ? "" : `<option value="${i}">${day}</option>`).join("")}</select><button class="text-button" data-action="copy-day">Auf diesen Tag übernehmen</button><button class="text-button" data-action="copy-all-days" title="Kopiert den ausgewählten Tagesplan in den Entwurf aller Wochentage">Auf alle Tage kopieren</button></div></div>
      <div class="timeline">${stages.map((stage, i) => {const left = (times[i] / 1440) * 100; const right = ((times[i + 1] ?? 1440) / 1440) * 100; return `<div class="segment" style="left:${left}%;width:${right-left}%;--color:${PROFILE_COLORS[stage.profile]}"><span>${PROFILE_LABELS[stage.profile]}</span></div>`;}).join("")}${nowMarker}${stages.map((stage, i) => `<div class="tick ${i === 0 ? "locked" : ""}" data-drag-index="${i}" style="left:${(times[i] / 1440) * 100}%" title="${stage.start}"></div>`).join("")}</div><div class="timeline-labels"><span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>24:00</span></div>
      <div class="stage-labels"><span></span><span>AB</span><span>BIS</span><span>PROFIL</span><span></span></div>
      <div class="stages">${stages.map((stage, i) => `<div class="stage-row"><i class="profile-dot" style="--color:${PROFILE_COLORS[stage.profile]}"></i><input aria-label="Startzeit" type="time" step="300" value="${stage.start}" data-stage-time="${i}" data-focus-key="stage-${i}-time" ${i === 0 ? "disabled" : ""}><span class="until">→ ${this._esc(stages[i + 1]?.start || "24:00")}</span><select data-stage-profile="${i}" data-focus-key="stage-${i}-profile">${PROFILES.map((profile) => `<option value="${profile}" ${stage.profile === profile ? "selected" : ""}>${PROFILE_LABELS[profile]}</option>`).join("")}</select><button class="icon-button danger" data-action="remove-stage" data-index="${i}" aria-label="Zeitstufe löschen" ${i === 0 || stages.length === 1 ? "disabled" : ""}>×</button></div>`).join("")}</div>
      <button class="add-button" data-action="add-stage">＋ Zeitstufe hinzufügen</button><div class="hint">Du kannst pro Tag beliebig viele Stufen festlegen. Jede Stufe beginnt zur eingestellten Uhrzeit.</div></section>
      <section class="schedule-note"><span class="note-icon">◷</span><div><b>Der Zeitplan folgt automatisch</b><p>Ein manuell eingestelltes Profil gilt hausweit, bis du wieder „Zeitplan“ wählst. Raumänderungen übersteuern den Plan nur bis zum Ablauf der manuellen Änderung.</p></div></section>`;
  }

  _ensureLearningHistory(room) {
    const key = `${room.id}:${this.learningRangeHours}`;
    if (this.learningHistoryKey !== key) {
      this._historyRequest += 1;
      this.learningHistory = null;
      this.learningHistoryLoading = false;
      this.learningHistoryLoadedAt = 0;
    }
    if (this.learningHistoryLoading || (this.learningHistoryKey === key && this.learningHistory !== null && Date.now() - this.learningHistoryLoadedAt < 300_000)) return;
    if (!this._hass?.callWS) {
      this.learningHistoryKey = key;
      this.learningHistory = {};
      this.learningHistoryError = "Diese Home-Assistant-Oberfläche unterstützt keine Verlaufsabfrage.";
      this.learningHistoryLoadedAt = Date.now();
      return;
    }
    const ids = ["current_temperature", "target_temperature", "demand", "warmup_rate", "residual_heat"].map((metric) => room.metricEntityIds?.[metric]).filter(Boolean);
    this.learningHistoryKey = key;
    this.learningHistoryError = null;
    if (!ids.length) {
      this.learningHistory = {};
      this.learningHistoryError = "Für diesen Raum wurden keine Diagnose-Entitäten gefunden.";
      this.learningHistoryLoadedAt = Date.now();
      return;
    }
    this.learningHistoryLoading = true;
    this.learningHistoryError = null;
    const request = ++this._historyRequest;
    const end = new Date();
    const start = new Date(end.getTime() - this.learningRangeHours * 3600_000);
    this._hass.callWS({type:"history/history_during_period", start_time:start.toISOString(), end_time:end.toISOString(), entity_ids:ids, minimal_response:true, no_attributes:true, significant_changes_only:false, include_start_time_state:true}).then((result) => {
      if (request !== this._historyRequest) return;
      this.learningHistory = result || {};
      this.learningHistoryLoading = false;
      this.learningHistoryLoadedAt = Date.now();
      this._render();
    }).catch((error) => {
      if (request !== this._historyRequest) return;
      this.learningHistoryError = error?.message || "Verlauf konnte nicht geladen werden.";
      this.learningHistory = {};
      this.learningHistoryLoading = false;
      this.learningHistoryLoadedAt = Date.now();
      this._render();
    });
  }

  _learningView(room) {
    const key = `${room.id}:${this.learningRangeHours}`;
    if (this.learningHistoryKey !== key) { this.learningHistoryKey = null; this.learningHistory = null; }
    const series = (metric) => {
      const id = room.metricEntityIds?.[metric];
      const entries = id ? (this.learningHistory?.[id] || []) : [];
      return entries.map((entry) => ({t:Number(entry.lu ?? entry.lc) * 1000, v:metric === "demand" ? String(entry.s) : this._number(entry.s)})).filter((point) => Number.isFinite(point.t) && point.v !== null).sort((a,b)=>a.t-b.t);
    };
    const temp = series("current_temperature");
    const target = series("target_temperature");
    const warmupSeries = series("warmup_rate");
    const residualSeries = series("residual_heat");
    const demand = series("demand");
    const historyReady = !this.learningHistoryLoading && this.learningHistory !== null && this.learningHistoryKey === key;
    const svg = historyReady && temp.length ? this._learningChart(temp, target, demand) : "";
    const learningChart = historyReady && (warmupSeries.length || residualSeries.length) ? this._learningMetricChart(warmupSeries, residualSeries) : "";
    const samples = this._number(room.metrics.current_temperature?.attributes?.learning_samples) ?? 0;
    const learningMeta = room.metrics.current_temperature?.attributes || {};
    const warmupSamples = Number(learningMeta.learning_warmup_samples) || 0;
    const residualSamples = Number(learningMeta.learning_residual_samples) || 0;
    const rejectedSamples = Number(learningMeta.learning_rejected_samples) || 0;
    const qualityLabel = {insufficient: "Noch nicht ausreichend", developing: "Im Aufbau", many_observations: "Viele Beobachtungen"};
    const warmup = this._number(room.metrics.warmup_rate?.state);
    const residual = this._number(room.metrics.residual_heat?.state);
    const status = this.learningHistoryLoading ? "Verlauf wird geladen …" : this.learningHistoryError ? "Recorder-Verlauf konnte nicht geladen werden." : !historyReady ? "Verlauf wird geladen …" : !temp.length ? "Für diesen Zeitraum ist keine Temperaturhistorie vorhanden. Prüfe, ob die Raumtemperatur im Recorder gespeichert wird." : `${temp.length} Temperaturänderungen im Zeitraum. Sonne, Personen oder andere Wärmequellen können die Lernwerte beeinflussen.`;
    return `<section class="page-intro"><div><div class="eyebrow">RAUMWEISE AUSWERTUNG</div><h2>Lernen & Verlauf</h2><p>Temperatur und Ziel vergleichen, Heizphasen erkennen und die Schätzung des Raums beobachten.</p></div><label class="room-picker">Raum<select data-action="select-room">${this.rooms.map((item) => `<option value="${this._esc(item.id)}" ${item.id === room.id ? "selected" : ""}>${this._esc(item.name)}</option>`).join("")}</select></label></section>
      <section class="settings-panel"><div class="learning-head"><div><h3>${this._esc(room.name)} · Temperaturverlauf</h3><p>Aufgezeichnete Raumtemperatur und berechnetes Ziel.</p></div><label class="room-picker">Zeitraum<select data-action="learning-range"><option value="24" ${this.learningRangeHours === 24 ? "selected" : ""}>Letzte 24 Stunden</option><option value="168" ${this.learningRangeHours === 168 ? "selected" : ""}>Letzte 7 Tage</option></select></label></div>
      <div class="learning-chart">${this.learningHistoryLoading ? `<div class="chart-empty">Verlauf wird geladen …</div>` : svg || `<div class="chart-empty">${this._esc(status)}</div>`}</div>
      ${svg ? `<div class="chart-legend"><span><i class="legend-temp"></i>Raumtemperatur</span><span><i class="legend-target"></i>Zieltemperatur</span><span><i class="legend-demand"></i>Heizbedarf</span></div>` : ""}<div class="hint">${this._esc(status)}</div></section>
      <section class="settings-panel"><div class="panel-heading"><div><h3>Lernwerte im Verlauf</h3><p>So haben sich die gespeicherten Schätzwerte im ausgewählten Zeitraum verändert.</p></div></div><div class="learning-chart compact-chart">${learningChart || `<div class="chart-empty">Noch keine aufgezeichneten Änderungen an den Lernwerten. Sobald die Schätzung aktualisiert und im Recorder gespeichert wird, erscheint sie hier.</div>`}</div><div class="chart-legend"><span><i class="legend-temp"></i>Aufwärmrate · °C/h</span><span><i class="legend-target"></i>Nachwärme · °C</span></div></section>
      <section class="learning-metrics"><article><span>Gelernte Aufwärmrate</span><b>${warmup == null ? "—" : `${warmup} °C/h`}</b></article><article><span>Aufwärmproben · ${qualityLabel[learningMeta.learning_warmup_quality] || qualityLabel.insufficient}</span><b>${warmupSamples}</b></article><article><span>Geschätzte Nachwärme</span><b>${residual == null ? "—" : `${residual} °C`}</b></article><article><span>Nachwärmeproben · ${qualityLabel[learningMeta.learning_residual_quality] || qualityLabel.insufficient}</span><b>${residualSamples}</b></article><article><span>Verworfene Proben</span><b>${rejectedSamples}</b></article><article><span>Lernbeobachtungen gesamt</span><b>${samples}</b></article></section>
      <section class="schedule-note"><span class="note-icon">ⓘ</span><div><b>So liest du die Werte</b><p>Die Probenzahlen zeigen die Datenmenge, keine Garantie für die Regelgüte. Die bisherige Heizanforderung dient als Näherung für Heizbetrieb; ein tatsächliches Ventil-/Heizsignal ist noch nicht angebunden. Der Regler lernt nur bei aktiver Steuerung und setzt die Probe bei Fensteröffnung, Sensorfehler, Abwesenheit, manueller Änderung oder W100-Eingriff zurück. Für Vorheizen werden mindestens drei gültige Aufwärmproben verlangt; bis dahin gilt die sichere Grundregelung.</p></div></section>`;
  }

  _learningChart(temp, target, demand) {
    const end = Date.now(), start = end - this.learningRangeHours * 3600_000;
    const values = [...temp, ...target].map((point)=>point.v);
    let min = Math.floor(Math.min(...values) - 0.5), max = Math.ceil(Math.max(...values) + 0.5);
    if (max - min < 2) { min -= 1; max += 1; }
    const x = (time) => 56 + Math.max(0, Math.min(1, (time - start) / (end - start))) * 724;
    const y = (value) => 218 - (value - min) / (max - min) * 178;
    const path = (points) => points.map((point,index)=>`${index ? "L" : "M"}${x(point.t).toFixed(1)},${y(point.v).toFixed(1)}`).join(" ");
    const heating = demand.filter((point) => ["on", "true", "True", "1"].includes(String(point.v)));
    const isolatedPoints = (points, className) => points.length === 1 ? `<circle cx="${x(points[0].t)}" cy="${y(points[0].v)}" r="4" class="${className}"/>` : "";
    const grid = Array.from({length:5},(_,i)=>{const value=max-(max-min)*i/4, py=y(value);return `<line x1="56" x2="780" y1="${py}" y2="${py}" class="chart-grid"/><text x="48" y="${py+4}" text-anchor="end" class="chart-label">${value.toFixed(1)}°</text>`;}).join("");
    const labels = Array.from({length:5},(_,i)=>{const time=start+(end-start)*i/4, px=x(time);return `<text x="${px}" y="244" text-anchor="${i===0?"start":i===4?"end":"middle"}" class="chart-label">${new Date(time).toLocaleTimeString("de-DE",{hour:"2-digit",minute:"2-digit"})}${this.learningRangeHours>24?`<tspan x="${px}" dy="12">${new Date(time).toLocaleDateString("de-DE",{day:"2-digit",month:"2-digit"})}</tspan>`:""}</text>`;}).join("");
    const demandRects = heating.map((point)=>{const index=demand.indexOf(point), next=demand[index+1]?.t ?? end;return `<rect x="${x(point.t)}" y="${y(min)+7}" width="${Math.max(1,x(next)-x(point.t))}" height="6" rx="3" class="demand-band"/>`;}).join("");
    return `<svg viewBox="0 0 800 265" role="img" aria-label="Raumtemperatur und Zieltemperatur im Zeitverlauf">${grid}${demandRects}${target.length?`<path d="${path(target)}" class="chart-target"/>${isolatedPoints(target,"target-point")}`:""}<path d="${path(temp)}" class="chart-temp"/>${isolatedPoints(temp,"temp-point")}${labels}</svg>`;
  }

  _learningMetricChart(warmup, residual) {
    const end=Date.now(), start=end-this.learningRangeHours*3600_000;
    const x=(time)=>56+Math.max(0,Math.min(1,(time-start)/(end-start)))*724;
    const line=(points, top, color)=>{
      if (!points.length) return "";
      const values=points.map((point)=>point.v), min=Math.min(...values), max=Math.max(...values), span=Math.max(max-min,0.2);
      const y=(value)=>top+66-(value-min)/span*56;
      const d=points.map((point,index)=>`${index?"L":"M"}${x(point.t).toFixed(1)},${y(point.v).toFixed(1)}`).join(" ");
      const dots=points.map((point)=>`<circle cx="${x(point.t)}" cy="${y(point.v)}" r="2.5" fill="${color}"/>`).join("");
      return `<path d="${d}" fill="none" stroke="${color}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>${dots}`;
    };
    return `<svg viewBox="0 0 800 170" role="img" aria-label="Entwicklung der gelernten Aufwärmrate und Nachwärme"><line x1="56" x2="780" y1="86" y2="86" class="chart-grid"/><text x="48" y="42" text-anchor="end" class="chart-label">Aufwärmrate</text><text x="48" y="126" text-anchor="end" class="chart-label">Nachwärme</text>${line(warmup,8,"#56c2b5")}${line(residual,92,"#e6ad58")}<text x="780" y="42" text-anchor="end" class="chart-label">${warmup.length?`${warmup[warmup.length-1].v.toFixed(2)} °C/h`:"keine Werte"}</text><text x="780" y="126" text-anchor="end" class="chart-label">${residual.length?`${residual[residual.length-1].v.toFixed(2)} °C`:"keine Werte"}</text></svg>`;
  }

  _settingsView(room, mode) {
    const temps = room?.profileTemps || {};
    const roomSettings = room?.roomSettings || {};
    const globalInputs = TEMPERATURE_KEYS.map((key) => `<label class="setting-card"><span class="setting-color" style="--color:${PROFILE_COLORS[key.replace("_temperature", "")]}"></span><span><b>${TEMPERATURE_LABELS[key]}</b><small>${PROFILE_LABELS[key.replace("_temperature", "")]}</small></span><input type="number" min="5" max="30" step="0.5" value="${this._esc(this.globalSettingsDraft?.[key] ?? temps[key] ?? 20)}" data-global-setting="${key}" data-focus-key="global-${key}"><em>°C</em></label>`).join("");
    const masterOptions = [...(this.masterEntities || [])].sort((a,b)=>(a.attributes?.friendly_name || a.entity_id).localeCompare(b.attributes?.friendly_name || b.entity_id, "de"));
    const outdoorOptions = [...(this.outdoorEntities || [])].sort((a,b)=>(a.attributes?.friendly_name || a.entity_id).localeCompare(b.attributes?.friendly_name || b.entity_id, "de"));
    const entityOptions = (items, selected, emptyLabel) => `<option value="">${emptyLabel}</option>${items.map((entity) => `<option value="${this._esc(entity.entity_id)}" ${entity.entity_id === selected ? "selected" : ""}>${this._esc(entity.attributes?.friendly_name || entity.entity_id)}</option>`).join("")}`;
    const safetySettings = `<section class="settings-panel"><div class="panel-heading"><div><h3>Zentrale Heizsperren</h3><p>Diese Einstellungen gelten für alle Räume. „An“ am Hauptschalter gibt die Heizung frei; „Aus“ sperrt sie. Der Ventilschutz bleibt unabhängig davon.</p></div><button class="save-button" data-action="save-global">Einstellungen speichern</button></div><div class="room-settings-grid safety-grid"><label><span>Heizung-Hauptschalter</span><select data-global-safety="master_off_entity">${entityOptions(masterOptions, this.globalSafety.master_off_entity, "Nicht verwenden")}</select><small>Bei „Aus“ oder unbekanntem Zustand wird die Regelung vorsichtshalber gesperrt.</small></label><label><span>Außentemperaturfühler</span><select data-global-safety="outdoor_temperature_sensor">${entityOptions(outdoorOptions, this.globalSafety.outdoor_temperature_sensor, "Nicht verwenden")}</select><small>Bei fehlendem oder ungültigem Messwert greift die Außensperre vorsichtshalber.</small></label><label><span>Heizsperre ab Außentemperatur</span><div><input type="number" min="5" max="35" step="0.5" value="${this._esc(this.globalSafety.outdoor_heating_cutoff ?? 18)}" data-global-safety="outdoor_heating_cutoff"><em>°C</em></div></label></div></section>`;
    const roomFields = [
      ["idle_temperature", "Sicherheitsziel bei Sensorfehler / Sperre", 5, 25, 0.5],
      ["hysteresis", "Schalthysterese", 0.1, 2, 0.1],
      ["overshoot_limit", "Nachwärme-Ausgleich max.", 0, 2, 0.1],
      ["preheat_max_hours", "Vorheizen max.", 0, 4, 0.25],
      ["override_ttl_minutes", "Manuelle Änderung läuft ab (Min.)", 5, 1440, 5],
      ["presence_timeout_minutes", "Raum gilt nach Inaktivität als leer (Min.)", 1, 240, 1],
    ];
    const w100Options = [...(this.climateEntities || []), ...(this.numberEntities || [])].sort((a,b)=>(a.attributes?.friendly_name || a.entity_id).localeCompare(b.attributes?.friendly_name || b.entity_id, "de"));
    const w100EntityId = this.w100Binding?.entity_id || "";
    const w100Scope = (this.w100RoomIdsDraft || []).length ? "selected" : "all";
    const w100Rooms = this.rooms.map((item) => `<label class="w100-room"><input type="checkbox" data-w100-room="${this._esc(item.id)}" ${(this.w100RoomIdsDraft || []).includes(item.id) ? "checked" : ""}><span>${this._esc(item.name)}</span></label>`).join("");
    const activeTemp = this.temporaryNormal && Date.parse(this.temporaryNormal.expires_at) > Date.now();
    const tempState = activeTemp ? `Vorübergehender Wert: <b>${this._esc(this.temporaryNormal.temperature)} °C</b> · zurück um ${this._esc(new Date(this.temporaryNormal.expires_at).toLocaleTimeString("de-DE", {hour:"2-digit", minute:"2-digit"}))}` : "Kein zeitweiser W100-Wert aktiv.";
    const externalSyncStatus = {disabled:"Aus", target_not_configured:"Temperatureingang fehlt", sensor_unavailable:"Raumfühler nicht verfügbar", safety_paused:"Wegen globaler Heizsperre pausiert", target_unavailable:"Temperatureingang nicht verfügbar", sensor_unit_invalid:"Raumfühler ist nicht in °C", target_unit_invalid:"Temperatureingang ist nicht in °C", target_not_temperature:"Entity ist kein Temperatureingang", outside_target_range:"Messwert liegt außerhalb des Eingangsbereichs", already_current:"Wert ist aktuell", write_failed:"Schreiben fehlgeschlagen", value_invalid:"Ungültiger Messwert", source_not_found_synchronized:"Wert geschrieben; passende externe Thermostat-Quellenauswahl wurde nicht gefunden",source_not_found_already_current:"Eingang aktuell; passende externe Thermostat-Quellenauswahl wurde nicht gefunden",source_unconfigured_synchronized:"Wert synchronisiert; externe Quelle am Thermostat noch auswählen", source_ready_synchronized:"Externe Temperatur wird verwendet", source_selected_synchronized:"Externe Temperaturquelle aktiviert und synchronisiert", source_switch_pending_synchronized:"Quellenauswahl wird noch übernommen; Wert synchronisiert", source_select_failed_synchronized:"Quellenauswahl fehlgeschlagen; Wert wurde geschrieben", source_select_unavailable_synchronized:"Quellenauswahl nicht verfügbar; Wert wurde geschrieben", source_option_unsupported_synchronized:"Externe Auswahl nicht unterstützt; Wert wurde geschrieben", source_unconfigured_already_current:"Eingang aktuell; externe Quelle am Thermostat noch auswählen", source_ready_already_current:"Externe Quelle aktiv; Temperaturwert bereits aktuell", source_selected_already_current:"Externe Quelle aktiviert; Temperaturwert bereits aktuell", source_switch_pending_already_current:"Quellenauswahl wird noch übernommen", source_select_failed_already_current:"Quellenauswahl fehlgeschlagen", source_select_unavailable_already_current:"Quellenauswahl nicht verfügbar", source_option_unsupported_already_current:"Externe Auswahl nicht unterstützt"}[room.metrics.current_temperature?.attributes?.external_temperature_sync_status] || "Noch nicht geprüft";
    const externalRequestStatus = {not_configured:"Nicht eingerichtet", signal_unavailable:"Signal nicht verfügbar – wird ignoriert", inactive:"Inaktiv – Zeitplan/Profil gilt", target_unavailable_or_invalid:"Signal aktiv, aber Zielwert fehlt oder ist ungültig", active:"Aktiv – externes Raumziel wird verwendet"}[room.externalHeatingStatus] || "Status unbekannt";
    const entityName = (id) => { const entity = id ? this._hass?.states?.[id] : null; return entity?.attributes?.friendly_name || id || "Nicht zugeordnet"; };
    const w100MaxMinutes = this.globalSafety.w100_max_duration_minutes ?? 120;
    const w100ResetTime = this.globalSafety.w100_reset_time ?? "03:30";
    return `<section class="page-intro"><div><div class="eyebrow">DEINE HEIZUNG, DEINE REGELN</div><h2>Profile & Temperaturen</h2><p>Profil-Grundwerte für den Zeitplan gelten hausweit. Ein zugeordneter W100 setzt vorübergehend das aktuelle Ziel der verbundenen Räume.</p></div><label class="room-picker">Hausmodus<select data-action="mode-select">${["schedule", ...PROFILES].map((p) => `<option value="${p}" ${mode === p ? "selected" : ""}>${PROFILE_LABELS[p]}</option>`).join("")}</select></label></section>
      <section class="settings-panel"><div class="panel-heading"><div><h3>Profiltemperaturen</h3><p>Bearbeite die fünf Zielwerte für alle Räume.</p></div><button class="save-button" data-action="save-global">Temperaturen speichern</button></div><div class="settings-grid">${globalInputs}</div></section>${safetySettings}
      <section class="settings-panel"><div class="panel-heading"><div><h3>Aqara W100</h3><p>Ordne einen W100 im Dialog „Raumgeräte“ zu. Änderungen gelten unabhängig vom Zeitplan bis zur eingestellten Höchstdauer oder zum täglichen Reset – je nachdem, was zuerst eintritt.</p></div></div><div class="room-settings-grid"><label><span>W100-Ziel höchstens gültig</span><div><input type="number" min="5" max="1440" step="5" value="${this._esc(w100MaxMinutes)}" data-w100-setting="w100_max_duration_minutes"><em>Min.</em></div></label><label><span>Täglicher W100-Reset</span><div><input type="time" value="${this._esc(w100ResetTime)}" data-w100-setting="w100_reset_time"></div></label></div><div class="panel-actions"><button class="save-button" data-action="save-w100-settings">W100-Zeiten speichern</button></div><div class="room-control-row"><div><b>${this._esc(room.name)}</b><small>${room.w100SetpointEntity ? `W100 zugeordnet: ${this._esc(room.w100SetpointEntity)}` : "Für diesen Raum ist kein W100 zugeordnet."}${room.w100Session && Date.parse(room.w100Session.expires_at) > Date.now() ? ` · Aktuelles W100-Raumziel ${this._esc(room.w100Session.temperature)} °C bis ${this._esc(new Date(room.w100Session.expires_at).toLocaleTimeString("de-DE", {hour:"2-digit", minute:"2-digit"}))}` : ""}</small></div>${room.w100Session && Date.parse(room.w100Session.expires_at) > Date.now() ? `<button class="text-button" data-action="clear-w100-temp" data-room="${this._esc(room.id)}">W100-Ziel beenden</button>` : ""}</div></section>
      <section class="settings-panel"><div class="panel-heading"><div><h3>Hausweite Anwesenheit</h3><p>Personen werden im „Raumgeräte“-Dialog des automatisch markierten Pilotraums ausgewählt. Abwesend greift nur, wenn alle ausgewählten Personen eindeutig nicht zu Hause sind.</p></div></div></section>
      <section class="settings-panel"><div class="panel-heading"><div><h3>Raumeinstellungen</h3><p>Diese Regelungsdetails gelten nur für den ausgewählten Raum.</p></div><label class="room-picker compact">Raum<select data-action="select-room">${this.rooms.map((item) => `<option value="${this._esc(item.id)}" ${item.id === room.id ? "selected" : ""}>${this._esc(item.name)}</option>`).join("")}</select></label></div>
      <div class="room-settings-grid selectors"><label><span>Profil bei länger unbelegtem Raum</span><select data-room-setting-profile>${PROFILES.map((profile) => `<option value="${profile}" ${(roomSettings.unoccupied_profile || "eco") === profile ? "selected" : ""}>${PROFILE_LABELS[profile]}</option>`).join("")}</select></label></div>
      <div class="room-control-row"><div><b>Raumgeräte und Sensoren</b><small>Raumfühler, Thermostat, Fensterkontakte, Präsenzsensoren, W100 und externe Automationssignale werden im Dialog „Raumgeräte“ zugeordnet. Sensorabgleich: ${this._esc(externalSyncStatus)}. Externe Heizanforderung: ${this._esc(externalRequestStatus)} (${this._esc(entityName(room.externalHeatingRequestEntity))} → ${this._esc(entityName(room.externalHeatingTargetEntity))}).</small></div></div>
      <div class="room-control-row"><div><b>Thermostat aktiv steuern</b><small>Aus bedeutet Beobachtungsmodus: Sollwerte werden angezeigt, aber nicht gesendet.</small></div><button class="switch ${room.controlEnabled ? "on" : ""}" data-action="toggle" data-room="${this._esc(room.id)}"><i></i></button></div>
      <div class="room-control-row"><div><b>Ventilschutz${room.metrics.current_temperature?.attributes?.valve_protection_active ? " · läuft gerade" : ""}</b><small>Wöchentlich am Montag um 12:00 Uhr: 23 °C für 2 Minuten, danach 12 °C für 1 Minute. Anschließend werden Sollwert und Betriebsmodus wiederhergestellt. Läuft nur bei ausgeschalteter Heizfreigabe oder oberhalb der Außentemperaturgrenze.</small></div><input type="checkbox" data-valve-protection ${roomSettings.valve_protection_enabled ? "checked" : ""} aria-label="Ventilschutz für ${this._esc(room.name)} aktivieren"></div>
      <div class="room-settings-grid">${roomFields.map(([key,label,min,max,step]) => `<label><span>${label}</span><div><input type="number" min="${min}" max="${max}" step="${step}" value="${this._esc(this.roomSettingsDrafts[room.id]?.[key] ?? roomSettings[key] ?? ({idle_temperature:16,hysteresis:.3,overshoot_limit:1,preheat_max_hours:2,override_ttl_minutes:120,presence_timeout_minutes:10}[key]))}" data-room-setting="${key}" data-focus-key="room-${key}"><em>${key === "override_ttl_minutes" || key === "presence_timeout_minutes" ? "min" : key === "preheat_max_hours" ? "h" : "°C"}</em></div></label>`).join("")}</div>
      <div class="room-control-row learning"><div><b>Adaptiv lernen</b><small>Die Regelung beobachtet Aufwärmrate und Nachwärme mit der Zeit.</small></div><button class="switch ${roomSettings.learning_enabled !== false ? "on" : ""}" data-action="learning" data-room="${this._esc(room.id)}"><i></i></button></div>
      <div class="panel-actions"><button class="save-button" data-action="save-room-settings" data-room="${this._esc(room.id)}">Raumeinstellungen speichern</button></div></section>`;
  }

  _modal(room, mode) {
    if (!room) return "";
    return `<dialog class="detail-dialog" aria-label="Raumdetails"><section class="modal" role="document"><button class="modal-close" data-action="close-modal" aria-label="Schließen">×</button><div class="eyebrow">RAUMDETAIL</div><h2>${this._esc(room.name)}</h2><div class="modal-readings"><div><span>Externer Raumfühler</span><b>${this._fmt(room.current)}</b></div><div><span>Thermostat-Eigenmessung</span><b>${this._fmt(room.thermostatCurrent)}</b></div><div><span>Abweichung Fühler − Thermostat</span><b>${this._fmt(room.sensorDifference)}</b></div><div><span>Aktuelles Ziel</span><b>${this._fmt(room.target)}</b></div></div><div class="modal-state"><span class="status ${room.demand ? "heating" : "idle"}"><i></i>${room.demand ? "Heizbedarf" : "Kein Heizbedarf"}</span><span>${PROFILE_LABELS[room.profile] || room.profile}</span></div>${room.overrideSource ? `<div class="modal-foot">Aktive Quelle: ${this._esc(OVERRIDE_SOURCE_LABELS[room.overrideSource] || room.overrideSource)}</div>` : ""}<label class="override-label">Temperatur vorübergehend setzen<div class="override-row"><input type="number" min="5" max="30" step="0.5" value="${this._esc(this.modalTemperatureDraft ?? room.target ?? 20)}" data-override-temperature data-focus-key="override-temp"><em>°C</em><select data-override-ttl><option value="30">30 Min.</option><option value="60">1 Stunde</option><option value="120" selected>2 Stunden</option><option value="240">4 Stunden</option><option value="480">8 Stunden</option></select></div></label><div class="modal-actions"><button class="save-button" data-action="override" data-room="${this._esc(room.id)}">Vorübergehend übernehmen</button>${room.overrideSource ? `<button class="text-button" data-action="clear-override" data-room="${this._esc(room.id)}">Manuelle Änderung beenden</button>` : ""}</div><div class="modal-foot">Änderungen aus diesem Fenster sind befristet und laufen automatisch ab.</div></section></dialog>`;
  }

  _minutes(time) { const [h,m] = time.split(":").map(Number); return h * 60 + m; }

  _pointerDown(event) {
    const handle = event.target.closest(".tick[data-drag-index]");
    if (!handle || handle.classList.contains("locked")) return;
    const timeline = handle.parentElement;
    this._drag = {pointerId: event.pointerId, index: Number(handle.dataset.dragIndex), rect: timeline.getBoundingClientRect()};
    handle.setPointerCapture(event.pointerId);
    event.preventDefault();
  }

  _pointerMove(event) {
    if (!this._drag || event.pointerId !== this._drag.pointerId) return;
    const room = this._selected();
    if (!room) return;
    const draft = this._ensureDraft(room);
    const stages = draft.schedule[String(this.selectedDay)];
    const i = this._drag.index;
    const ratio = Math.max(0, Math.min(1, (event.clientX - this._drag.rect.left) / this._drag.rect.width));
    const previous = this._minutes(stages[i - 1].start) + 5;
    const next = i + 1 < stages.length ? this._minutes(stages[i + 1].start) - 5 : 1435;
    const minute = Math.max(previous, Math.min(next, Math.round(ratio * 288) * 5));
    stages[i].start = `${String(Math.floor(minute / 60)).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}`;
    draft.dirty = true;
    const ticks = [...this.shadowRoot.querySelectorAll(".tick")];
    const segments = [...this.shadowRoot.querySelectorAll(".segment")];
    ticks[i].style.left = `${minute / 1440 * 100}%`;
    const field = this.shadowRoot.querySelector(`[data-stage-time="${i}"]`);
    if (field) field.value = stages[i].start;
    for (let segment = Math.max(0, i - 1); segment <= i; segment++) {
      if (!segments[segment]) continue;
      const start = this._minutes(stages[segment].start) / 1440 * 100;
      const end = (i === segment && stages[i + 1] ? this._minutes(stages[i + 1].start) : this._minutes(stages[segment + 1]?.start || "24:00")) / 1440 * 100;
      segments[segment].style.left = `${start}%`;
      segments[segment].style.width = `${end - start}%`;
    }
  }

  _pointerUp(event) {
    if (!this._drag || event.pointerId !== this._drag.pointerId) return;
    this._drag = null;
    this._render();
  }

  _ensureDraft(room) {
    if (!this.scheduleDraft || this.scheduleDraft.roomId !== room.id) this.scheduleDraft = {roomId: room.id, schedule: structuredClone(room.schedule), dirty: false};
    return this.scheduleDraft;
  }

  async _click(event) {
    const button = event.target.closest("[data-action]");
    if (!button) return;
    const action = button.dataset.action;
    if (action === "remove-picker-item") {
      const {pickerKey, entityId} = button.dataset;
      this.entityPickerDrafts[pickerKey] = (this.entityPickerDrafts[pickerKey] || []).filter((id) => id !== entityId);
      const checkbox = this.shadowRoot.querySelector(`[data-picker-option="${CSS.escape(pickerKey)}"][value="${CSS.escape(entityId)}"]`);
      if (checkbox) checkbox.checked = false;
      this._refreshPickerSummary(pickerKey);
      return;
    }
    if (action === "tab") { this.tab = button.dataset.tab; if (this.tab === "schedule") { this.selectedDay = (new Date().getDay() + 6) % 7; this.lastLocalDay = this.selectedDay; } this._render(); return; }
    if (action === "day") { this.selectedDay = Number(button.dataset.day); this._render(); return; }
    if (action === "copy-all-days") {
      const room = this._selected();
      if (!room) return;
      const draft = this._ensureDraft(room);
      const copiedStages = JSON.parse(JSON.stringify(draft.schedule[String(this.selectedDay)] || [{start: "00:00", profile: "comfort"}]));
      for (let day = 0; day < DAYS.length; day++) draft.schedule[String(day)] = JSON.parse(JSON.stringify(copiedStages));
      draft.dirty = true;
      this._render();
      this._toast(`${DAYS[this.selectedDay]} auf alle sieben Tage kopiert – Änderungen speichern, um sie zu übernehmen`);
      return;
    }
    if (action === "copy-day") {
      const sourceDay = this.shadowRoot.querySelector("[data-copy-source-day]")?.value;
      if (sourceDay === "" || sourceDay == null) { this._toast("Wähle zuerst einen Quelltag aus", true); return; }
      const room = this._selected();
      if (!room) return;
      const draft = this._ensureDraft(room);
      draft.schedule[String(this.selectedDay)] = JSON.parse(JSON.stringify(draft.schedule[String(sourceDay)] || [{start: "00:00", profile: "comfort"}]));
      draft.dirty = true;
      this._render();
      this._toast(`Plan von ${DAYS[Number(sourceDay)]} übernommen – zum Speichern „Änderungen speichern“ drücken`);
      return;
    }
    if (action === "room") { this.modalRoom = button.dataset.room; this.modalTemperatureDraft = String(this.rooms.find((room) => room.id === this.modalRoom)?.target ?? 20); this._render(); return; }
    if (action === "close-modal") { this.modalRoom = null; this.modalTemperatureDraft = null; this._render(); return; }
    if (action === "profile") { await this._call("set_profile", {profile: button.dataset.profile}); this._toast("Hausprofil geändert"); return; }
    if (action === "toggle") { await this._toggleRoom(button.dataset.room); return; }
    if (action === "learning") { await this._updateRoomSetting(button.dataset.room, {learning_enabled: this.rooms.find(r=>r.id===button.dataset.room)?.roomSettings.learning_enabled === false}); return; }
    if (action === "add-stage" || action === "remove-stage") { const room = this._selected(); if (!room) return; const draft = this._ensureDraft(room); const stages = draft.schedule[String(this.selectedDay)]; if (action === "add-stage") { const last = stages[stages.length - 1]; const next = Math.min(1435, Math.max(this._minutes(last.start) + 60, 360)); if (next <= this._minutes(last.start)) { this._toast("Für heute ist keine weitere Zeitstufe möglich", true); return; } stages.push({start: `${String(Math.floor(next/60)).padStart(2,"0")}:${String(next%60).padStart(2,"0")}`, profile: "normal"}); } else { stages.splice(Number(button.dataset.index), 1); } draft.dirty = true; stages.sort((a,b)=>this._minutes(a.start)-this._minutes(b.start)); this._render(); return; }
    if (action === "save-schedule") { const room = this.rooms.find((r)=>r.id === button.dataset.room); if (!room) return; const schedule = this._ensureDraft(room).schedule; schedule[String(this.selectedDay)].sort((a,b)=>this._minutes(a.start)-this._minutes(b.start)); try { await this._call("set_room_schedule", {room_id: room.id, schedule_json: JSON.stringify(schedule)}); this.scheduleDraft.pending = true; this._toast("Wochenplan gespeichert"); } catch (error) { this._toast(error.message || "Speichern fehlgeschlagen", true); } return; }
    if (action === "save-global") { const payload = {}; this.shadowRoot.querySelectorAll("[data-global-setting]").forEach((input)=>payload[input.dataset.globalSetting]=Number(input.value)); this.shadowRoot.querySelectorAll("[data-global-safety]").forEach((input)=>payload[input.dataset.globalSafety]=input.type === "number" ? Number(input.value) : input.value || null); try { await this._call("set_global_settings", payload); this._toast("Globale Einstellungen gespeichert"); } catch(error) { this._toast(error.message || "Speichern fehlgeschlagen", true); } return; }
    if (action === "save-w100-settings") { const payload = {}; this.shadowRoot.querySelectorAll("[data-w100-setting]").forEach((input)=>payload[input.dataset.w100Setting]=input.type === "number" ? Number(input.value) : input.value); try { await this._call("set_global_settings", payload); this._toast("W100-Zeiten gespeichert"); } catch(error) { this._toast(error.message || "Speichern fehlgeschlagen", true); } return; }
    if (action === "save-w100") { const entity_id=this.shadowRoot.querySelector("[data-w100-entity]")?.value || null; const scope=this.shadowRoot.querySelector("[data-w100-scope]:checked")?.value || "all"; const room_ids=!entity_id || scope === "all" ? [] : [...this.shadowRoot.querySelectorAll("[data-w100-room]:checked")].map((input)=>input.dataset.w100Room); if (entity_id && scope === "selected" && !room_ids.length) { this._toast("Wähle mindestens einen Raum aus", true); return; } try { const binding={room_ids}; if(entity_id) binding.entity_id=entity_id; await this._call("set_w100_binding", binding); this.w100RoomIdsDraft=room_ids; this._toast(entity_id ? "W100-Zuordnung gespeichert" : "W100-Zuordnung entfernt"); } catch(error) { this._toast(error.message || "Speichern fehlgeschlagen", true); } return; }
    if (action === "clear-w100-temp") { try { await this._call("clear_temporary_normal", {room_id: button.dataset.room}); this._toast("Zeitweiser W100-Wert für diesen Raum beendet"); } catch(error) { this._toast(error.message || "Änderung fehlgeschlagen", true); } return; }
    if (action === "save-room-settings") { const selectedRoom = this.rooms.find((item)=>item.id === button.dataset.room); const payload = {}; this.shadowRoot.querySelectorAll("[data-room-setting]").forEach((input)=>payload[input.dataset.roomSetting]=Number(input.value)); payload.unoccupied_profile = this.shadowRoot.querySelector("[data-room-setting-profile]")?.value || "eco"; payload.learning_enabled = selectedRoom?.roomSettings.learning_enabled !== false; payload.valve_protection_enabled = Boolean(this.shadowRoot.querySelector("[data-valve-protection]")?.checked); try { await this._call("set_room_settings", {room_id: button.dataset.room, settings_json: JSON.stringify(payload)}); this._toast("Raumeinstellungen gespeichert"); } catch(error) { this._toast(error.message || "Speichern fehlgeschlagen", true); } return; }
    if (action === "override") { const temp=Number(this.shadowRoot.querySelector("[data-override-temperature]")?.value); const ttl=Number(this.shadowRoot.querySelector("[data-override-ttl]")?.value || 120); try { await this._call("set_override", {room_id: button.dataset.room, temperature: temp, source: "manual", ttl_minutes: ttl}); this.modalRoom=null; this.modalTemperatureDraft=null; this._render(); this._toast("Manuelle Temperatur übernommen"); } catch(error) { this._toast(error.message || "Änderung fehlgeschlagen", true); } return; }
    if (action === "clear-override") { await this._call("clear_override", {room_id: button.dataset.room}); this.modalRoom=null; this.modalTemperatureDraft=null; this._render(); this._toast("Manuelle Änderung beendet"); }
  }

  async _change(event) {
    const input = event.target;
    if (input.matches("[data-picker-option]")) { this._refreshPickerSummary(input.dataset.pickerOption); return; }
    if (input.matches("[data-action='select-room']")) { this.selectedRoom=input.value; this.scheduleDraft=null; this.learningHistoryKey=null; this.learningHistory=null; this.learningHistoryLoading=false; this.learningHistoryLoadedAt=0; this._render(); return; }
    if (input.matches("[data-action='learning-range']")) { this.learningRangeHours=Number(input.value)===168?168:24; this.learningHistoryKey=null; this.learningHistory=null; this.learningHistoryLoading=false; this.learningHistoryLoadedAt=0; this._render(); return; }
    if (input.matches("[data-action='mode-select']")) { await this._call("set_profile", {profile: input.value}); this._toast("Hausmodus geändert"); return; }
    if (input.matches("[data-stage-time], [data-stage-profile]")) { const draft=this._ensureDraft(this._selected()); const index=Number(input.dataset.stageTime ?? input.dataset.stageProfile); const stage=draft.schedule[String(this.selectedDay)][index]; if (input.dataset.stageTime !== undefined) stage.start=input.value; else stage.profile=input.value; draft.dirty=true; draft.schedule[String(this.selectedDay)].sort((a,b)=>this._minutes(a.start)-this._minutes(b.start)); this._render(); return; }
  }

  _input(event) {
    const search = event.target;
    if (search.matches("[data-override-temperature]")) { this.modalTemperatureDraft = search.value; return; }
    if (search.matches("[data-global-setting]")) {
      this.globalSettingsDraft = {};
      this.shadowRoot.querySelectorAll("[data-global-setting]").forEach((input) => { this.globalSettingsDraft[input.dataset.globalSetting] = input.value; });
      return;
    }
    if (search.matches("[data-room-setting]")) {
      const roomId = this.selectedRoom;
      this.roomSettingsDrafts[roomId] = {};
      this.shadowRoot.querySelectorAll("[data-room-setting]").forEach((input) => { this.roomSettingsDrafts[roomId][input.dataset.roomSetting] = input.value; });
      return;
    }
    if (!search.matches("[data-picker-search]")) return;
    const key = search.dataset.pickerSearch;
    this.entityPickerQueries[key] = search.value;
    const picker = this.shadowRoot.querySelector(`[data-entity-picker="${CSS.escape(key)}"]`);
    if (!picker) return;
    const query = search.value.trim().toLocaleLowerCase();
    const rows = [...picker.querySelectorAll("[data-entity-option]")];
    let visibleRows = 0;
    rows.forEach((row) => {
      row.hidden = query !== "" && !row.dataset.searchText.includes(query);
      if (!row.hidden) visibleRows += 1;
    });
    const noMatch = picker.querySelector("[data-picker-no-match]");
    if (noMatch) noMatch.hidden = query === "" || visibleRows > 0;
  }

  async _toggleRoom(roomId) {
    const room=this.rooms.find((item)=>item.id===roomId); if (!room?.controlEntity) { this._toast("Regelungsschalter nicht gefunden", true); return; }
    await this._hass.callService("switch", room.controlEnabled ? "turn_off" : "turn_on", {entity_id: room.controlEntity});
  }

  async _updateRoomSetting(roomId, values) {
    const room=this.rooms.find((item)=>item.id===roomId); if (!room) return;
    const merged={...room.roomSettings, ...values};
    await this._call("set_room_settings", {room_id: roomId, settings_json: JSON.stringify(merged)});
    this._toast("Einstellung übernommen");
  }

  async _call(service, data) { await this._hass.callService("smart_heating", service, data); }
  _toast(message, error=false) { const toast=this.shadowRoot.querySelector(".toast"); if (!toast) return; toast.textContent=message; toast.classList.toggle("error", error); toast.classList.add("show"); clearTimeout(this._toastTimer); this._toastTimer=setTimeout(()=>toast.classList.remove("show"), 2800); }

  _styles() { return `
    :host{display:block;color:var(--primary-text-color);font-family:var(--paper-font-body1_-_font-family,Roboto,"Noto",sans-serif);--accent:#54b9b0;--surface:var(--card-background-color,#202322);--surface2:var(--secondary-background-color,#292c2b);--muted:var(--secondary-text-color,#9ba5a2);--line:rgba(160,177,170,.15)}
    *{box-sizing:border-box} .page{max-width:1280px;margin:0 auto;padding:30px 34px 60px}.top{display:flex;align-items:center;justify-content:space-between;margin-bottom:26px}.home-button{display:inline-flex;align-items:center;gap:7px;border:1px solid var(--line);border-radius:999px;background:var(--surface2);color:var(--primary-text-color);padding:8px 11px;text-decoration:none;font-size:12px;font-weight:700;white-space:nowrap}.brand{display:flex;align-items:center;gap:14px}.brand-icon{width:48px;height:48px;border-radius:15px;display:grid;place-items:center;background:linear-gradient(145deg,#2c6961,#183d39);color:#89e1d4;font-size:26px}.eyebrow{font-size:10px;letter-spacing:1.55px;font-weight:800;color:var(--accent)}h1,h2,h3,p{margin:0}h1{font-size:26px;letter-spacing:-.4px;margin-top:3px}.top-right{font-size:13px;color:var(--muted);display:flex;align-items:center;gap:9px}.version-badge{border:1px solid var(--line);border-radius:999px;padding:5px 9px;color:var(--accent);font-size:10px;font-weight:800;letter-spacing:.3px}.live-dot{width:8px;height:8px;background:#60c59c;border-radius:50%;box-shadow:0 0 0 4px rgba(96,197,156,.12)}
    .tabs{display:flex;border-bottom:1px solid var(--line);gap:8px;margin-bottom:24px}.tabs button,.day-tabs button{border:0;background:transparent;color:var(--muted);padding:11px 15px;cursor:pointer;font:inherit;font-size:13px;border-bottom:2px solid transparent}.tabs button.active{color:var(--primary-text-color);border-color:var(--accent);font-weight:700}
    .hero{border:1px solid var(--line);border-radius:20px;padding:24px 26px;background:radial-gradient(circle at 88% 0%,rgba(72,159,147,.13),transparent 36%),var(--surface);display:flex;align-items:center;justify-content:space-between;gap:24px}.hero h2,.page-intro h2{font-size:25px;letter-spacing:-.6px;margin:7px 0}.hero p,.page-intro p,.panel-heading p{font-size:13px;color:var(--muted);line-height:1.5}.mode-buttons{max-width:610px;display:flex;flex-wrap:wrap;justify-content:flex-end;gap:8px}.mode-chip{border:1px solid var(--line);border-radius:999px;background:var(--surface2);color:var(--primary-text-color);padding:9px 13px;font:inherit;font-size:12px;display:flex;gap:7px;align-items:center;cursor:pointer}.mode-chip.chosen{border-color:var(--accent);background:rgba(84,185,176,.12)}.mode-chip i,.profile-dot{width:8px;height:8px;border-radius:50%;background:var(--color);display:inline-block}
    .section-heading{display:flex;align-items:end;justify-content:space-between;margin:32px 0 14px}.section-heading h2{font-size:20px;margin-top:5px}.text-button{background:transparent;border:0;color:var(--accent);font:inherit;font-size:12px;font-weight:700;cursor:pointer}.rooms-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(265px,1fr));gap:14px}.room-card{border:1px solid var(--line);border-radius:17px;padding:17px;background:var(--surface);cursor:pointer;transition:transform .15s,border-color .15s}.room-card:hover{transform:translateY(-2px);border-color:rgba(84,185,176,.55)}.room-card.pilot{border-color:rgba(84,185,176,.5);box-shadow:inset 0 0 0 1px rgba(84,185,176,.08)}.card-head{display:flex;align-items:center;gap:11px}.room-mark{width:38px;height:38px;border-radius:12px;background:var(--surface2);display:grid;place-items:center;color:var(--accent);font-size:22px}.room-title{flex:1}.room-title h3{font-size:15px}.room-title span{font-size:9px;letter-spacing:1px;color:var(--accent);font-weight:800;display:block;margin-top:4px}.switch{width:38px;height:22px;border:0;border-radius:20px;background:#525957;padding:3px;cursor:pointer}.switch i{display:block;width:16px;height:16px;border-radius:50%;background:#c9d0ce;transition:transform .18s}.switch.on{background:#318e82}.switch.on i{transform:translateX(16px);background:white}.temperatures{margin:21px 0 18px;display:flex;align-items:center;gap:23px}.temperatures div:not(.divider){display:flex;flex-direction:column;gap:7px}.temperatures span,.stage-labels,.timeline-labels,.modal-readings span{font-size:9px;color:var(--muted);letter-spacing:.8px;font-weight:700}.temperatures strong{font-size:24px;font-weight:650;letter-spacing:-.6px}.divider{height:39px;width:1px;background:var(--line)}.card-foot{padding-top:12px;border-top:1px solid var(--line);display:flex;justify-content:space-between;color:var(--muted);font-size:11px}.status{display:inline-flex;align-items:center;gap:7px}.status i{width:7px;height:7px;border-radius:50%;background:#79837f}.status.heating{color:#e6ad58}.status.heating i{background:#e6ad58;box-shadow:0 0 0 3px rgba(230,173,88,.13)}
    .page-intro{display:flex;align-items:end;justify-content:space-between;gap:16px;margin:7px 0 19px}.page-intro h2{font-size:25px}.room-picker{display:flex;flex-direction:column;gap:6px;color:var(--muted);font-size:10px;font-weight:700;letter-spacing:.6px}.room-picker select,.stage-row select,.override-row select{border:1px solid var(--line);border-radius:10px;background:var(--surface2);color:var(--primary-text-color);padding:10px 34px 10px 12px;font:inherit;font-size:12px;min-width:170px}.room-picker.compact select{min-width:200px}.day-tabs{display:flex;gap:8px;margin-bottom:14px}.day-tabs button{border:1px solid var(--line);border-radius:10px;padding:9px 13px}.day-tabs button.active{background:rgba(84,185,176,.12);border-color:var(--accent);color:var(--primary-text-color)}
    .schedule-card,.settings-panel,.schedule-note{border:1px solid var(--line);border-radius:18px;background:var(--surface);padding:21px;margin-bottom:14px}.schedule-title,.panel-heading{display:flex;align-items:center;justify-content:space-between;gap:14px}.schedule-title h3,.panel-heading h3{font-size:16px}.schedule-title span{display:block;color:var(--muted);font-size:11px;margin-top:5px}.save-button{border:0;border-radius:10px;background:var(--accent);color:#082421;padding:10px 15px;font:inherit;font-size:12px;font-weight:800;cursor:pointer}.copy-day{display:flex;align-items:center;justify-content:space-between;gap:14px;padding:13px;margin:12px 0;border:1px solid var(--line);border-radius:12px;background:var(--surface2)}.copy-day b,.copy-day span{display:block}.copy-day b{font-size:12px}.copy-day span{margin-top:4px;color:var(--muted);font-size:10px}.copy-day>div:last-child{display:flex;align-items:center;gap:10px}.copy-day select{border:1px solid var(--line);border-radius:9px;background:var(--surface);color:var(--primary-text-color);padding:9px 10px;font:inherit;font-size:12px}.timeline{height:31px;position:relative;margin:24px 0 8px;border-radius:8px;overflow:hidden;background:var(--surface2)}.segment{position:absolute;height:100%;background:var(--color);display:flex;align-items:center;justify-content:center;min-width:0}.segment span{color:white;font-size:10px;font-weight:800;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;padding:0 4px}.tick{position:absolute;top:-3px;height:37px;width:14px;margin-left:-7px;background:transparent;z-index:2;touch-action:none;cursor:ew-resize}.tick::after{content:"";position:absolute;left:5px;top:4px;width:3px;height:23px;border-radius:4px;background:#fff;box-shadow:0 0 0 1px #38413e}.tick.locked{cursor:default}.timeline-labels{display:flex;justify-content:space-between;font-size:9px;letter-spacing:0}.stage-labels{display:grid;grid-template-columns:22px 115px 92px 1fr 38px;gap:10px;padding:21px 0 6px;font-size:9px}.stages{display:flex;flex-direction:column;gap:8px}.stage-row{display:grid;grid-template-columns:22px 115px 92px minmax(140px,1fr) 38px;gap:10px;align-items:center}.stage-row input,.setting-card input,.room-settings-grid input,.override-row input{width:100%;border:1px solid var(--line);border-radius:10px;background:var(--surface2);color:var(--primary-text-color);padding:10px 11px;font:inherit;font-size:13px}.stage-row select{width:100%}.until{color:var(--muted);font-size:11px}.icon-button{height:36px;width:38px;border:1px solid var(--line);border-radius:10px;background:transparent;color:var(--muted);font-size:18px;cursor:pointer}.icon-button:disabled{opacity:.3}.danger:hover{color:#e57373;border-color:#a44}.add-button{width:100%;margin-top:11px;padding:11px;border:1px dashed rgba(160,177,170,.27);border-radius:10px;background:transparent;color:var(--primary-text-color);text-align:left;font:inherit;font-size:12px;cursor:pointer}.hint{margin-top:13px;color:var(--muted);font-size:11px}.schedule-note{display:flex;align-items:flex-start;gap:13px;color:var(--muted);font-size:11px;line-height:1.5}.schedule-note b{color:var(--primary-text-color);font-size:12px}.schedule-note p{margin-top:4px}.note-icon{font-size:20px;color:var(--accent)}
    .settings-panel{padding:21px 22px}.panel-heading{margin-bottom:17px}.panel-heading p{margin-top:5px}.settings-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:9px}.setting-card{min-height:75px;border:1px solid var(--line);border-radius:12px;padding:12px;display:grid;grid-template-columns:10px 1fr 70px 20px;align-items:center;gap:8px}.setting-color{width:8px;height:32px;border-radius:5px;background:var(--color)}.setting-card b,.setting-card small{display:block}.setting-card b{font-size:12px}.setting-card small{font-size:10px;color:var(--muted);margin-top:4px}.setting-card input{text-align:right;padding:8px 7px}.setting-card em,.room-settings-grid em,.override-row em{font-size:11px;color:var(--muted);font-style:normal}.room-control-row{display:flex;align-items:center;justify-content:space-between;gap:18px;padding:13px 0;border-top:1px solid var(--line)}.room-control-row b,.room-control-row small{display:block}.room-control-row b{font-size:12px}.room-control-row small{color:var(--muted);font-size:10px;margin-top:4px;line-height:1.4}.room-settings-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px;padding:16px 0}.room-settings-grid.safety-grid{grid-template-columns:repeat(4,minmax(0,1fr))}.room-settings-grid select,.room-settings-grid input{width:100%;min-width:0;box-sizing:border-box;border:1px solid var(--line);border-radius:10px;background:var(--surface2);color:var(--primary-text-color);padding:10px 12px;font:inherit;font-size:12px}.room-settings-grid select:focus,.room-settings-grid input:focus{outline:2px solid rgba(84,185,176,.55);outline-offset:1px}.entity-setting{min-width:0}.entity-picker{border:1px solid var(--line);border-radius:12px;background:var(--surface2);padding:10px}.picker-top{display:flex;align-items:center;gap:10px;margin-bottom:8px}.picker-top>span{white-space:nowrap;color:var(--muted);font-size:11px;font-weight:700}.picker-top input{min-width:0;flex:1;border:1px solid var(--line);border-radius:8px;background:var(--surface);color:var(--primary-text-color);padding:8px 10px;font:inherit;font-size:12px}.entity-chips{display:flex;flex-wrap:wrap;gap:6px;max-height:72px;overflow:auto;margin-bottom:8px}.entity-chip{border:1px solid rgba(84,185,176,.34);border-radius:999px;background:rgba(84,185,176,.12);color:var(--primary-text-color);padding:5px 9px;font:inherit;font-size:11px;cursor:pointer;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.entity-chip span{color:var(--accent);font-weight:800;margin-left:4px}.picker-empty{display:block;color:var(--muted);font-size:11px;padding:4px}.entity-options{display:flex;flex-direction:column;gap:3px;max-height:185px;overflow:auto;border-top:1px solid var(--line);padding-top:7px}.entity-option{display:flex;align-items:center;gap:9px;padding:7px 8px;border-radius:8px;cursor:pointer}.entity-option:hover{background:rgba(255,255,255,.05)}.entity-option[hidden]{display:none}.entity-option input{width:16px;height:16px;flex:none;accent-color:var(--accent)}.entity-option b,.entity-option small{display:block}.entity-option b{font-size:12px;font-weight:600}.entity-option small{font-size:10px;color:var(--muted);margin-top:2px}.room-settings-grid.selectors{grid-template-columns:repeat(2,minmax(240px,1fr));align-items:start}.room-settings-grid label>span,.entity-setting>span{display:block;font-size:10px;color:var(--muted);margin-bottom:6px}.room-settings-grid label>div{display:flex;align-items:center;gap:7px}.room-settings-grid input{padding:9px}.learning{margin-top:4px}.panel-actions{display:flex;justify-content:flex-end;padding-top:14px;border-top:1px solid var(--line)}
    .empty{min-height:340px;display:grid;align-content:center;justify-items:center;text-align:center;padding:30px;border:1px dashed var(--line);border-radius:20px;color:var(--muted)}.empty-icon{font-size:38px;color:var(--accent);margin-bottom:12px}.empty h2{color:var(--primary-text-color);font-size:19px;margin-bottom:8px}.empty p{max-width:500px;line-height:1.6;font-size:13px}.detail-dialog{width:min(506px,calc(100vw - 32px));max-width:calc(100vw - 32px);max-height:calc(100vh - 32px);margin:auto;padding:0;border:0;background:transparent;overflow:auto;color:var(--primary-text-color)}.detail-dialog::backdrop{background:rgba(0,0,0,.62);backdrop-filter:blur(3px)}.modal{position:relative;width:100%;border:1px solid var(--line);border-radius:20px;background:var(--surface);padding:27px;box-shadow:0 24px 90px rgba(0,0,0,.4)}.modal-close{position:absolute;right:17px;top:14px;background:transparent;border:0;color:var(--muted);font-size:25px;cursor:pointer}.modal h2{margin:7px 0 20px;font-size:23px}.modal-readings{display:grid;grid-template-columns:1fr 1fr;gap:10px}.modal-readings>div{padding:13px;border-radius:12px;background:var(--surface2)}.modal-readings span,.modal-readings b{display:block}.modal-readings b{font-size:21px;margin-top:7px}.modal-state{display:flex;justify-content:space-between;color:var(--muted);font-size:11px;padding:15px 0;border-bottom:1px solid var(--line)}.override-label{display:block;margin:18px 0 13px;font-size:11px;color:var(--muted);font-weight:700}.override-row{display:grid;grid-template-columns:1fr auto auto;gap:8px;align-items:center;margin-top:7px}.override-row input{font-size:15px}.override-row select{min-width:110px}.modal-actions{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.modal-foot{margin-top:18px;color:var(--muted);font-size:10px}.room-open{border:0;background:transparent;color:var(--accent);font:inherit;font-size:11px;font-weight:700;cursor:pointer;white-space:nowrap}.room-open:hover{text-decoration:underline}.toast{position:fixed;bottom:22px;left:50%;transform:translate(-50%,20px);opacity:0;pointer-events:none;background:#d9f4ed;color:#173b34;padding:11px 17px;border-radius:12px;font-size:12px;font-weight:700;transition:.2s;z-index:20;box-shadow:0 8px 30px #0004}.toast.show{opacity:1;transform:translate(-50%,0)}.toast.error{background:#ffe0dc;color:#642b24}
    .now-marker{position:absolute;z-index:3;top:-2px;bottom:-2px;width:2px;background:#fff;box-shadow:0 0 0 1px #17201f;pointer-events:none}.now-marker::after{content:"";position:absolute;left:-4px;top:3px;width:10px;height:10px;border-radius:50%;background:#fff;box-shadow:0 0 0 2px var(--accent)}.now-marker span{position:absolute;left:5px;top:3px;padding:3px 5px;border-radius:5px;background:#fff;color:#15201e;font-size:9px;font-weight:800;white-space:nowrap}.now-marker.near-end span{left:-5px;transform:translateX(-100%)}.learning-head{display:flex;align-items:center;justify-content:space-between;gap:16px}.learning-head h3{font-size:16px}.learning-head p{margin-top:5px;color:var(--muted);font-size:12px}.learning-chart{min-height:270px;margin-top:18px;border:1px solid var(--line);border-radius:14px;padding:14px;background:var(--surface2)}.learning-chart svg{display:block;width:100%;height:auto;overflow:visible}.learning-chart.compact-chart{min-height:190px}.compact-chart .chart-empty{min-height:150px}.chart-empty{min-height:238px;display:grid;place-items:center;text-align:center;padding:24px;color:var(--muted);font-size:13px;line-height:1.55}.chart-grid{stroke:rgba(160,177,170,.15);stroke-width:1}.chart-label{fill:var(--muted);font-size:10px}.chart-temp{fill:none;stroke:#56c2b5;stroke-width:3;stroke-linecap:round;stroke-linejoin:round}.chart-target{fill:none;stroke:#e6ad58;stroke-width:2;stroke-dasharray:6 5;stroke-linecap:round;stroke-linejoin:round}.temp-point{fill:#56c2b5}.target-point{fill:#e6ad58}.demand-band{fill:#bb4269;opacity:.85}.chart-legend{display:flex;gap:18px;flex-wrap:wrap;margin-top:12px;color:var(--muted);font-size:11px}.chart-legend span{display:inline-flex;align-items:center;gap:7px}.chart-legend i{width:16px;height:3px;border-radius:3px;background:#56c2b5}.chart-legend .legend-target{background:#e6ad58}.chart-legend .legend-demand{height:7px;background:#bb4269}.learning-metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin-bottom:14px}.learning-metrics article{border:1px solid var(--line);border-radius:14px;padding:15px;background:var(--surface)}.learning-metrics span,.learning-metrics b{display:block}.learning-metrics span{color:var(--muted);font-size:11px}.learning-metrics b{margin-top:8px;font-size:19px}
    .w100-select{display:block;width:100%;max-width:680px;margin-top:7px;border:1px solid var(--line);border-radius:10px;background:var(--surface2);color:var(--primary-text-color);padding:11px;font:inherit}.w100-scope{display:flex;gap:20px;flex-wrap:wrap;margin-top:16px}.w100-scope label,.w100-room{display:flex;align-items:center;gap:9px;color:var(--primary-text-color);font-size:12px}.w100-scope input,.w100-room input{accent-color:var(--accent)}.w100-rooms{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:8px;margin-top:12px}.w100-room{padding:10px;border:1px solid var(--line);border-radius:10px;background:var(--surface2)}
    @media(max-width:1100px){.room-settings-grid.safety-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:720px){.top{flex-wrap:wrap;gap:12px}.brand{flex:1}.top-right{order:2}.home-button{order:3;display:inline-flex}.tabs{overflow-x:auto;scrollbar-width:thin}.tabs button{flex:none}.room-settings-grid.safety-grid{grid-template-columns:1fr}.copy-day,.copy-day>div:last-child{align-items:stretch;flex-direction:column}.copy-day>div:last-child .text-button{text-align:left;padding:7px 0}.room-settings-grid.selectors{grid-template-columns:1fr}.page{padding:18px 14px 40px}.hero{align-items:flex-start;flex-direction:column;padding:19px}.mode-buttons{justify-content:flex-start}.page-intro{align-items:flex-start;flex-direction:column}.stage-labels,.stage-row{grid-template-columns:12px 86px 48px minmax(110px,1fr) 34px;gap:6px}.stage-row input,.stage-row select{font-size:11px;padding:8px 6px}.until{font-size:9px}.schedule-card{padding:14px}.schedule-title{align-items:flex-start;flex-direction:column}.temperatures{gap:15px}.room-picker{width:100%}.room-picker select{width:100%}.learning-head{align-items:flex-start;flex-direction:column}.learning-chart{min-height:230px;padding:8px}}
  `; }
}

customElements.define("smart-heating-panel", SmartHeatingPanel);

