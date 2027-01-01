const test=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const source=fs.readFileSync("erp/apps/web/public/calendar.js","utf8");
const listeners={};
const document={readyState:"loading",addEventListener:(name,fn)=>{listeners[name]=fn},getElementById:()=>null};
const window={};
vm.runInNewContext(source,{document,window,Intl,Date,Event,CustomEvent:class{},console});
const api=window.StatourCalendar;
test("Gregorian ISO parsing rejects impossible dates and preserves leap day",()=>{
 assert.equal(api.iso(api.parse("2024-02-29")),"2024-02-29");
 assert.equal(api.parse("2023-02-29"),null);
 assert.equal(api.parse("1403-01-01"),api.parse("1403-01-01"));
});
test("Persian calendar conversion identifies Nowruz correctly",()=>{
 const p=api.parts(new Date(Date.UTC(2024,2,20)));
 assert.deepEqual({year:p.year,month:p.month,day:p.day},{year:1403,month:1,day:1});
});
test("Persian month navigation finds the exact first day",()=>{
 const d=api.firstOfMonth(new Date(Date.UTC(2024,2,25)),"jalali");
 const p=api.parts(d);
 assert.deepEqual({year:p.year,month:p.month,day:p.day},{year:1403,month:1,day:1});
});
test("Gregorian month navigation finds first day of month",()=>{
 const d=api.firstOfMonth(new Date(Date.UTC(2024,4,15)),"gregorian");
 assert.equal(api.iso(d),"2024-05-01");
});
