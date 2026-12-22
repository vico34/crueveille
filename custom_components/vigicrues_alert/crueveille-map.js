class CrueVeilleMap extends HTMLElement {
  setConfig(config) {
    if (!config.entity) throw new Error("Indiquez le capteur de hauteur locale.");
    this.config = config;
    this.signature = null;
    this.render();
  }

  set hass(value) {
    this.current = value;
    this.render();
  }

  async render() {
    const hass = this.current;
    if (!hass || !this.config) return;
    const local = this.config.entity;
    const device = hass.entities?.[local]?.device_id;
    const stations = Object.values(hass.states).filter(state =>
      device && hass.entities[state.entity_id]?.device_id === device &&
      Object.hasOwn(state.attributes, "peak_delay_min") &&
      Number.isFinite(state.attributes.latitude) && Number.isFinite(state.attributes.longitude)
    );
    const ids = [local, ...stations.map(state => state.entity_id).sort()];
    const key = JSON.stringify(ids);
    if (this.signature !== key) {
      this.signature = key;
      const helpers = await window.loadCardHelpers();
      if (this.signature !== key) return;
      this.map = helpers.createCardElement({type: "map", entities: ids, aspect_ratio: "65%"});
      const card = document.createElement("ha-card");
      card.header = this.config.title || "CrueVeille";
      this.rows = document.createElement("div");
      this.rows.style.padding = "8px 16px 16px";
      card.append(this.map, this.rows);
      this.replaceChildren(card);
    }
    if (!this.map) return;
    this.map.hass = this.current;
    this.rows.replaceChildren(...ids.map(id => {
      const state = this.current.states[id];
      const attrs = state?.attributes || {};
      const button = document.createElement("button");
      button.style.cssText = "display:flex;align-items:center;justify-content:space-between;width:100%;padding:12px 0;background:none;color:inherit;font:inherit;border:0;border-bottom:1px solid var(--divider-color);cursor:pointer";
      button.textContent = attrs.name || attrs.station_name || attrs.friendly_name || id;
      const values = document.createElement("strong");
      values.style.whiteSpace = "nowrap";
      values.textContent = Number.isFinite(Number(state?.state)) ? state.state + " " + attrs.unit_of_measurement : "Indisponible";
      if (attrs.rise_cm_h != null) values.textContent += " · " + attrs.rise_cm_h + " cm/h";
      button.append(values);
      button.onclick = () => this.dispatchEvent(new CustomEvent("hass-more-info", {
        bubbles: true, composed: true, detail: {entityId: id}
      }));
      return button;
    }));
  }
}
if (!customElements.get("crueveille-map")) customElements.define("crueveille-map", CrueVeilleMap);
