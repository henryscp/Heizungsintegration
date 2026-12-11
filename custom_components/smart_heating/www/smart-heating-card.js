/* Smart Heating Control: responsive overview with an in-card room detail dialog. */
const SMART_HEATING_VERSION = "0.4.1";
const SMART_HEATING_PROFILE_FIELDS = [
  ["normal_temperature", "Normal"],
  ["night_temperature", "Nacht"],
  ["comfort_temperature", "Komfort"],
  ["eco_temperature", "Eco"],
  ["away_temperature", "Abwesend"],
];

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
      room.pilot = Boolean(attributes.office_pilot);
    }
    return [...groups.values()].map((room) => ({
      ...room,
      temperature: room.metrics.current_temperature,
      demand: room.metrics.demand,
      decision: room.metrics.decision,
      warmup: room.metrics.warmup_rate,
      residual: room.metrics.residual_heat,
      profile: profileEntityId,
      clear_override: true,
    }));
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
        dialog{color:var(--primary-text-color);background:var(--card-background-color);border:0;border-radius:24px;padding:0;width:min(480px,calc(100vw - 32px));max-height:calc(100vh - 48px);box-shadow:0 12px 50px #0005}
        dialog::backdrop{background:#0007;backdrop-filter:blur(3px)}.detail{padding:24px}.detail h3{margin:0;font-size:1.25rem}.close{float:right;border:0;background:transparent;color:inherit;font-size:1.4rem;cursor:pointer}
        .hero{margin:22px 0;display:flex;align-items:baseline;gap:10px}.hero strong{font-size:2.6rem;letter-spacing:-.05em}.hero span{color:var(--secondary-text-color)}.sensor-line{margin-top:12px;padding:10px 12px;border-radius:10px;background:var(--secondary-background-color);font-size:.78rem;color:var(--secondary-text-color);overflow-wrap:anywhere}.sensor-line strong{color:var(--primary-text-color);font-weight:550}
        .stats{display:grid;grid-template-columns:1fr 1fr;gap:10px}.stat{padding:12px;border-radius:12px;background:var(--secondary-background-color)}.label{display:block;color:var(--secondary-text-color);font-size:.75rem;margin-bottom:5px}.value{font-size:.95rem;font-weight:550;overflow-wrap:anywhere}
        .control{margin-top:20px}.control label{display:flex;justify-content:space-between;margin-bottom:8px}.control input[type=range]{width:100%;accent-color:var(--primary-color)}.expiry{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-top:14px;font-size:.82rem;color:var(--secondary-text-color)}.expiry select{border:1px solid var(--divider-color);border-radius:9px;padding:8px;background:var(--secondary-background-color);color:var(--primary-text-color);font:inherit}
        .actions{display:flex;justify-content:flex-end;gap:10px;margin-top:18px} .actions button{border:0;border-radius:999px;padding:10px 16px;font:inherit;cursor:pointer;background:var(--primary-color);color:var(--text-primary-color,#fff)}.actions .quiet{background:var(--secondary-background-color);color:var(--primary-text-color)}
      </style>
      <ha-card>
        <header><div><h2>${esc(this.config.title || "Heizung")}</h2><div class="caption">Raumtemperaturen und Heizbedarf</div></div><div><span class="version">v${SMART_HEATING_VERSION}</span><span class="count">${rooms.length} ${rooms.length === 1 ? "Raum" : "Räume"}</span></div></header>
        <section class="profiles"><div class="profiles-head"><div><h3>Profiltemperaturen</h3><p>Diese fünf Zielwerte gelten hausweit.</p></div></div><div class="profile-grid">${SMART_HEATING_PROFILE_FIELDS.map(([key, label]) => `<label class="profile-field"><span>${label}</span><span class="profile-value"><input type="number" min="5" max="30" step="0.5" value="${esc(profileTemps[key] ?? 20)}" data-profile-temperature="${key}"><em>°C</em></span></label>`).join("")}</div><div class="profiles-foot"><span data-profile-save-status>${profileEntity ? "Änderungen hier speichern oder auf der Seite Heizung bearbeiten." : "Heizungsintegration nicht gefunden."}</span><button data-action="save-profile-temperatures" ${profileEntity ? "" : "disabled"}>Temperaturen speichern</button></div></section>
        <section class="grid">${rooms.map((r,i)=>{
          const climate=states(r.climate), temp=states(r.temperature), demand=states(r.demand);
          const now=temp?.state && !["unknown","unavailable"].includes(temp.state) ? `${Number(temp.state).toFixed(1)}°` : "—";
          const target=climate?.attributes?.temperature ?? climate?.attributes?.current_temperature;
          const heating=["on","true"].includes(String(demand?.state).toLowerCase()) || climate?.attributes?.hvac_action === "heating";
          const profileLabel={normal:"Normal",night:"Nacht",comfort:"Komfort",eco:"Eco",away:"Abwesend"}[states(r.profile)?.state] || "Profil —";
          return `<button class="room" data-room="${i}"><div class="top"><span class="name">${esc(r.name || climate?.attributes?.friendly_name || "Raum")}</span><span class="status ${heating?"heat":""}">${heating?"Heizt":"Leerlauf"}</span></div><div class="temps"><span class="current">${now}</span><span class="target">Ziel ${target != null?`${Number(target).toFixed(1)}°`:"—"}</span></div><div class="meta"><span>${esc(profileLabel)}</span><span>Details öffnen&nbsp; ↗</span></div></button>`;
        }).join("")}</section>
      </ha-card>
      <dialog aria-label="Raumdetails"><div class="detail"></div></dialog>`;
    if (focusedProfile) this.shadowRoot.querySelector(`[data-profile-temperature="${focusedProfile}"]`)?.focus();
    const dialog=this.shadowRoot.querySelector("dialog"), detail=this.shadowRoot.querySelector(".detail");
    this.shadowRoot.querySelectorAll(".room").forEach((button)=>button.addEventListener("click",()=>{
      const room=rooms[Number(button.dataset.room)], climate=states(room.climate), temp=states(room.temperature), demand=states(room.demand), decision=states(room.decision), profile=states(room.profile), warmup=states(room.warmup), residual=states(room.residual);
      const current=temp?.state && !["unknown","unavailable"].includes(temp.state) ? `${Number(temp.state).toFixed(1)} °C` : "nicht verfügbar";
      const target=climate?.attributes?.temperature ?? Number(climate?.attributes?.temperature ?? 20);
      const profileLabel={normal:"Normal",night:"Nacht",comfort:"Komfort",eco:"Eco",away:"Abwesend"}[profile?.state] || "Heizprofil";
      const selectedSensor=states(room.temperature_sensor);
      const sensorName=selectedSensor?.attributes?.friendly_name || room.temperature_sensor || "Nicht zugeordnet";
      detail.innerHTML=`<button class="close" aria-label="Schließen">×</button><h3>${esc(room.name || climate?.attributes?.friendly_name || "Raum")}</h3><div class="caption">${esc(profileLabel)}${room.pilot?" · Pilotraum":""}</div><div class="hero"><strong>${esc(current)}</strong><span>Raumtemperatur</span></div><div class="sensor-line">Temperaturfühler: <strong>${esc(sensorName)}</strong>${selectedSensor?.state && !["unknown","unavailable"].includes(selectedSensor.state)?` · ${esc(Number(selectedSensor.state).toFixed(1))} °C`:" · kein Messwert"}</div><div class="stats"><div class="stat"><span class="label">Regelung</span><span class="value">${["on","true"].includes(String(demand?.state).toLowerCase())?"Heizbedarf":"Leerlauf"}</span></div><div class="stat"><span class="label">Entscheidung</span><span class="value">${esc(decision?.state || "—")}</span></div><div class="stat"><span class="label">Aufwärmrate</span><span class="value">${esc(warmup?.state ?? "—")} °C/h</span></div><div class="stat"><span class="label">Nachwärme</span><span class="value">${esc(residual?.state ?? "—")} °C</span></div></div><div class="control"><label><span>Manuelles Ziel</span><strong class="selected">${Number(target).toFixed(1)} °C</strong></label><input type="range" min="${climate?.attributes?.min_temp ?? 5}" max="${climate?.attributes?.max_temp ?? 30}" step="0.5" value="${Number(target)}"><div class="expiry"><span>Override läuft ab nach</span><select class="ttl"><option value="60">1 Stunde</option><option value="120" selected>2 Stunden</option><option value="240">4 Stunden</option><option value="480">8 Stunden</option></select></div></div><div class="actions"><button class="quiet reset">Override löschen</button><button class="apply">Ziel übernehmen</button></div>`;
      const slider=detail.querySelector("input"), selected=detail.querySelector(".selected"); slider.addEventListener("input",()=>selected.textContent=`${Number(slider.value).toFixed(1)} °C`);
      const closeDialog=()=>{this._dialogOpen=false;dialog.close();this.render();};
      detail.querySelector(".close").onclick=closeDialog;
      detail.querySelector(".apply").onclick=async()=>{try{await this._hass.callService("smart_heating","set_override",{room_id:room.room_id,temperature:Number(slider.value),source:"manual",ttl_minutes:Number(detail.querySelector(".ttl").value)});closeDialog();}catch(error){detail.querySelector(".apply").textContent=error.message||"Speichern fehlgeschlagen";}};
      detail.querySelector(".reset").onclick=async()=>{if(room.clear_override)await this._hass.callService("smart_heating","clear_override",{room_id:room.room_id});closeDialog();};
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

