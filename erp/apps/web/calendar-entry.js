import "jb-calendar";
import jalaali from "jalaali-js";

const pad = (value) => String(value).padStart(2, "0");

window.StatourCalendar = Object.freeze({
  toJalali(isoDate) {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(isoDate || ""));
    if (!match) return null;
    const value = jalaali.toJalaali(Number(match[1]), Number(match[2]), Number(match[3]));
    return { year: value.jy, month: value.jm, day: value.jd };
  },
  toGregorian(jalaliDate) {
    const value = jalaali.toGregorian(
      Number(jalaliDate.year),
      Number(jalaliDate.month),
      Number(jalaliDate.day)
    );
    return `${value.gy}-${pad(value.gm)}-${pad(value.gd)}`;
  },
  jalaliMonthToKey(year, month) {
    return `${Number(year)}-${pad(month)}`;
  },
  gregorianMonthToKey(year, month) {
    return `${Number(year)}-${pad(month)}`;
  },
});
