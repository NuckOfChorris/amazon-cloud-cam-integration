/*
 * The motion zones page of the Cloud Cam integration.
 *
 * Shows a camera's picture and the rectangles in which the camera ignores
 * motion. A zone is drawn by dragging on the picture, moved by dragging it,
 * and changed in size by its corners and edges. Zones are whole per cents of
 * the picture (left, top, width, height), as the camera keeps them.
 *
 * Home Assistant loads this file as a custom panel and gives the element its
 * `hass` object and its `route`. It needs nothing else: no library, no build.
 */

const PER_CENT = 100;
// The smallest zone that is kept, per cent of the picture each way. A drag
// shorter than this is a click, not a zone.
const ZONE_MIN = 2;
// The picture's shape until the picture itself says: the camera's 1920 x 1080.
const SHAPE_DEFAULT = "16 / 9";
// Where a zone can be held to change its size: corners and edges.
const HANDLES = ["nw", "n", "ne", "e", "se", "s", "sw", "w"];
const WS = {
  cameras: "cloud_cam/zones/cameras",
  get: "cloud_cam/zones/get",
  picture: "cloud_cam/zones/picture",
  set: "cloud_cam/zones/set",
};

const STYLE = `
  :host {
    display: block;
    min-height: 100vh;
    background: var(--primary-background-color, #fafafa);
    color: var(--primary-text-color, #212121);
    font-family: var(--ha-font-family-body, var(--paper-font-body1_-_font-family, Roboto, sans-serif));
    -webkit-font-smoothing: antialiased;
  }
  header {
    display: flex;
    align-items: center;
    gap: 8px;
    height: var(--header-height, 56px);
    padding: 0 12px;
    background: var(--app-header-background-color, var(--primary-color, #03a9f4));
    color: var(--app-header-text-color, #fff);
    box-sizing: border-box;
    position: sticky;
    top: 0;
    z-index: 2;
  }
  header h1 {
    font-size: 20px;
    font-weight: 400;
    margin: 0;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  header button {
    background: none;
    border: none;
    color: inherit;
    font-size: 24px;
    line-height: 1;
    width: 40px;
    height: 40px;
    border-radius: 50%;
    cursor: pointer;
  }
  header button:hover { background: rgba(255, 255, 255, 0.15); }
  main {
    max-width: 1100px;
    margin: 0 auto;
    padding: 16px;
    box-sizing: border-box;
  }
  .card {
    background: var(--card-background-color, #fff);
    border: 1px solid var(--divider-color, #e0e0e0);
    border-radius: var(--ha-card-border-radius, 12px);
    padding: 16px;
    margin-bottom: 16px;
  }
  p { margin: 0 0 12px 0; line-height: 1.5; }
  p:last-child { margin-bottom: 0; }
  .muted { color: var(--secondary-text-color, #727272); }
  #stage {
    position: relative;
    width: 100%;
    /* never taller than the window leaves room for */
    max-width: calc((100vh - 220px) * var(--shape-ratio, 1.7778));
    min-width: 240px;
    margin: 0 auto;
    aspect-ratio: var(--shape, 16 / 9);
    background: #20242a;
    /* square corners: a rounded one would be a place where a drag cannot begin;
       nothing is cut off, so that a zone at the edge keeps its whole handles */
    user-select: none;
    -webkit-user-select: none;
    outline: none;
  }
  #stage:focus-visible { box-shadow: 0 0 0 2px var(--primary-color, #03a9f4); }
  #picture {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    display: block;
    pointer-events: none;
  }
  #picture[hidden] { display: none; }
  #nopicture {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: 16px;
    color: #c8ccd2;
  }
  #nopicture[hidden] { display: none; }
  #layer {
    position: absolute;
    inset: 0;
    cursor: crosshair;
    touch-action: none;
  }
  .zone {
    position: absolute;
    box-sizing: border-box;
    border: 2px solid var(--zone-colour, #ff9800);
    background:
      repeating-linear-gradient(45deg, rgba(255, 152, 0, 0.30) 0 6px, rgba(255, 152, 0, 0.14) 6px 12px);
    cursor: move;
  }
  .zone.selected {
    border-color: #fff;
    box-shadow: 0 0 0 2px var(--zone-colour, #ff9800);
  }
  .zone .label {
    position: absolute;
    left: 4px;
    top: 4px;
    min-width: 20px;
    padding: 0 6px;
    line-height: 20px;
    border-radius: 10px;
    background: var(--zone-colour, #ff9800);
    color: #000;
    font-size: 12px;
    font-weight: 500;
    text-align: center;
    pointer-events: none;
  }
  .handle {
    position: absolute;
    width: 14px;
    height: 14px;
    margin: -7px 0 0 -7px;
    background: #fff;
    border: 2px solid var(--zone-colour, #ff9800);
    border-radius: 50%;
    box-sizing: border-box;
  }
  /* a larger area to catch a finger */
  .handle::after { content: ""; position: absolute; inset: -10px; }
  .handle.nw { left: 0; top: 0; cursor: nwse-resize; }
  .handle.n { left: 50%; top: 0; cursor: ns-resize; }
  .handle.ne { left: 100%; top: 0; cursor: nesw-resize; }
  .handle.e { left: 100%; top: 50%; cursor: ew-resize; }
  .handle.se { left: 100%; top: 100%; cursor: nwse-resize; }
  .handle.s { left: 50%; top: 100%; cursor: ns-resize; }
  .handle.sw { left: 0; top: 100%; cursor: nesw-resize; }
  .handle.w { left: 0; top: 50%; cursor: ew-resize; }
  #bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    margin-top: 12px;
  }
  #bar .space { flex: 1; }
  button.action {
    font: inherit;
    font-weight: 500;
    padding: 8px 16px;
    border-radius: 18px;
    border: 1px solid var(--divider-color, #e0e0e0);
    background: var(--card-background-color, #fff);
    color: var(--primary-color, #03a9f4);
    cursor: pointer;
  }
  button.action.primary {
    background: var(--primary-color, #03a9f4);
    border-color: var(--primary-color, #03a9f4);
    color: var(--text-primary-color, #fff);
  }
  button.action:disabled { opacity: 0.45; cursor: default; }
  #message { min-height: 1.5em; margin-top: 12px; }
  #message.error { color: var(--error-color, #db4437); }
  #message.good { color: var(--success-color, #43a047); }
  ul { list-style: none; margin: 0; padding: 0; }
  li {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 8px 0;
    border-top: 1px solid var(--divider-color, #e0e0e0);
    cursor: pointer;
  }
  li:first-child { border-top: none; }
  li.selected .name { font-weight: 500; }
  li .name { min-width: 64px; }
  li .where { flex: 1; }
  li button { padding: 4px 12px; }
  a { color: var(--primary-color, #03a9f4); }
`;

const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

/* A zone while it is worked on: left, top, right, bottom in per cent, not yet whole numbers. */
const toBox = ([left, top, width, height]) => ({ l: left, t: top, r: left + width, b: top + height });

/* The zone as the camera keeps it: whole per cents inside the picture, at least 1 each way. */
const toZone = (box) => {
  const left = clamp(Math.round(Math.min(box.l, box.r)), 0, PER_CENT - 1);
  const top = clamp(Math.round(Math.min(box.t, box.b)), 0, PER_CENT - 1);
  const right = clamp(Math.round(Math.max(box.l, box.r)), left + 1, PER_CENT);
  const bottom = clamp(Math.round(Math.max(box.t, box.b)), top + 1, PER_CENT);
  return [left, top, right - left, bottom - top];
};

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

class CloudCamZonesPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._zones = []; // as on the page: [left, top, width, height] each
    this._stored = []; // as on the camera
    this._max = 0;
    this._selected = -1;
    this._drag = null;
    this._entryId = null;
    this._info = null;
    this._started = false;
    this._busy = false;
    this._leaving = (event) => {
      if (this._dirty()) {
        event.preventDefault();
        event.returnValue = "";
      }
    };
  }

  /* ---- what Home Assistant gives the panel ---- */

  set hass(hass) {
    this._hass = hass;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) menu.hass = hass;
    this._begin();
    this._showMotion();
  }

  get hass() {
    return this._hass;
  }

  set narrow(narrow) {
    this._narrow = narrow;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) menu.narrow = narrow;
  }

  set route(route) {
    this._route = route;
    this._begin();
  }

  set panel(panel) {
    this._panel = panel;
  }

  connectedCallback() {
    this._build();
    window.addEventListener("beforeunload", this._leaving);
    this._begin();
  }

  disconnectedCallback() {
    window.removeEventListener("beforeunload", this._leaving);
  }

  /* ---- the page's fixed parts ---- */

  _build() {
    if (this._built) return;
    this._built = true;
    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <header>
        <ha-menu-button></ha-menu-button>
        <button id="back" title="Back" aria-label="Back">&#8592;</button>
        <h1 id="title">Motion zones</h1>
      </header>
      <main>
        <div class="card" id="chooser" hidden></div>
        <div id="editor" hidden>
          <div class="card">
            <p>The camera ignores movement inside a zone: a road, a tree in the wind, a television.
              <b>Drag on the picture</b> to draw a zone. Drag a zone to move it, and its corners and edges
              to change its size. <span id="most"></span></p>
            <div id="stage" tabindex="0" aria-label="The camera's picture with its motion zones">
              <img id="picture" alt="" draggable="false" hidden>
              <div id="nopicture"></div>
              <div id="layer"></div>
            </div>
            <div id="bar">
              <button class="action primary" id="save" disabled>Save</button>
              <button class="action" id="undo" disabled>Undo changes</button>
              <button class="action" id="clear">Remove all</button>
              <span class="space"></span>
              <button class="action" id="refresh">New picture</button>
            </div>
            <div id="message" role="status"></div>
          </div>
          <div class="card">
            <ul id="list"></ul>
            <p class="muted" id="none">No zones: the camera looks for motion in the whole picture.</p>
          </div>
          <div class="card" id="motioncard" hidden>
            <p><b>What the camera sees now:</b> <span id="motion"></span></p>
            <p class="muted">Save the zones, then move where a zone is: the level should stay low there.
              It follows the camera every few seconds.</p>
          </div>
        </div>
      </main>`;
    const $ = (id) => this.shadowRoot.getElementById(id);
    this._el = {
      title: $("title"), chooser: $("chooser"), editor: $("editor"), most: $("most"),
      stage: $("stage"), picture: $("picture"), nopicture: $("nopicture"), layer: $("layer"),
      save: $("save"), undo: $("undo"), clear: $("clear"), refresh: $("refresh"),
      message: $("message"), list: $("list"), none: $("none"),
      motioncard: $("motioncard"), motion: $("motion"),
    };
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    menu.hass = this._hass;
    menu.narrow = this._narrow;
    $("back").addEventListener("click", () => history.back());
    this._el.save.addEventListener("click", () => this._save());
    this._el.undo.addEventListener("click", () => {
      this._zones = this._stored.map((zone) => [...zone]);
      this._selected = -1;
      this._say("");
      this._draw();
    });
    this._el.clear.addEventListener("click", () => {
      this._zones = [];
      this._selected = -1;
      this._draw();
    });
    this._el.refresh.addEventListener("click", () => this._loadPicture());
    this._el.picture.addEventListener("load", () => {
      const { naturalWidth: w, naturalHeight: h } = this._el.picture;
      if (w && h) {
        this._el.stage.style.setProperty("--shape", `${w} / ${h}`);
        this._el.stage.style.setProperty("--shape-ratio", String(w / h));
      }
    });
    const layer = this._el.layer;
    layer.addEventListener("pointerdown", (event) => this._down(event));
    layer.addEventListener("pointermove", (event) => this._move(event));
    layer.addEventListener("pointerup", (event) => this._up(event));
    layer.addEventListener("pointercancel", () => this._cancel());
    this._el.stage.addEventListener("keydown", (event) => this._key(event));
  }

  /* ---- reading from Home Assistant ---- */

  _entryFromAddress() {
    const fromRoute = ((this._route && this._route.path) || "").replace(/^\/+|\/+$/g, "");
    if (fromRoute) return fromRoute;
    return new URLSearchParams(window.location.search).get("config_entry");
  }

  async _begin() {
    if (this._started || !this._hass || !this._built || !this.isConnected) return;
    this._started = true;
    try {
      const entryId = this._entryFromAddress();
      if (entryId) {
        await this._open(entryId);
        return;
      }
      const cameras = (await this._hass.callWS({ type: WS.cameras })).filter((camera) => camera.zones);
      if (cameras.length === 1) {
        await this._open(cameras[0].entry_id);
        return;
      }
      this._choose(cameras);
    } catch (err) {
      this._fail(err);
    }
  }

  _choose(cameras) {
    const chooser = this._el.chooser;
    chooser.hidden = false;
    chooser.textContent = "";
    const text = document.createElement("p");
    text.textContent = cameras.length
      ? "Which camera?"
      : "No camera that is set up has motion zones. They need firmware with the control service at level 8 or later.";
    chooser.append(text);
    for (const camera of cameras) {
      const line = document.createElement("p");
      const link = document.createElement("a");
      link.href = `${this._base()}/${camera.entry_id}`;
      link.textContent = camera.title;
      line.append(link);
      chooser.append(line);
    }
  }

  _base() {
    return (this._route && this._route.prefix) || "/cloud-cam-zones";
  }

  _fail(err) {
    const chooser = this._el.chooser;
    chooser.hidden = false;
    this._el.editor.hidden = true;
    chooser.textContent = `The zones could not be read: ${(err && err.message) || err}`;
  }

  async _open(entryId) {
    this._entryId = entryId;
    this._info = await this._hass.callWS({ type: WS.get, entry_id: entryId });
    this._max = this._info.max;
    this._stored = this._info.zones.map((zone) => [...zone]);
    this._zones = this._info.zones.map((zone) => [...zone]);
    this._el.title.textContent = `Motion zones: ${this._info.title}`;
    this._el.most.textContent = `The camera takes up to ${this._max} zones.`;
    this._el.editor.hidden = false;
    this._el.motioncard.hidden = !this._info.motion_entity_id && !this._info.motion_level_entity_id;
    this._draw();
    this._showMotion();
    await this._loadPicture();
  }

  async _loadPicture() {
    const { picture, nopicture, refresh } = this._el;
    refresh.disabled = true;
    try {
      const answer = await this._hass.callWS({ type: WS.picture, entry_id: this._entryId });
      picture.src = `data:${answer.content_type};base64,${answer.data}`;
      picture.hidden = false;
      nopicture.hidden = true;
    } catch (err) {
      picture.hidden = true;
      nopicture.hidden = false;
      nopicture.textContent = this._info && this._info.privacy
        ? "Privacy is on: the camera gives no picture. The zones can still be changed."
        : `No picture from the camera (${(err && err.message) || err}). The zones can still be changed.`;
    } finally {
      refresh.disabled = false;
    }
  }

  async _save() {
    if (this._busy) return;
    this._busy = true;
    this._say("Storing ...");
    this._buttons();
    try {
      const answer = await this._hass.callWS({ type: WS.set, entry_id: this._entryId, zones: this._zones });
      this._stored = answer.zones.map((zone) => [...zone]);
      this._zones = answer.zones.map((zone) => [...zone]);
      this._selected = -1;
      this._say(
        this._stored.length
          ? `Stored on the camera: ${this._stored.length} ${this._stored.length === 1 ? "zone" : "zones"}.`
          : "Stored on the camera: no zones.",
        "good",
      );
    } catch (err) {
      this._say(`Not stored: ${(err && err.message) || err}`, "error");
    } finally {
      this._busy = false;
      this._draw();
    }
  }

  /* ---- showing ---- */

  _dirty() {
    return !same(this._zones, this._stored);
  }

  _say(text, kind = "") {
    this._el.message.textContent = text;
    this._el.message.className = kind;
  }

  _buttons() {
    const dirty = this._dirty();
    this._el.save.disabled = this._busy || !dirty;
    this._el.undo.disabled = this._busy || !dirty;
    this._el.clear.disabled = this._busy || !this._zones.length;
  }

  _place(element, zone) {
    element.style.left = `${zone[0]}%`;
    element.style.top = `${zone[1]}%`;
    element.style.width = `${zone[2]}%`;
    element.style.height = `${zone[3]}%`;
  }

  _draw() {
    const { layer, list, none } = this._el;
    layer.textContent = "";
    list.textContent = "";
    this._zones.forEach((zone, index) => {
      const element = document.createElement("div");
      element.className = index === this._selected ? "zone selected" : "zone";
      element.dataset.index = String(index);
      this._place(element, zone);
      const label = document.createElement("span");
      label.className = "label";
      label.textContent = String(index + 1);
      element.append(label);
      if (index === this._selected) {
        for (const handle of HANDLES) {
          const grip = document.createElement("div");
          grip.className = `handle ${handle}`;
          grip.dataset.handle = handle;
          element.append(grip);
        }
      }
      layer.append(element);

      const line = document.createElement("li");
      if (index === this._selected) line.className = "selected";
      const name = document.createElement("span");
      name.className = "name";
      name.textContent = `Zone ${index + 1}`;
      const where = document.createElement("span");
      where.className = "where muted";
      where.textContent =
        `${zone[2]} % wide, ${zone[3]} % high, ${zone[0]} % from the left, ${zone[1]} % from the top`;
      const remove = document.createElement("button");
      remove.className = "action";
      remove.textContent = "Remove";
      remove.addEventListener("click", (event) => {
        event.stopPropagation();
        this._remove(index);
      });
      line.addEventListener("click", () => {
        this._selected = index;
        this._draw();
      });
      line.append(name, where, remove);
      list.append(line);
    });
    none.hidden = this._zones.length > 0;
    this._buttons();
  }

  _remove(index) {
    this._zones.splice(index, 1);
    this._selected = -1;
    this._draw();
  }

  _showMotion() {
    if (!this._built || !this._info || !this._hass) return;
    const states = this._hass.states || {};
    const motion = states[this._info.motion_entity_id];
    const level = states[this._info.motion_level_entity_id];
    const parts = [];
    if (motion) {
      parts.push(motion.state === "on" ? "motion" : motion.state === "off" ? "no motion" : `motion ${motion.state}`);
    }
    if (level) parts.push(`level ${level.state}`);
    this._el.motion.textContent = parts.join(", ") || "not known";
  }

  /* ---- drawing with the mouse or a finger ---- */

  /* Where the pointer is, in per cent of the picture. */
  _at(event) {
    const box = this._el.layer.getBoundingClientRect();
    return {
      x: clamp(((event.clientX - box.left) / box.width) * PER_CENT, 0, PER_CENT),
      y: clamp(((event.clientY - box.top) / box.height) * PER_CENT, 0, PER_CENT),
    };
  }

  _down(event) {
    if (this._busy || (event.button !== undefined && event.button > 0)) return;
    event.preventDefault();
    this._el.stage.focus({ preventScroll: true });
    const at = this._at(event);
    const target = event.target;
    const zoneElement = target.closest ? target.closest(".zone") : null;
    this._say("");
    if (zoneElement) {
      const index = Number(zoneElement.dataset.index);
      const handle = target.dataset ? target.dataset.handle : undefined;
      this._drag = { kind: handle ? "size" : "move", handle, index, from: at, box: toBox(this._zones[index]) };
      if (this._selected !== index) {
        this._selected = index;
        this._draw();
      }
    } else if (this._zones.length >= this._max) {
      this._selected = -1;
      this._draw();
      this._say(`The camera takes ${this._max} zones at most: remove one to draw another.`, "error");
      return;
    } else {
      this._selected = -1;
      this._draw();
      const element = document.createElement("div");
      element.className = "zone selected";
      this._el.layer.append(element);
      this._drag = { kind: "draw", from: at, box: { l: at.x, t: at.y, r: at.x, b: at.y }, element };
      this._place(element, [at.x, at.y, 0, 0]);
    }
    try {
      this._el.layer.setPointerCapture(event.pointerId);
    } catch (err) {
      /* a pointer that cannot be captured still moves inside the picture */
    }
  }

  /* The box a drag has made so far. */
  _dragged(at) {
    const drag = this._drag;
    const start = drag.box;
    if (drag.kind === "draw") {
      return { l: drag.from.x, t: drag.from.y, r: at.x, b: at.y };
    }
    const dx = at.x - drag.from.x;
    const dy = at.y - drag.from.y;
    if (drag.kind === "move") {
      const width = start.r - start.l;
      const height = start.b - start.t;
      const left = clamp(start.l + dx, 0, PER_CENT - width);
      const top = clamp(start.t + dy, 0, PER_CENT - height);
      return { l: left, t: top, r: left + width, b: top + height };
    }
    const box = { ...start };
    if (drag.handle.includes("w")) box.l = clamp(start.l + dx, 0, start.r - ZONE_MIN);
    if (drag.handle.includes("e")) box.r = clamp(start.r + dx, start.l + ZONE_MIN, PER_CENT);
    if (drag.handle.includes("n")) box.t = clamp(start.t + dy, 0, start.b - ZONE_MIN);
    if (drag.handle.includes("s")) box.b = clamp(start.b + dy, start.t + ZONE_MIN, PER_CENT);
    return box;
  }

  _move(event) {
    if (!this._drag) return;
    event.preventDefault();
    const box = this._dragged(this._at(event));
    const element = this._drag.element || this._el.layer.querySelector(`.zone[data-index="${this._drag.index}"]`);
    if (element) {
      this._place(element, [
        Math.min(box.l, box.r), Math.min(box.t, box.b), Math.abs(box.r - box.l), Math.abs(box.b - box.t),
      ]);
    }
    this._drag.now = box;
  }

  _up(event) {
    const drag = this._drag;
    if (!drag) return;
    const box = this._dragged(this._at(event));
    this._drag = null;
    if (drag.kind === "draw") {
      if (Math.abs(box.r - box.l) >= ZONE_MIN && Math.abs(box.b - box.t) >= ZONE_MIN) {
        this._zones.push(toZone(box));
        this._selected = this._zones.length - 1;
      }
    } else {
      this._zones[drag.index] = toZone(box);
    }
    this._draw();
  }

  _cancel() {
    this._drag = null;
    this._draw();
  }

  _key(event) {
    const index = this._selected;
    if (index < 0 || this._busy) return;
    const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
    if (step) {
      const zone = this._zones[index];
      zone[0] = clamp(zone[0] + step[0], 0, PER_CENT - zone[2]);
      zone[1] = clamp(zone[1] + step[1], 0, PER_CENT - zone[3]);
    } else if (event.key === "Delete" || event.key === "Backspace") {
      this._zones.splice(index, 1);
      this._selected = -1;
    } else if (event.key === "Escape") {
      this._selected = -1;
    } else {
      return;
    }
    event.preventDefault();
    this._draw();
  }
}

if (!customElements.get("cloud-cam-zones-panel")) {
  customElements.define("cloud-cam-zones-panel", CloudCamZonesPanel);
}
