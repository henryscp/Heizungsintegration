/* Smart Heating Control: responsive overview with an in-card room detail dialog. */
const SMART_HEATING_VERSION = "0.5.0";
const SMART_HEATING_PROFILE_FIELDS = [
  ["normal_temperature", "Normal-Grundwert"],
  ["night_temperature", "Nacht"],
  ["comfort_temperature", "Komfort"],
  ["eco_temperature", "Eco"],
  ["away_temperature", "Abwesend"],
];
const SMART_HEATING_PROFILE_LABELS = { schedule: "Zeitplan", normal: "Normal", night: "Nacht", comfort: "Komfort", eco: "Eco", away: "Abwesend" };
const SMART_HEATING_REASON_LABELS = {
  within_hysteresis: "Im Toleranzbereich",
  temperature_below_target: "Unter Solltemperatur",
  temperature_at_or_above_target: "Zieltemperatur erreicht",
  window_open_or_unavailable: "Fenster offen oder nicht erreichbar",
  sensor_or_climate_unavailable: "Sensor oder Thermostat nicht verfügbar",
  household_away: "Haus ist abwesend",
  override_manual: "Manuelle Änderung aktiv",
  override_w100: "Aqara-W100-Ziel aktiv",
  preheating_for_schedule: "Heizt für den Zeitplan vor",
  room_unoccupied_profile: "Raum unbelegt: reduziertes Profil",
  room_unoccupied_profile_idle: "Raum unbelegt: reduziertes Profil",
};

class SmartHeatingCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._profileTempsDraft = null;
    this._dialogOpen = false;
    this.shadowRoot.addEventListener("input", (event) => {
      if (!event.target.matches("[data-profile-temperature]")) return;
      this._profileTempsDraft = {};
      this.shadowRoot.querySelectorAll("[data-profile-temperature]").forEach((input) => {
        this._profileTempsDraft[input.dataset.profileTemperature] = input.value;
      });
    });
    this.shadowRoot.addEventListener("click", (event) => this._handleCardClick(event));
  }

  async _handleCardClick(event) {
    const button = event.target.closest("[data-action='save-profile-temperatures']");
    if (!button) return;
    const values = {};
    this.shadowRoot.querySelectorAll("[data-profile-temperature]").forEach((input) => {
      values[input.dataset.profileTemperature] = Number(input.value);
    });
    const status = this.shadowRoot.querySelector("[data-profile-save-status]");
    button.disabled = true;
    try {
      await this._hass.callService("smart_heating", "set_global_settings", values);
      this._profileTempsDraft = Object.fromEntries(Object.entries(values).map(([key, value]) => [key, String(value)]));
      if (status) status.textContent = "Profiltemperaturen gespeichert.";
    } catch (error) {
      if (status) status.textContent = error.message || "Speichern fehlgeschlagen.";
    } finally {
      button.disabled = false;
    }
  }

  setConfig(config) {
    if (config.rooms !== undefined && !Array.isArray(config.rooms)) throw new Error("rooms must be a list when provided.");
    this.config = { ...config, rooms: config.rooms || [] };
    this.render();
  }

  set hass(hass) {
    this._hass = hass;
    // Keep the dialog DOM alive while the user is editing. HA updates `hass`
    // frequently; rebuilding the shadow tree here used to close the dialog.
    if (this.shadowRoot && this.config && !this._dialogOpen) this.render();
  }

  getCardSize() { return Math.max(3, (this.config?.rooms?.length || 2) * 2); }

  _discoverRooms() {
    const groups = new Map();
    let profileEntityId;
    for (const entity of Object.values(this._hass?.states || {})) {
      const attributes = entity.attributes || {};
      if (attributes.smart_heating_global_profile) profileEntityId = entity.entity_id;
      if (!attributes.smart_heating_room_id) continue;
      const id = attributes.smart_heating_room_id;
      if (!groups.has(id)) groups.set(id, { room_id: id, metrics: {} });
      const room = groups.get(id);
      if (attributes.smart_heating_metric) room.metrics[attributes.smart_heating_metric] = entity.entity_id;
      room.name = attributes.room_name || room.name;
      room.climate = attributes.climate_entity || room.climate;
      room.temperature_sensor = attributes.room_sensor_entity || room.temperature_sensor;
      room.active_profile = attributes.profile || room.active_profile;
      room.profile_mode = attributes.profile_mode || room.profile_mode;
      room.pilot = Boolean(attributes.office_pilot);
      room.w100_binding = attributes.w100_binding || room.w100_binding;
      room.temporary_target = attributes.temporary_target || attributes.temporary_normal || room.temporary_target;
      room.w100_active = Boolean(attributes.w100_active);
    }
    return [...groups.values()].map((room) => ({
      ...room,
      temperature: room.metrics.current_temperature,
      target: room.metrics.target_temperature,
      demand: room.metrics.demand,
      decision: room.metrics.decision,
      warmup: room.metrics.warmup_rate,
      residual: room.metrics.residual_heat,
      profile: profileEntityId,
      clear_override: true,
    }));
  }

  _roomTarget(room) {
    const targetState = this._hass?.states?.[room.target];
    if (targetState && !["unknown", "unavailable"].includes(targetState.state)) {
      const target = Number(targetState.state);
      if (Number.isFinite(target)) return target;
    }
    const climate = this._hass?.states?.[room.climate];
    const fallback = Number(climate?.attributes?.temperature ?? climate?.attributes?.current_temperature);
    return Number.isFinite(fallback) ? fallback : 20;
  }

  render() {
    const rooms = this.config.rooms.length ? this.config.rooms : this._discoverRooms();
    const focusedProfile = this.shadowRoot.activeElement?.dataset?.profileTemperature;
    const states = (id) => this._hass?.states?.[id];
    const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
    const profileEntity = Object.values(this._hass?.states || {}).find((entity) => entity.attributes?.smart_heating_global_profile);
    const savedProfileTemps = profileEntity?.attributes?.profile_temperatures || {};
    if (this._profileTempsDraft && SMART_HEATING_PROFILE_FIELDS.every(([key]) => Number(savedProfileTemps[key]) === Number(this._profileTempsDraft[key]))) this._profileTempsDraft = null;
    const profileTemps = this._profileTempsDraft || savedProfileTemps;
    this.shadowRoot.innerHTML = `
      <style>
        :host{display:block;color:var(--primary-text-color);font-family:var(--paper-font-body1_-_font-family,inherit)}
        ha-card{overflow:hidden;border-radius:var(--ha-card-border-radius,20px);background:var(--ha-card-background,var(--card-background-color));}
        header{padding:22px 24px 14px;display:flex;align-items:center;justify-content:space-between;gap:12px}
        h2{font-size:1.15rem;margin:0;font-weight:650;letter-spacing:-.02em} .caption{color:var(--secondary-text-color);font-size:.84rem;margin-top:5px}
        .count{border-radius:999px;background:var(--secondary-background-color);padding:7px 11px;font-size:.78rem;color:var(--secondary-text-color)}
        .version{border:1px solid var(--divider-color);border-radius:999px;padding:5px 9px;color:var(--primary-color);font-size:.7rem;font-weight:700;margin-right:8px}
        .profiles{margin:0 16px 10px;padding:16px;border:1px solid var(--divider-color);border-radius:16px;background:var(--secondary-background-color)}
        .profiles-head,.profiles-foot{display:flex;align-items:center;justify-content:space-between;gap:12px}.profiles h3{margin:0;font-size:.95rem}.profiles p,.profiles-foot span{margin:4px 0 0;color:var(--secondary-text-color);font-size:.75rem}
        .profile-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px;margin-top:14px}.profile-field{display:flex;align-items:center;justify-content:space-between;gap:8px;min-height:54px;padding:10px 12px;border:1px solid var(--divider-color);border-radius:12px;background:var(--card-background-color);font-size:.84rem;font-weight:600}.profile-field:last-child:nth-child(odd){grid-column:1/-1}.profile-value{display:flex;align-items:center;gap:5px}.profile-field input{box-sizing:border-box;width:76px;border:1px solid var(--divider-color);border-radius:9px;background:var(--secondary-background-color);color:var(--primary-text-color);padding:9px 7px;text-align:center;font:inherit;font-variant-numeric:tabular-nums}.profile-field input:focus{outline:2px solid var(--primary-color);outline-offset:1px}.profile-field em{font-style:normal;color:var(--secondary-text-color);font-weight:500}
        .profiles-foot{margin-top:10px}.profiles-foot button{border:0;border-radius:999px;padding:9px 14px;background:var(--primary-color);color:var(--text-primary-color,#fff);font:inherit;font-size:.75rem;font-weight:650;cursor:pointer}.profiles-foot button:disabled{opacity:.5;cursor:default}
        .grid{padding:8px 16px 18px;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,235px),1fr));gap:12px}
        button.room{font:inherit;text-align:left;color:inherit;border:1px solid var(--divider-color);background:var(--secondary-background-color);border-radius:16px;padding:16px;cursor:pointer;transition:transform .16s,border-color .16s;min-height:145px}
        button.room:hover{transform:translateY(-2px);border-color:var(--primary-color)} button.room:focus-visible{outline:2px solid var(--primary-color)}
        .top{display:flex;align-items:center;justify-content:space-between;gap:8px}.name{font-weight:620}.status{font-size:.72rem;border-radius:999px;padding:5px 8px;background:var(--disabled-color);white-space:nowrap}
        .status.heat{background:color-mix(in srgb,var(--state-climate-heat-color,#ef6c00) 18%,transparent);color:var(--state-climate-heat-color,#ef6c00)}
        .temps{display:flex;align-items:baseline;gap:7px;margin:17px 0 8px}.current{font-size:1.8rem;font-weight:650;letter-spacing:-.04em}.target{font-size:.88rem;color:var(--secondary-text-color)}
        .meta{font-size:.78rem;color:var(--secondary-text-color);display:flex;justify-content:space-between;gap:8px}
        dialog{color:var(--primary-text-color);background:var(--card-background-color);border:0;border-radius:24px;padding:0;width:min(520px,calc(100vw - 32px));max-height:calc(100vh - 48px);overflow-y:auto;box-shadow:0 12px 50px #0005}
        dialog::backdrop{background:#0007;backdrop-filter:blur(3px)}.detail{padding:24px}.detail h3{margin:0;font-size:1.25rem}.close{float:right;border:0;background:transparent;color:inherit;font-size:1.4rem;cursor:pointer}
        .hero{margin:22px 0;display:flex;align-items:baseline;gap:10px}.hero strong{font-size:2.6rem;letter-spacing:-.05em}.hero span{color:var(--secondary-text-color)}.sensor-line{margin-top:10px;padding:11px 13px;border:1px solid var(--divider-color);border-radius:12px;background:var(--secondary-background-color);font-size:.8rem;color:var(--secondary-text-color);overflow-wrap:anywhere;line-height:1.45}.sensor-line strong{color:var(--primary-text-color);font-weight:600}
        .stats{margin-top:10px;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.stat{min-width:0;padding:13px;border:1px solid var(--divider-color);border-radius:13px;background:var(--secondary-background-color)}.label{display:block;color:var(--secondary-text-color);font-size:.75rem;margin-bottom:6px}.value{font-size:.94rem;font-weight:600;line-height:1.35;overflow-wrap:anywhere}
        .control{margin-top:22px}.control label{display:flex;justify-content:space-between;gap:12px;margin-bottom:10px}.control input[type=range]{appearance:none;width:100%;height:28px;background:transparent;cursor:pointer}.control input[type=range]::-webkit-slider-runnable-track{height:6px;border-radius:999px;background:var(--divider-color)}.control input[type=range]::-webkit-slider-thumb{appearance:none;width:20px;height:20px;margin-top:-7px;border:3px solid var(--card-background-color);border-radius:50%;background:var(--primary-color);box-shadow:0 0 0 1px var(--primary-color)}.control input[type=range]::-moz-range-track{height:6px;border-radius:999px;background:var(--divider-color)}.control input[type=range]::-moz-range-thumb{width:14px;height:14px;border:3px solid var(--card-background-color);border-radius:50%;background:var(--primary-color);box-shadow:0 0 0 1px var(--primary-color)}.expiry{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-top:12px;font-size:.82rem;color:var(--secondary-text-color)}.expiry select{border:1px solid var(--divider-color);border-radius:9px;padding:8px;background:var(--secondary-background-color);color:var(--primary-text-color);font:inherit}
        .hint{margin:9px 0 0;color:var(--secondary-text-color);font-size:.75rem;line-height:1.45}.actions{display:flex;justify-content:flex-end;flex-wrap:wrap;gap:10px;margin-top:18px}.actions button{border:0;border-radius:999px;padding:10px 16px;font:inherit;font-weight:600;cursor:pointer;background:var(--primary-color);color:var(--text-primary-color,#fff)}.actions .quiet{background:var(--secondary-background-color);color:var(--primary-text-color)}
      </style>
      <ha-card>
        <header><div><h2>${esc(this.config.title || "Heizung")}</h2><div class="caption">Raumtemperaturen und Heizbedarf</div></div><div><span class="version">v${SMART_HEATING_VERSION}</span><span class="count">${rooms.length} ${rooms.length === 1 ? "Raum" : "Räume"}</span></div></header>
        <section class="profiles"><div class="profiles-head"><div><h3>Profiltemperaturen</h3><p>Hausweite Profil-Grundwerte. Ein W100 setzt vorübergehend das aktuelle Ziel seiner zugeordneten Räume.</p></div></div><div class="profile-grid">${SMART_HEATING_PROFILE_FIELDS.map(([key, label]) => `<label class="profile-field"><span>${label}</span><span class="profile-value"><input type="number" min="5" max="30" step="0.5" value="${esc(profileTemps[key] ?? 20)}" data-profile-temperature="${key}"><em>°C</em></span></label>`).join("")}</div><div class="profiles-foot"><span data-profile-save-status>${profileEntity ? "Änderungen hier speichern oder auf der Seite Heizung bearbeiten." : "Heizungsintegration nicht gefunden."}</span><button data-action="save-profile-temperatures" ${profileEntity ? "" : "disabled"}>Temperaturen speichern</button></div></section>
        <section class="grid">${rooms.map((r,i)=>{
          const climate=states(r.climate), temp=states(r.temperature), demand=states(r.demand);
          const now=temp?.state && !["unknown","unavailable"].includes(temp.state) ? `${Number(temp.state).toFixed(1)}°` : "—";
          const target=this._roomTarget(r);
          const heating=["on","true"].includes(String(demand?.state).toLowerCase()) || climate?.attributes?.hvac_action === "heating";
          const profileLabel=SMART_HEATING_PROFILE_LABELS[r.active_profile] || SMART_HEATING_PROFILE_LABELS[states(r.profile)?.state] || "Profil —";
          return `<button class="room" data-room="${i}"><div class="top"><span class="name">${esc(r.name || climate?.attributes?.friendly_name || "Raum")}</span><span class="status ${heating?"heat":""}">${heating?"Heizt":"Leerlauf"}</span></div><div class="temps"><span class="current">${now}</span><span class="target">Ziel ${target != null?`${Number(target).toFixed(1)}°`:"—"}</span></div><div class="meta"><span>${esc(profileLabel)}</span><span>Details öffnen&nbsp; ↗</span></div></button>`;
        }).join("")}</section>
      </ha-card>
      <dialog aria-label="Raumdetails"><div class="detail"></div></dialog>`;
    if (focusedProfile) this.shadowRoot.querySelector(`[data-profile-temperature="${focusedProfile}"]`)?.focus();
    const dialog=this.shadowRoot.querySelector("dialog"), detail=this.shadowRoot.querySelector(".detail");
    this.shadowRoot.querySelectorAll(".room").forEach((button)=>button.addEventListener("click",()=>{
      const room=rooms[Number(button.dataset.room)], climate=states(room.climate), temp=states(room.temperature), demand=states(room.demand), decision=states(room.decision), profile=states(room.profile), warmup=states(room.warmup), residual=states(room.residual);
      const current=temp?.state && !["unknown","unavailable"].includes(temp.state) ? `${Number(temp.state).toFixed(1)} °C` : "nicht verfügbar";
      const target=this._roomTarget(room);
      const profileLabel=SMART_HEATING_PROFILE_LABELS[room.active_profile] || SMART_HEATING_PROFILE_LABELS[profile?.state] || "Kein Profil";
      const selectedSensor=states(room.temperature_sensor);
      const sensorName=selectedSensor?.attributes?.friendly_name || room.temperature_sensor || "Nicht zugeordnet";
      const reasonLabel=SMART_HEATING_REASON_LABELS[decision?.state] || decision?.state || "Noch keine Entscheidung";
      const w100Id=room.w100_binding?.entity_id;
      const w100Entity=states(w100Id);
      const w100StateValue=w100Id?.startsWith("climate.") ? w100Entity?.attributes?.temperature : w100Entity?.state;
      const w100RoomCount=room.w100_binding?.room_ids?.length || 1;
      const w100Active=Boolean(room.w100_active && room.temporary_target && Date.parse(room.temporary_target.expires_at)>Date.now());
      const w100Expiry=w100Active ? new Date(room.temporary_target.expires_at).toLocaleTimeString("de-DE",{hour:"2-digit",minute:"2-digit"}) : null;
      const w100Line=w100Id ? `<div class="sensor-line">W100: <strong>${esc(w100Entity?.attributes?.friendly_name || w100Id)}</strong>${Number.isFinite(Number(w100StateValue)) ? ` · Sollwert ${Number(w100StateValue).toFixed(1)} °C` : ""}${w100Active ? ` · Raumziel ${Number(room.temporary_target.temperature).toFixed(1)} °C bis ${esc(w100Expiry)}` : ""}${w100RoomCount>1 ? ` · wirkt in ${w100RoomCount} Räumen` : ""}</div>` : "";
      const expiryControl=w100Id ? `<div class="expiry"><span>W100-Ziel läuft ab</span><strong>${w100Active ? `um ${esc(w100Expiry)} Uhr` : "nach den eingestellten Ablaufregeln"}</strong></div>` : `<div class="expiry"><span>Override läuft ab nach</span><select class="ttl"><option value="60">1 Stunde</option><option value="120" selected>2 Stunden</option><option value="240">4 Stunden</option><option value="480">8 Stunden</option></select></div>`;
      const targetHint=w100Id ? "Der Zielwert ändert den zugeordneten W100 und gilt unabhängig vom Zeitplan bis zur Höchstdauer oder zum Tages-Reset." : "Der Wert gilt nur für diesen Raum und läuft nach der gewählten Zeit ab. Die Heizung übernimmt ihn, wenn „Thermostat aktiv steuern“ eingeschaltet ist.";
      detail.innerHTML=`<button class="close" aria-label="Schließen">×</button><h3>${esc(room.name || climate?.attributes?.friendly_name || "Raum")}</h3><div class="caption">Aktives Profil: ${esc(profileLabel)}${room.profile_mode==="schedule"?" · Zeitplan":""}${room.pilot?" · Pilotraum":""}</div><div class="hero"><strong>${esc(current)}</strong><span>Raumtemperatur</span></div><div class="sensor-line">Temperaturfühler: <strong>${esc(sensorName)}</strong>${selectedSensor?.state && !["unknown","unavailable"].includes(selectedSensor.state)?` · ${esc(Number(selectedSensor.state).toFixed(1))} °C`:" · kein Messwert"}</div>${w100Line}<div class="stats"><div class="stat"><span class="label">Heizbedarf</span><span class="value">${["on","true"].includes(String(demand?.state).toLowerCase())?"Wärme angefordert":"Kein Bedarf"}</span></div><div class="stat"><span class="label">Reglerstatus</span><span class="value">${esc(reasonLabel)}</span></div><div class="stat"><span class="label">Aufwärmrate</span><span class="value">${esc(warmup?.state ?? "—")} °C/h</span></div><div class="stat"><span class="label">Nachwärme</span><span class="value">${esc(residual?.state ?? "—")} °C</span></div></div><div class="control"><label><span>Aktuelles Raumziel</span><strong class="selected">${Number(target).toFixed(1)} °C</strong></label><input type="range" min="${w100Entity?.attributes?.min_temp ?? w100Entity?.attributes?.min ?? climate?.attributes?.min_temp ?? 5}" max="${w100Entity?.attributes?.max_temp ?? w100Entity?.attributes?.max ?? climate?.attributes?.max_temp ?? 30}" step="${w100Entity?.attributes?.target_temp_step ?? w100Entity?.attributes?.step ?? climate?.attributes?.target_temp_step ?? 0.5}" value="${Number(target)}">${expiryControl}<p class="hint">${targetHint}</p></div><div class="actions"><button class="quiet reset">Ziel zurücksetzen</button><button class="apply">${w100Id ? "W100 übernehmen" : "Ziel übernehmen"}</button></div>`;
      const slider=detail.querySelector("input"), selected=detail.querySelector(".selected"); slider.addEventListener("input",()=>selected.textContent=`${Number(slider.value).toFixed(1)} °C`);
      const closeDialog=()=>{this._dialogOpen=false;dialog.close();this.render();};
      detail.querySelector(".close").onclick=closeDialog;
      detail.querySelector(".apply").onclick=async()=>{try{if(w100Id){if(!w100Entity)throw new Error("Der zugeordnete W100 ist nicht verfügbar.");if(w100Id.startsWith("climate."))await this._hass.callService("climate","set_temperature",{entity_id:w100Id,temperature:Number(slider.value)});else if(w100Id.startsWith("input_number."))await this._hass.callService("input_number","set_value",{entity_id:w100Id,value:Number(slider.value)});else throw new Error("Der W100-Eingang hat einen nicht unterstützten Typ.");}else{await this._hass.callService("smart_heating","set_override",{room_id:room.room_id,temperature:Number(slider.value),source:"manual",ttl_minutes:Number(detail.querySelector(".ttl").value)});}closeDialog();}catch(error){detail.querySelector(".apply").textContent=error.message||"Speichern fehlgeschlagen";}};
      detail.querySelector(".reset").onclick=async()=>{try{if(w100Id)await this._hass.callService("smart_heating","clear_temporary_normal",{room_id:room.room_id});if(room.clear_override)await this._hass.callService("smart_heating","clear_override",{room_id:room.room_id});closeDialog();}catch(error){detail.querySelector(".reset").textContent=error.message||"Zurücksetzen fehlgeschlagen";}};
      dialog.addEventListener("cancel",()=>{this._dialogOpen=false;setTimeout(()=>this.render(),0);},{once:true});
      dialog.addEventListener("close",()=>{this._dialogOpen=false;},{once:true});
      dialog.addEventListener("click",(event)=>{if(event.target===dialog)closeDialog();});
      this._dialogOpen=true;
      dialog.showModal();
    }));
  }
}
customElements.define("smart-heating-card", SmartHeatingCard);
window.customCards = window.customCards || [];
window.customCards.push({type:"smart-heating-card", name:"Smart Heating", description:"Responsive multi-room heating overview with room detail overlay", preview:true});


