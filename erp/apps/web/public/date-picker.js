(() => {
  const pad = n => String(n).padStart(2, "0");
  const utc = (y, m, d) => new Date(Date.UTC(y, m, d, 12));
  const iso = d => d.getUTCFullYear() + "-" + pad(d.getUTCMonth() + 1) + "-" + pad(d.getUTCDate());
  const parts = (date, mode) => {
    const locale = mode === "jalali" ? "fa-IR-u-ca-persian-nu-latn" : "en-GB-u-ca-gregory-nu-latn";
    const p = new Intl.DateTimeFormat(locale, { year: "numeric", month: "numeric", day: "numeric", timeZone: "UTC" }).formatToParts(date);
    const out = {};
    p.forEach(x => { if (x.type !== "literal") out[x.type] = Number(x.value); });
    return out;
  };
  const monthTitle = (date, mode) => new Intl.DateTimeFormat(mode === "jalali" ? "fa-IR-u-ca-persian" : "en-GB-u-ca-gregory", { month: "long", year: "numeric", timeZone: "UTC" }).format(date);
  const firstOfMonth = (date, mode) => {
    if (mode === "gregorian") return utc(date.getUTCFullYear(), date.getUTCMonth(), 1);
    const p = parts(date, mode);
    for (let i = 0; i < 32; i++) {
      const candidate = utc(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate() - i);
      const q = parts(candidate, mode);
      if (q.year !== p.year || q.month !== p.month) break;
      if (q.day === 1) return candidate;
    }
    return date;
  };
  const shiftMonth = (date, amount, mode) => {
    if (mode === "gregorian") return utc(date.getUTCFullYear(), date.getUTCMonth() + amount, 1);
    const probe = utc(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate() + amount * 16);
    return firstOfMonth(probe, mode);
  };
  const fmtDate = (date, mode) => new Intl.DateTimeFormat(mode === "jalali" ? "fa-IR-u-ca-persian" : "en-GB-u-ca-gregory", { year: "numeric", month: "2-digit", day: "2-digit", timeZone: "UTC" }).format(date);
  class StatourDatePicker extends HTMLElement {
    static get observedAttributes() { return ["calendar", "value", "placeholder", "required", "disabled", "type"]; }
    connectedCallback() {
      if (this._ready) return;
      this._ready = true;
      this._mode = this.getAttribute("calendar") === "gregorian" ? "gregorian" : "jalali";
      this._type = this.getAttribute("type") === "month" ? "month" : "date";
      this._selectedDate = this._type === "date" && this.value ? new Date(this.value + "T12:00:00Z") : new Date();
      this._viewDate = firstOfMonth(this._selectedDate, this._mode);
      this._onReset = () => setTimeout(() => { this.value = ""; this._selectedDate = new Date(); this._viewDate = firstOfMonth(this._selectedDate, this._mode); this.render(); }, 0);
      this.closest("form")?.addEventListener("reset", this._onReset);
      this.render();
    }
    disconnectedCallback() { this.closest("form")?.removeEventListener("reset", this._onReset); }
    attributeChangedCallback(name, oldValue, newValue) {
      if (!this._ready || oldValue === newValue) return;
      if (name === "calendar") this._mode = newValue === "gregorian" ? "gregorian" : "jalali";
      if (name === "type") this._type = newValue === "month" ? "month" : "date";
      if (name === "value" && newValue && this._type === "date") this._selectedDate = new Date(newValue + "T12:00:00Z");
      if (name === "calendar" || name === "value") this._viewDate = firstOfMonth(this._selectedDate, this._mode);
      this.render();
    }
    get value() { return this.getAttribute("value") || ""; }
    set value(next) { if (next) this.setAttribute("value", next); else this.removeAttribute("value"); }
    get calendarSystem() { return this._mode || (this.getAttribute("calendar") === "gregorian" ? "gregorian" : "jalali"); }
    render() {
      if (!this._ready) return;
      const mode = this._mode, monthMode = this._type === "month";
      const weekdays = mode === "jalali" ? ["ش", "ی", "د", "س", "چ", "پ", "ج"] : ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];
      const first = firstOfMonth(this._viewDate, mode);
      const offset = mode === "jalali" ? (first.getUTCDay() + 1) % 7 : first.getUTCDay();
      const cells = [];
      for (let i = 0; i < 42; i++) {
        const day = utc(first.getUTCFullYear(), first.getUTCMonth(), first.getUTCDate() - offset + i);
        const p = parts(day, mode), vp = parts(this._viewDate, mode);
        const sameMonth = p.year === vp.year && p.month === vp.month;
        const selected = this._selectedDate && iso(day) === iso(this._selectedDate);
        cells.push('<button type="button" class="st-date-day' + (sameMonth ? "" : " outside") + (selected ? " selected" : "") + '" data-day="' + iso(day) + '"' + (this.hasAttribute("disabled") ? " disabled" : "") + '>' + new Intl.NumberFormat(mode === "jalali" ? "fa-IR" : "en-US", { useGrouping: false }).format(p.day) + '</button>');
      }
      const currentValue = this.value;
      const display = monthMode ? (currentValue || "") : (currentValue ? fmtDate(new Date(currentValue + "T12:00:00Z"), mode) : "");
      const label = monthMode ? "انتخاب ماه" : "انتخاب تاریخ";
      this.innerHTML = '<div class="st-date-wrap" dir="rtl">' +
        '<div class="st-date-control"><input class="st-date-input field statour-date-picker-input" type="text" aria-label="' + label + '" placeholder="' + (this.getAttribute("placeholder") || label) + '" value="' + display + '"' + (this.hasAttribute("required") ? " required" : "") + (this.hasAttribute("disabled") ? " disabled" : "") + '><button type="button" class="st-date-open" aria-label="باز کردن تقویم"' + (this.hasAttribute("disabled") ? " disabled" : "") + '>▦</button></div>' +
        '<div class="st-date-panel" hidden><div class="st-date-toolbar"><button type="button" data-nav="-1" aria-label="ماه قبل">‹</button><strong>' + monthTitle(first, mode) + '</strong><button type="button" data-nav="1" aria-label="ماه بعد">›</button></div>' +
        '<div class="st-date-modes"><button type="button" data-mode="jalali" class="' + (mode === "jalali" ? "active" : "") + '">شمسی</button><button type="button" data-mode="gregorian" class="' + (mode === "gregorian" ? "active" : "") + '">میلادی</button></div>' +
        (monthMode ? '<div class="st-date-month-hint">برای انتخاب دوره، یکی از روزهای ماه را انتخاب کنید.</div>' : '') +
        '<div class="st-date-week">' + weekdays.map(x => '<span>' + x + '</span>').join("") + '</div><div class="st-date-grid">' + cells.join("") + '</div>' +
        '<div class="st-date-footer"><button type="button" data-today>امروز</button><button type="button" data-clear>پاک‌کردن</button></div></div></div>';
      const panel = this.querySelector(".st-date-panel");
      const open = () => { panel.hidden = !panel.hidden; };
      this.querySelector(".st-date-open").addEventListener("click", open);
      this.querySelector(".st-date-input").addEventListener("click", open);
      const visibleInput = this.querySelector(".st-date-input");
      visibleInput.addEventListener("keydown", event => { if (event.key !== "Tab") event.preventDefault(); });
      visibleInput.addEventListener("input", () => { visibleInput.value = display; });
      this.querySelectorAll("[data-nav]").forEach(b => b.addEventListener("click", () => { this._viewDate = shiftMonth(this._viewDate, Number(b.dataset.nav), this._mode); this.render(); this.querySelector(".st-date-panel").hidden = false; }));
      this.querySelectorAll("[data-mode]").forEach(b => b.addEventListener("click", () => { this._mode = b.dataset.mode; this.setAttribute("calendar", this._mode); this._viewDate = firstOfMonth(this._selectedDate || new Date(), this._mode); this.render(); this.querySelector(".st-date-panel").hidden = false; }));
      this.querySelectorAll("[data-day]").forEach(b => b.addEventListener("click", () => {
        this._selectedDate = new Date(b.dataset.day + "T12:00:00Z");
        const p = parts(this._selectedDate, this._mode);
        const next = monthMode ? p.year + "-" + pad(p.month) : iso(this._selectedDate);
        this.setAttribute("value", next);
        this.dispatchEvent(new CustomEvent(monthMode ? "month-change" : "date-change", { bubbles: true, composed: true, detail: { value: next, calendarSystem: this._mode, isoDate: iso(this._selectedDate) } }));
        this.render();
      }));
      this.querySelector("[data-today]").addEventListener("click", () => {
        this._selectedDate = new Date(); this._viewDate = firstOfMonth(this._selectedDate, this._mode);
        const p = parts(this._selectedDate, this._mode), next = monthMode ? p.year + "-" + pad(p.month) : iso(this._selectedDate);
        this.setAttribute("value", next);
        this.dispatchEvent(new CustomEvent(monthMode ? "month-change" : "date-change", { bubbles: true, composed: true, detail: { value: next, calendarSystem: this._mode, isoDate: iso(this._selectedDate) } }));
        this.render();
      });
      this.querySelector("[data-clear]").addEventListener("click", () => { this.value = ""; this.dispatchEvent(new CustomEvent("date-clear", { bubbles: true, composed: true })); this.render(); });
      this.addEventListener("focusout", e => { if (!this.contains(e.relatedTarget)) { const p = this.querySelector(".st-date-panel"); if (p) p.hidden = true; } }, { once: true });
    }
  }
  if (!customElements.get("statour-date-picker")) customElements.define("statour-date-picker", StatourDatePicker);
})();