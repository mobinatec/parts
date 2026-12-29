import React from "react";
import { createRoot } from "react-dom/client";
import DatePicker from "react-multi-date-picker";
import persian from "react-date-object/calendars/persian";
import persianFa from "react-date-object/locales/persian_fa";
import gregorian from "react-date-object/calendars/gregorian";
import gregorianFa from "react-date-object/locales/gregorian_fa";

class StatourDatePicker extends HTMLElement {
  static get observedAttributes() {
    return ["calendar", "value", "placeholder", "required", "disabled", "type"];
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
    const type = this.getAttribute("type") === "month" ? "month" : "date";
    const selectedCalendar = mode === "gregorian" ? gregorian : persian;
    const selectedLocale = mode === "gregorian" ? gregorianFa : persianFa;
    const rawValue = this.value;
    // Date fields always store Gregorian ISO values; month fields store the
    // selected calendar's own YYYY-MM key (the payroll API receives its system).
    const pickerValue = type === "date" && mode === "jalali" && rawValue
      ? new Date(rawValue + "T12:00:00")
      : (rawValue || undefined);
    const format = type === "month" ? "YYYY-MM" : "YYYY-MM-DD";

    this.root.render(React.createElement(DatePicker, {
      onlyMonthPicker: type === "month",
      calendar: selectedCalendar,
      locale: selectedLocale,
      value: pickerValue,
      id: this.id ? this.id + "Input" : undefined,
      format,
      editable: false,
      required: this.hasAttribute("required"),
      disabled: this.hasAttribute("disabled"),
      inputClass: "field statour-date-picker-input",
      placeholder: this.getAttribute("placeholder") || (type === "month" ? "انتخاب ماه" : "انتخاب تاریخ"),
      calendarPosition: "bottom-right",
      onChange: (date) => {
        if (!date) return;
        const rawValue = type === "month"
          ? date.format("YYYY-MM")
          : date.convert(gregorian).format("YYYY-MM-DD");
        const value = rawValue.replace(/[۰-۹]/g, digit => String("۰۱۲۳۴۵۶۷۸۹".indexOf(digit)))
          .replace(/[٠-٩]/g, digit => String("٠١٢٣٤٥٦٧٨٩".indexOf(digit)));
        this.setAttribute("value", value);
        this.dispatchEvent(new CustomEvent(type === "month" ? "month-change" : "date-change", {
          bubbles: true,
          composed: true,
          detail: { value, calendarSystem: mode },
        }));
      },
    }));
  }
}

if (!customElements.get("statour-date-picker")) {
  customElements.define("statour-date-picker", StatourDatePicker);
}
