// Pure display state, also exercised without the Herdr runtime.
function validCounts(counts) {
  return counts && ["allocated", "idle", "other", "total"].every(key =>
    Number.isInteger(counts[key]) && counts[key] >= 0)
    && counts.allocated + counts.idle + counts.other === counts.total;
}

function validateRows(cluster) {
  if (cluster.resources != null && (!validCounts(cluster.resources.nodes) || !validCounts(cluster.resources.cpus))) {
    throw new Error("Invalid cluster resource counts");
  }
  for (const job of cluster.jobs || []) {
    if (!job || !["id", "partition", "state", "elapsed", "time_limit", "reason", "name"]
      .every(key => typeof job[key] === "string")
      || !["nodes", "cpus"].every(key => Number.isInteger(job[key]) && job[key] >= 0)) {
      throw new Error("Invalid job in snapshot");
    }
  }
  for (const part of cluster.partitions || []) {
    if (!part || !["name", "availability", "time_limit"].every(key => typeof part[key] === "string")
      || !validCounts(part.nodes) || !validCounts(part.cpus)
      || !Array.isArray(part.gres) || !part.gres.every(item => typeof item === "string")) {
      throw new Error("Invalid partition in snapshot");
    }
  }
}

export function mergeSnapshot(previous, incoming) {
  if (incoming.schema_version !== 1 || !Array.isArray(incoming.clusters)) {
    throw new Error("Unsupported HPC snapshot (expected schema_version: 1)");
  }
  return incoming.clusters.map(cluster => {
    if (typeof cluster.host !== "string" || !["ok", "partial", "error"].includes(cluster.status)
        || !Array.isArray(cluster.errors) || typeof cluster.checked_at !== "string") {
      throw new Error("Invalid cluster snapshot");
    }
    const old = previous.find(item => item.host === cluster.host);
    const next = { ...cluster };
    for (const key of ["jobs", "partitions"]) {
      if (cluster[key] !== null && !Array.isArray(cluster[key])) throw new Error(`Invalid ${key}`);
      next[key] = cluster[key] ?? old?.[key] ?? null;
      next[`${key}_at`] = cluster[key] !== null ? cluster.checked_at : old?.[`${key}_at`];
      next[`${key}_stale`] = cluster[key] === null;
    }
    validateRows(cluster);
    next.resources = cluster.partitions === null ? old?.resources ?? null : cluster.resources ?? null;
    // squeue cannot prove completion. Keep disappeared jobs briefly, explicitly
    // labelled "Left queue", until accounting can confirm their final state.
    const currentIds = new Set((next.jobs || []).map(job => job.id));
    // Only retain 20. Avoid constructing and quadratically deduplicating every
    // departure when a large array leaves the queue in the same refresh.
    const recent = [], seen = new Set(currentIds), checkedAt = Date.parse(cluster.checked_at);
    const append = job => {
      if (!seen.has(job.id) && checkedAt - Date.parse(job.left_at) < 600000) {
        seen.add(job.id); recent.push(job);
      }
    };
    if (cluster.jobs !== null) for (const job of old?.jobs || []) {
      if (recent.length === 20) break;
      if (!seen.has(job.id)) append({...job, state: "LEFT_QUEUE", left_at: cluster.checked_at});
    }
    for (const job of old?.recent_jobs || []) {
      if (recent.length === 20) break;
      append(job);
    }
    next.recent_jobs = recent;
    return next;
  });
}

export function availability(cluster, stale = false) {
  if (stale || cluster.partitions_stale || cluster.partitions === null) return { level: "unknown", label: "Unknown", ratio: 0 };
  const up = cluster.partitions.filter(part => part.availability === "up" && part.nodes.total > 0);
  if (!up.length) return { level: "unknown", label: "Unavailable", ratio: 0 };
  // Legacy snapshots with one up partition are unambiguous. With several,
  // overall capacity needs the CLI's deduplicated counts, never a partition sum.
  const nodes = cluster.resources?.nodes ?? (up.length === 1 ? up[0].nodes : null);
  if (!nodes) return { level: "unknown", label: "Unknown", ratio: 0 };
  if (!nodes.total) return { level: "unknown", label: "Unavailable", ratio: 0 };
  const ratio = nodes.idle / nodes.total;
  return { level: ratio <= 0.1 ? "busy" : ratio <= 0.35 ? "limited" : "free",
    label: ratio <= 0.1 ? "Busy" : ratio <= 0.35 ? "Limited" : "Free", ratio, nodes };
}

export function jobStyle(state) {
  if (state === "RUNNING") return { icon: "play", level: "free", label: "Running" };
  if (state === "PENDING") return { icon: "clock", level: "limited", label: "Pending" };
  if (["FAILED", "TIMEOUT", "NODE_FAIL", "OUT_OF_MEMORY", "CANCELLED"].includes(state)) return { icon: "alert", level: "busy", label: state.replaceAll("_", " ") };
  if (state === "LEFT_QUEUE") return { icon: "minus", level: "unknown", label: "Left queue · final status unconfirmed" };
  return { icon: "clock", level: "unknown", label: state.replaceAll("_", " ") };
}

export function pageItems(items, requested, capacity) {
  const size = Math.max(1, capacity), pages = Math.max(1, Math.ceil(items.length / size));
  const page = Math.max(0, Math.min(requested, pages - 1));
  return { items: items.slice(page * size, (page + 1) * size), page, pages };
}

export function ageLabel(value, now = Date.now()) {
  const seconds = Math.max(0, Math.floor((now - Date.parse(value)) / 1000));
  if (!Number.isFinite(seconds)) return "never";
  return seconds < 60 ? `${seconds}s ago` : `${Math.floor(seconds / 60)}m ago`;
}
