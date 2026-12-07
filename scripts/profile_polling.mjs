// Drive the real timer callback with a simulated clock; no waiting or SSH.
import { readFile } from 'node:fs/promises';
import { Panel } from '../tests/support/panel_runtime.mjs';
const fixture = JSON.parse(await readFile(new URL('../examples/snapshot.json', import.meta.url), 'utf8'));
const result = {};
const realNow = Date.now;
try {
  for (const mode of ['visible', 'panel_hidden', 'window_hidden', 'paused', 'settings']) {
    let now = realNow(), notifications = 0, checks = 0, discoveries = 0, timer;
    let tasks = [];
    Date.now = () => now;
    const cx = {notify() { notifications++; }, timer: {every(ms, fn) { timer = {ms, fn}; }},
      spawn(fn) { tasks.push(Promise.resolve().then(() => fn(cx))); }};
    const finish = async () => { while (tasks.length) { const pending = tasks; tasks = []; await Promise.all(pending); } };
    globalThis.checkMode = false;
    globalThis.windowVisible = mode !== 'window_hidden';
    globalThis.currentLayout = {id: 'root', children: [{id: 'panel', hidden: mode === 'panel_hidden',
      children: [{id: 'panel-body', active: 'hpc-monitor', children: [{content: {mod: 'hpc-monitor'}}]}]}]};
    globalThis.localStorage = {getItem() { return JSON.stringify({hosts: ['cluster'], interval: 60, paused: mode === 'paused'}); }, setItem() {}};
    globalThis.execMock = async (_command, args) => {
      if (args.includes('hosts')) {
        discoveries++; return {stdout: JSON.stringify({schema_version: 1, hosts: [], warnings: []}), code: 0};
      }
      checks++;
      return {stdout: JSON.stringify({...fixture, clusters: [{...fixture.clusters[0], host: 'cluster', checked_at: new Date(now).toISOString()}]}), code: 0};
    };
    const panel = new Panel(); panel.init({}, cx); await finish();
    if (mode === 'settings') panel.picking = true;
    const startup = {checks, discoveries, notifications};
    notifications = checks = discoveries = 0;
    for (let elapsed = timer.ms; elapsed <= 600000; elapsed += timer.ms) {
      now += timer.ms; timer.fn(cx); await finish();
    }
    result[mode] = {startup, ten_minutes: {checks, discoveries, notifications, timer_callbacks: 600000 / timer.ms}};
  }
} finally { Date.now = realNow; }
console.log(JSON.stringify({scope: 'Simulated ten-minute clock; actual mod timer, mocked instant CLI, no SSH', result}, null, 2));
