// Native APIs are stubbed: measures JS view construction, never GPU/layout cost.
import { readFile } from 'node:fs/promises';
const source = await readFile(new URL('../../mods/hpc-monitor/main.js', import.meta.url), 'utf8');
const model = await readFile(new URL('../../mods/hpc-monitor/model.js', import.meta.url), 'utf8');
const dataURL = text => `data:text/javascript;base64,${Buffer.from(text).toString('base64')}`;
const stub = `
export class View {}
export function div() {
  const node = { items: [], callbacks: {}, styles: {} };
  const proxy = new Proxy(node, { get(target, key) {
    if (key === 'child') return child => { target.items.push(child); return proxy; };
    if (key === 'children') return children => { target.items.push(...children); return proxy; };
    if (key === 'on_click') return action => { target.callbacks.click = action; return proxy; };
    if (key === 'hover') return action => { action(proxy); return proxy; };
    if (key === 'id') return id => { target.elementId = id; return proxy; };
    if (key === 'tooltip') return value => { target.tip = value; return proxy; };
    if (key === 'on_size_change') return fn => { target.callbacks.resize = fn; return proxy; };
    if (key in target) return target[key];
    return value => { target.styles[key] = value; return proxy; };
  }});
  return proxy;
}
export const v_flex = div, h_flex = div;
export const svg = path => { const result = div(); result.path = path; return result; };
export const appHome = () => '/test';
export const checking = () => globalThis.checkMode;
export const theme = () => ({});
export const settings = () => ({zoom: globalThis.zoom || 1});
export const window = () => ({ visible: globalThis.windowVisible !== false });
export const layout = () => globalThis.currentLayout || null;
export const run = (...args) => globalThis.commands.push(args);
export const exec = (...args) => globalThis.execMock(...args);
export const readTextFile = () => globalThis.snapshotText;
`;
let rewritten = source.replace(/from "gpui-kit"|from "gpui-base"|from "herdr"/g, `from "${dataURL(stub)}"`)
  .replace('from "./model.js"', `from "${dataURL(model)}"`);
export const { default: Panel } = await import(dataURL(rewritten));
