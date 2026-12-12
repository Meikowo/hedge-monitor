import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import * as risk from "../web/risk.js";

const html = readFileSync(new URL("../web/index.html",import.meta.url),"utf8");
const buttons = [...html.matchAll(/<button [^>]*role="tab"[^>]*aria-controls="(risk-cases-panel|annual-loss-panel)"[^>]*>/g)];
assert.equal(buttons.length, 2, "Both independent risk tabs should be visible");
const panels = new Map();
const tabs = buttons.map(([,id]) => {
  const attrs = new Map([["aria-controls",id]]);
  const listeners = {};
  panels.set(id, {hidden: html.match(new RegExp('<[^>]+id="'+id+'"[^>]*>'))[0].includes("hidden")});
  return {getAttribute:key=>attrs.get(key), setAttribute:(key,value)=>attrs.set(key,value),
    addEventListener:(key,fn)=>listeners[key]=fn, click:()=>listeners.click(),
    press:key=>listeners.keydown({key,preventDefault(){}}), focus(){}};
});
let opened = 0;
risk.bindRiskTabs(tabs, id=>panels.get(id), ()=>opened++);
function verify(selected) {
  for (const [i,tab] of tabs.entries()) {
    assert.equal(tab.getAttribute("aria-selected"),String(i===selected));
    assert.equal(tab.tabIndex,i===selected?0:-1);
    assert.equal(panels.get(tab.getAttribute("aria-controls")).hidden,i!==selected);
  }
}
verify(0);
assert.equal(opened,0);
tabs[1].click();
verify(1);
assert.equal(opened,1);
tabs[1].press("ArrowLeft");
verify(0);
tabs[0].press("End");
verify(1);
tabs[0].click();
verify(0);
console.log("risk tabs: initial, click, keyboard, lazy open OK");
