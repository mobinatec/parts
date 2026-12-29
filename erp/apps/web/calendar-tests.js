import assert from "node:assert/strict";
import jalaali from "jalaali-js";

const newYear1405 = jalaali.toJalaali(2026, 3, 21);
assert.deepEqual(newYear1405, { jy: 1405, jm: 1, jd: 1 });
assert.deepEqual(jalaali.toGregorian(1405, 1, 1), { gy: 2026, gm: 3, gd: 21 });

const leapEsfand = jalaali.toJalaali(2021, 3, 20);
assert.deepEqual(leapEsfand, { jy: 1399, jm: 12, jd: 30 });
assert.deepEqual(jalaali.toGregorian(1399, 12, 30), { gy: 2021, gm: 3, gd: 20 });

const commonEsfand = jalaali.toJalaali(2022, 3, 20);
assert.deepEqual(commonEsfand, { jy: 1400, jm: 12, jd: 29 });
assert.deepEqual(jalaali.toGregorian(1400, 12, 29), { gy: 2022, gm: 3, gd: 20 });

console.log("PASS: Jalali/Gregorian conversion, Nowruz and Esfand leap-year boundaries");
