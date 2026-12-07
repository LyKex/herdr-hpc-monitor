import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
const source = await readFile(new URL('../mods/hpc-monitor/model.js', import.meta.url), 'utf8');
const { mergeSnapshot, ageLabel, availability, pageItems } = await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`);
const demo = JSON.parse(await readFile(new URL('../examples/snapshot.json', import.meta.url), 'utf8'));
const first = { ...demo.clusters[0], host: 'cluster', checked_at: '2026-12-04T12:00:00Z' };
const snapshot = clusters => ({schema_version: 1, clusters});
const good = mergeSnapshot([], snapshot([first]));
const partial = mergeSnapshot(good, snapshot([{...first, checked_at: '2026-12-04T12:01:00Z', status: 'partial', jobs: null, partitions: []}]));
assert.deepEqual(partial[0].jobs, first.jobs);
assert.equal(partial[0].jobs_stale, true);
assert.equal(partial[0].jobs_at, first.checked_at);
assert.deepEqual(partial[0].partitions, []);
assert.equal(partial[0].partitions_stale, false);
const recovery = mergeSnapshot(partial, snapshot([{...first, jobs: []}]));
assert.deepEqual(recovery[0].jobs, []); // Successful empty queue clears old jobs.
assert.equal(recovery[0].jobs_stale, false);
assert.throws(() => mergeSnapshot([], {schema_version: 2, clusters: []}));
assert.throws(() => mergeSnapshot([], snapshot([{...first, jobs: {}}])));
assert.throws(() => mergeSnapshot([], snapshot([{...first, partitions: [{name: 'cpu'}]}])));
assert.equal(ageLabel(undefined), 'never');
assert.equal(ageLabel(first.checked_at, Date.parse('2026-12-04T12:02:00Z')), '2m ago');
const oneInTwenty = {...good[0], resources: undefined, partitions: [{...first.partitions[0], nodes: {allocated: 19, idle: 1, other: 0, total: 20}}]};
// Regression: two idle specialty partitions must not make a 2/15 cluster green.
const mixedCluster = {...good[0], partitions: [
  {...first.partitions[0], name:'batch', nodes:{allocated:11,idle:0,other:2,total:13}},
  {...first.partitions[0], name:'large-memory', nodes:{allocated:0,idle:1,other:0,total:1}},
  {...first.partitions[0], name:'accelerator', nodes:{allocated:0,idle:1,other:0,total:1}}
], resources:{nodes:{allocated:11,idle:2,other:2,total:15}, cpus:{allocated:688,idle:144,other:128,total:960}}};
assert.equal(availability(mixedCluster).level, 'limited');
assert.equal(availability(mixedCluster).ratio, 2/15);
assert.equal(availability(oneInTwenty).level, 'busy');
assert.equal(availability(oneInTwenty, true).level, 'unknown');
assert.equal(availability({...oneInTwenty, partitions_stale: true}).level, 'unknown');
assert.equal(availability({...oneInTwenty, partitions: [{...oneInTwenty.partitions[0], availability: 'down'}]}).label, 'Unavailable');
assert.equal(availability({...good[0], resources: undefined, partitions: [{...first.partitions[0], nodes: {allocated: 1, idle: 9, other: 0, total: 10}}]}).level, 'free');
assert.equal(availability(good[0]).level, 'limited');
assert.equal(recovery[0].recent_jobs.length, first.jobs.length);
assert.equal(recovery[0].recent_jobs[0].state, 'LEFT_QUEUE');
assert.equal(mergeSnapshot(recovery, snapshot([first]))[0].recent_jobs.length, 0);
assert.deepEqual(pageItems([1,2,3,4,5], 10, 2), {items:[5], page:2, pages:3});
assert.deepEqual(pageItems([], 10, 0), {items:[], page:0, pages:1});
// A burst of queue departures must stop after the retained 20, not deduplicate
// thousands of objects quadratically. Count work rather than flaky wall time.
let idReads = 0;
const large = {...good[0], jobs: Array.from({length: 2000}, (_, i) => ({...first.jobs[0],
  get id() { idReads++; return String(i); }}))};
const departed = mergeSnapshot([large], snapshot([{...first, jobs: []}]));
assert.deepEqual(departed[0].recent_jobs.map(job => job.id), Array.from({length: 20}, (_,i) => String(i)));
assert.ok(idReads < 100, `Queue departure work must be bounded by retained history; read IDs ${idReads} times`);
const history = {...good[0], jobs: [], recent_jobs: [
  {...first.jobs[0], id: 'expired', left_at: '2026-12-04T11:49:00Z'},
  {...first.jobs[0], id: 'recent', left_at: '2026-12-04T11:59:00Z'},
  {...first.jobs[0], id: 'recent', left_at: '2026-12-04T11:59:00Z'},
  {...first.jobs[0], id: first.jobs[0].id, left_at: '2026-12-04T11:59:00Z'}]};
assert.deepEqual(mergeSnapshot([history], snapshot([first]))[0].recent_jobs.map(job => job.id), ['recent']);
console.log('Panel model: stale data, queue departures, availability thresholds and pagination passed');
