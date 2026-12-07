// No network/native app access. Node timings include the stub builder, not GPUI.
import { readFile } from 'node:fs/promises';
import { performance } from 'node:perf_hooks';
import { Panel } from '../tests/support/panel_runtime.mjs';

const modelText = await readFile(new URL('../mods/hpc-monitor/model.js', import.meta.url), 'utf8');
const { mergeSnapshot } = await import(`data:text/javascript;base64,${Buffer.from(modelText).toString('base64')}`);
const demo = JSON.parse(await readFile(new URL('../examples/snapshot.json', import.meta.url), 'utf8'));
const sizes = process.argv.slice(2).map(Number);
if (sizes.some(n => !Number.isInteger(n) || n < 1 || n > 100000)) throw new Error('Pass job counts from 1 to 100000');
globalThis.localStorage = { getItem() { return null; }, setItem() {} };
globalThis.checkMode = true;
globalThis.execMock = () => { throw new Error('Profiling must not launch commands'); };
const cx = {notify() {}};
function measure(fn, repeats = 20) {
  for (let i = 0; i < 3; i++) fn();
  const times = [];
  const startCpu = process.cpuUsage();
  for (let i = 0; i < repeats; i++) {
    const start = performance.now(); fn(); times.push(performance.now() - start);
  }
  const cpu = process.cpuUsage(startCpu);
  times.sort((a,b) => a-b);
  return {median_ms: times[Math.floor(times.length/2)], p95_ms: times[Math.ceil(times.length*0.95)-1],
    cpu_ms_per_call: (cpu.user + cpu.system) / 1000 / repeats};
}
const results = [];
for (const count of sizes.length ? sizes : [100, 1000, 10000]) {
  const panel = new Panel(); panel.init({snapshotFile: '/unused'}, cx); panel.height = 1000;
  const snapshot = {schema_version: 1, clusters: Array.from({length: 6}, (_,i) => ({...demo.clusters[0],
    host: `cluster-${i}`, checked_at: new Date().toISOString(),
    jobs: Array.from({length: count}, (_,j) => ({...demo.clusters[0].jobs[0], id: String(j),
      name: `job-${j}`, state: j % 3 ? 'RUNNING' : 'PENDING'}))}))};
  const serialized = JSON.stringify(snapshot);
  globalThis.gc?.();
  const beforeHeap = process.memoryUsage().heapUsed;
  panel.clusters = mergeSnapshot([], JSON.parse(serialized));
  globalThis.gc?.();
  const retained = process.memoryUsage().heapUsed - beforeHeap;
  const previous = panel.clusters;
  const row = {clusters: 6, jobs_per_cluster: count, snapshot_bytes: Buffer.byteLength(serialized),
    retained_snapshot_heap_bytes: globalThis.gc ? retained : null,
    parse_and_merge: measure(() => mergeSnapshot(previous, JSON.parse(serialized))),
    folded_view: measure(() => panel.render(cx))};
  panel.expandedHost = 'cluster-0';
  row.expanded_view = measure(() => panel.render(cx));
  // Burst completion is typical of high-throughput work; exercise the recent-job path.
  const empty = {...snapshot, clusters: snapshot.clusters.map(c => ({...c, jobs: []}))};
  row.all_jobs_leave = measure(() => mergeSnapshot(previous, empty), 5);
  results.push(row);
}
console.log(JSON.stringify({runtime: process.version, platform: process.platform, arch: process.arch,
  scope: 'Synthetic JS only; Node/V8 and stub builders, no native layout, GPU, SSH or real jobs', results}, null, 2));
