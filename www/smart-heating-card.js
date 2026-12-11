/* Smart Heating Control: responsive overview with an in-card room detail dialog. */
class SmartHeatingCard extends HTMLElement {
  setConfig(config) {
    if (!Array.isArray(config.rooms) || config.rooms.length === 0) {
      throw new Error("Add at least one room with a climate entity.");
    }
    this.config = config;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this.render();
  }

  set hass(hass) {
    this._hass = hass;
    if (this.shadowRoot && this.config) this.render();
  }

  getCardSize() { return Math.max(3, (this.config?.rooms?.length || 2) * 2); }

  render() {
    const rooms = this.config.rooms;
    const states = (id) => this._hass?.states?.[id];
    const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
    this.shadowRoot.innerHTML = `
      <style>
        :host{display:block;color:var(--primary-text-color);font-family:var(--paper-font-body1_-_font-family,inherit)}
        ha-card{overflow:hidden;border-radius:var(--ha-card-border-radius,20px);background:var(--ha-card-background,var(--card-background-color));}
        header{padding:22px 24px 14px;display:flex;align-items:center;justify-content:space-between;gap:12px}
        h2{font-size:1.15rem;margin:0;font-weight:650;letter-spacing:-.02em} .caption{color:var(--secondary-text-color);font-size:.84rem;margin-top:5px}
        .count{border-radius:999px;background:var(--secondary-background-color);padding:7px 11px;font-size:.78rem;color:var(--secondary-text-color)}
        .grid{padding:8px 16px 18px;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,235px),1fr));gap:12px}
        button.room{font:inherit;text-align:left;color:inherit;border:1px solid var(--divider-color);background:var(--secondary-background-color);border-radius:16px;padding:16px;cursor:pointer;transition:transform .16s,border-color .16s;min-height:145px}
        button.room:hover{transform:translateY(-2px);border-color:var(--primary-color)} button.room:focus-visible{outline:2px solid var(--primary-color)}
        .top{display:flex;align-items:center;justify-content:space-between;gap:8px}.name{font-weight:620}.status{font-size:.72rem;border-radius:999px;padding:5px 8px;background:var(--disabled-color);white-space:nowrap}
        .status.heat{background:color-mix(in srgb,var(--state-climate-heat-color,#ef6c00) 18%,transparent);color:var(--state-climate-heat-color,#ef6c00)}
        .temps{display:flex;align-items:baseline;gap:7px;margin:17px 0 8px}.current{font-size:1.8rem;font-weight:650;letter-spacing:-.04em}.target{font-size:.88rem;color:var(--secondary-text-color)}
        .meta{font-size:.78rem;color:var(--secondary-text-color);display:flex;justify-content:space-between;gap:8px}
        dialog{color:var(--primary-text-color);background:var(--card-background-color);border:0;border-radius:24px;padding:0;width:min(480px,calc(100vw - 32px));max-height:calc(100vh - 48px);box-shadow:0 12px 50px #0005}
        dialog::backdrop{background:#0007;backdrop-filter:blur(3px)}.detail{padding:24px}.detail h3{margin:0;font-size:1.25rem}.close{float:right;border:0;background:transparent;color:inherit;font-size:1.4rem;cursor:pointer}
        .hero{margin:22px 0;display:flex;align-items:baseline;gap:10px}.hero strong{font-size:2.6rem;letter-spacing:-.05em}.hero span{color:var(--secondary-text-color)}
        .stats{display:grid;grid-template-columns:1fr 1fr;gap:10px}.stat{padding:12px;border-radius:12px;background:var(--secondary-background-color)}.label{display:block;color:var(--secondary-text-color);font-size:.75rem;margin-bottom:5px}.value{font-size:.95rem;font-weight:550;overflow-wrap:anywhere}
        .control{margin-top:20px}.control label{display:flex;justify-content:space-between;margin-bottom:8px}.control input{width:100%;accent-color:var(--primary-color)}
        .actions{display:flex;justify-content:flex-end;gap:10px;margin-top:18px} .actions button{border:0;border-radius:999px;padding:10px 16px;font:inherit;cursor:pointer;background:var(--primary-color);color:var(--text-primary-color,#fff)}.actions .quiet{background:var(--secondary-background-color);color:var(--primary-text-color)}
      </style>
      <ha-card>
        <header><div><h2>${esc(this.config.title || "Heizung")}</h2><div class="caption">Raumtemperaturen und Heizbedarf</div></div><div class="count">${rooms.length} ${rooms.length === 1 ? "Raum" : "Räume"}</div></header>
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
    const dialog=this.shadowRoot.querySelector("dialog"), detail=this.shadowRoot.querySelector(".detail");
    this.shadowRoot.querySelectorAll(".room").forEach((button)=>button.addEventListener("click",()=>{
      const room=rooms[Number(button.dataset.room)], climate=states(room.climate), temp=states(room.temperature), demand=states(room.demand), decision=states(room.decision), profile=states(room.profile), warmup=states(room.warmup), residual=states(room.residual);
      const current=temp?.state && !["unknown","unavailable"].includes(temp.state) ? `${Number(temp.state).toFixed(1)} °C` : "nicht verfügbar";
      const target=climate?.attributes?.temperature ?? Number(climate?.attributes?.temperature ?? 20);
      const profileLabel={normal:"Normal",night:"Nacht",comfort:"Komfort",eco:"Eco",away:"Abwesend"}[profile?.state] || "Heizprofil";
      detail.innerHTML=`<button class="close" aria-label="Schließen">×</button><h3>${esc(room.name || climate?.attributes?.friendly_name || "Raum")}</h3><div class="caption">${esc(profileLabel)}${room.pilot?" · Pilotraum":""}</div><div class="hero"><strong>${esc(current)}</strong><span>Raumtemperatur</span></div><div class="stats"><div class="stat"><span class="label">Regelung</span><span class="value">${["on","true"].includes(String(demand?.state).toLowerCase())?"Heizbedarf":"Leerlauf"}</span></div><div class="stat"><span class="label">Entscheidung</span><span class="value">${esc(decision?.state || "—")}</span></div><div class="stat"><span class="label">Aufwärmrate</span><span class="value">${esc(warmup?.state ?? "—")} °C/h</span></div><div class="stat"><span class="label">Nachwärme</span><span class="value">${esc(residual?.state ?? "—")} °C</span></div></div><div class="control"><label><span>Manuelles Ziel</span><strong class="selected">${Number(target).toFixed(1)} °C</strong></label><input type="range" min="${climate?.attributes?.min_temp ?? 5}" max="${climate?.attributes?.max_temp ?? 30}" step="0.5" value="${Number(target)}"></div><div class="actions"><button class="quiet reset">Override löschen</button><button class="apply">Ziel übernehmen</button></div>`;
      const slider=detail.querySelector("input"), selected=detail.querySelector(".selected"); slider.addEventListener("input",()=>selected.textContent=`${Number(slider.value).toFixed(1)} °C`);
      detail.querySelector(".close").onclick=()=>dialog.close();
      detail.querySelector(".apply").onclick=()=>{this._hass.callService("climate","set_temperature",{entity_id:room.climate,temperature:Number(slider.value)});dialog.close();};
      detail.querySelector(".reset").onclick=()=>{if(room.clear_override)this._hass.callService("smart_heating","clear_override",{room_id:room.room_id});dialog.close();};
      dialog.showModal();
    }));
    dialog.addEventListener("click",(event)=>{if(event.target===dialog)dialog.close();});
  }
}
customElements.define("smart-heating-card", SmartHeatingCard);
window.customCards = window.customCards || [];
window.customCards.push({type:"smart-heating-card", name:"Smart Heating", description:"Responsive multi-room heating overview with room detail overlay", preview:true});

