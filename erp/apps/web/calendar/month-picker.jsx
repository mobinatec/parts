import React from "react";
import { createRoot } from "react-dom/client";
import DatePicker from "react-multi-date-picker";
import persian from "react-date-object/calendars/persian";
import persianFa from "react-date-object/locales/persian_fa";
import gregorian from "react-date-object/calendars/gregorian";
import gregorianFa from "react-date-object/locales/gregorian_fa";

class StatourMonthPicker extends HTMLElement {
  static get observedAttributes() {
    return ["calendar", "value", "placeholder", "required", "disabled"];
  }

  connectedCallback() {
    if (this.root) return;
    this.root = createRoot(this);
    this.renderPicker();
  }

  disconnectedCallback() {
    this.root?.unmount();
    this.root = null;
  }

  attributeChangedCallback(name, previous, next) {
    if (previous !== next && this.root) this.renderPicker();
  }

  get value() {
    return this.getAttribute("value") || "";
  }

  set value(next) {
    if (next) this.setAttribute("value", next);
    else this.removeAttribute("value");
  }

  renderPicker() {
    const mode = this.getAttribute("calendar") === "gregorian" ? "gregorian" : "jalali";
    const selectedCalendar = mode === "gregorian" ? gregorian : persian;
    const selectedLocale = mode === "gregorian" ? gregorianFa : persianFa;
    const selectedValue = this.value || undefined;
    const picker = React.createElement(DatePicker, {
      onlyMonthPicker: true,
      calendar: selectedCalendar,
      locale: selectedLocale,
      value: selectedValue,
      format: "YYYY-MM",
      editable: false,
      required: this.hasAttribute("required"),
      disabled: this.hasAttribute("disabled"),
      inputClass: "field statour-month-picker-input",
      placeholder: this.getAttribute("placeholder") || "انتخاب ماه",
      calendarPosition: "bottom-right",
      onChange: (date) => {
        if (!date) return;
        const value = date.format("YYYY-MM");
        this.setAttribute("value", value);
        this.dispatchEvent(new CustomEvent("month-change", {
          bubbles: true,
          composed: true,
          detail: { value, calendarSystem: mode },
        }));
      },
    });
    this.root.render(picker);
  }
}

if (!customElements.get("statour-month-picker")) {
  customElements.define("statour-month-picker", StatourMonthPicker);
}
