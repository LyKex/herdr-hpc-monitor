import { View, div, svg } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { exec, appHome, checking, readTextFile, theme, window, layout, settings } from "herdr";
import { mergeSnapshot, availability, jobStyle, pageItems } from "./model.js";

const asset = name => `mods/hpc-monitor/icons/${name}.svg`;
const color = (level, t) => ({ free: t.ansi2, limited: t.ansi3, busy: t.ansi1, unknown: t.dim })[level];
const label = (text, t) => div().min_w(0).truncate().text_color(t.muted).child(text);
function iconButton(id, icon, tip, action, t, active = false) {
  return div().id(id).size(26).flex_none().flex().items_center().justify_center().rounded(5)
    .text_color(active ? t.accent : t.muted).tooltip(tip)
    .hover(s => s.bg(t.hover).text_color(t.foreground))
    .on_click((_event, cx) => action(cx)).child(svg(asset(icon)).size(14));
}
function textButton(id, text, action, t) {
  return div().id(id).h(28).px(9).flex_none().flex().items_center().justify_center().rounded(5)
    .bg(t.raised).text_color(t.foreground).hover(s => s.bg(t.hover))
    .on_click((_event, cx) => action(cx)).child(text);
}
function find(node, id) {
  if (node?.id === id) return node;
  for (const child of node?.children || []) { const match = find(child, id); if (match) return match; }
  return null;
}
function panelVisible() {
  const root = layout(), body = find(root, "panel-body"), panel = find(root, "panel");
  if (!body?.children?.some(child => child.content?.mod === "hpc-monitor")) return true;
  return !panel?.hidden && body.active === "hpc-monitor";
}

export default class HPCMonitor extends View {
  init(props, cx) {
    this.options = props || {};
    this.clusters = [];
    this.hosts = [];
    this.error = "";
    this.busy = false;
    this.loadingHosts = false;
    this.nextRefresh = 0;
    this.lastFreshness = "";
    this.height = 620;
    this.jobPage = 0;
    this.expandedHost = null;
    this.clusterPage = 0;
    this.selected = [];
    this.interval = 60;
    this.paused = false;
    try {
      const saved = JSON.parse(localStorage.getItem("preferences") || "{}");
      if (Array.isArray(saved.hosts)) this.selected = saved.hosts.filter(h => typeof h === "string");
      if ([30, 60, 120].includes(saved.interval)) this.interval = saved.interval;
      this.paused = saved.paused === true;
    } catch (_) { /* recover from old or invalid preferences */ }
    this.picking = !this.selected.length && !this.options.snapshotFile;
    this.hostWarning = "";
    if (checking()) return;
    if (!this.options.snapshotFile) this.loadHosts(cx);
    if (!this.paused && this.visible() && (this.options.snapshotFile || this.selected.length)) this.refresh(cx);
    cx.timer.every(10000, cx => {
      if (!this.visible() || this.paused || this.picking) return;
      if (Date.now() >= this.nextRefresh) this.refresh(cx);
      else {
        const freshness = this.freshness();
        if (freshness !== this.lastFreshness) { this.lastFreshness = freshness; cx.notify(); }
      }
    });
  }

  visible() {
    return window()?.visible && (this.options.overlay || panelVisible());
  }

  freshness() {
    return this.clusters.map(cluster => `${this.isOld(cluster, "jobs")}:${this.isOld(cluster, "partitions")}`).join(",");
  }

  save() {
    localStorage.setItem("preferences", JSON.stringify({ hosts: this.selected, interval: this.interval, paused: this.paused }));
  }

  async cli(args, timeout = 20000) {
    const command = this.options.cli || "python3";
    const prefix = this.options.cli ? [] : [this.options.cliScript || `${appHome()}/mods/hpc-monitor/hpc_monitor/cli.py`];
    if (this.options.sshConfig) args = [...args, "--ssh-config", this.options.sshConfig];
    const result = await exec(command, [...prefix, ...args], { timeout });
    // Exit 1 still contains a useful snapshot with per-host errors.
    if (!result.stdout.trim()) throw new Error(result.stderr || `CLI exited ${result.code}`);
    const data = JSON.parse(result.stdout);
    if (data.schema_version !== 1) throw new Error("Unsupported CLI schema");
    return data;
  }

  loadHosts(cx) {
    if (this.loadingHosts) return;
    this.loadingHosts = true;
    cx.spawn(async cx => {
      try {
        const data = await this.cli(["hosts"]);
        this.hosts = data.hosts.map(h => h.alias);
        // Keep selected wildcard-only aliases visible even if discovery cannot enumerate them.
        this.hosts = [...new Set([...this.hosts, ...this.selected])];
        this.hostWarning = data.warnings.join(" · ");
      } catch (error) { this.error = String(error); }
      finally { this.loadingHosts = false; cx.notify(); }
    });
  }

  refresh(cx) {
    if (this.busy || (!this.selected.length && !this.options.snapshotFile)) return;
    this.busy = true;
    this.error = "";
    const selected = [...this.selected];
    cx.notify();
    cx.spawn(async cx => {
      try {
        let snapshot;
        if (this.options.snapshotFile) {
          const text = await readTextFile(this.options.snapshotFile);
          if (!text) throw new Error("Snapshot file is missing or empty");
          snapshot = JSON.parse(text);
        } else {
          const args = ["check", ...selected.flatMap(host => ["--host", host])];
          snapshot = await this.cli(args, Math.min(600000, 15000 * Math.ceil(selected.length / 4) + 10000));
        }
        const merged = mergeSnapshot(this.clusters, snapshot);
        this.clusters = this.options.snapshotFile ? merged : merged.filter(c => this.selected.includes(c.host));
      } catch (error) { this.error = String(error); }
      finally {
        this.busy = false;
        this.nextRefresh = Date.now() + this.interval * 1000;
        this.lastFreshness = this.freshness();
        cx.notify();
      }
    });
  }

  pager(id, page, change, t) {
    const row = h_flex().items_center().gap(2).flex_none();
    if (page.pages > 1) row
      .child(iconButton(`${id}-prev`, "left", "Previous page", cx => change((page.page - 1 + page.pages) % page.pages, cx), t))
      .child(div().text_size(10).text_color(t.dim).child(`${page.page + 1}/${page.pages}`))
      .child(iconButton(`${id}-next`, "right", "Next page", cx => change((page.page + 1) % page.pages, cx), t));
    return row;
  }

  section(title, detail, pager, t) {
    return h_flex().h(28).flex_none().items_center().gap(6)
      .child(div().font_semibold().child(title))
      .child(div().flex_1().min_w(0).truncate().text_size(10).text_color(t.dim).child(detail))
      .child(pager);
  }

  settingsView(t) {
    const body = v_flex().id("hpc-settings").flex_1().min_h(0).min_w(0).gap(6);
    const intervals = h_flex().h(28).flex_none().items_center().gap(4).child(label("Refresh", t));
    for (const seconds of [30, 60, 120]) intervals.child(div().id(`interval-${seconds}`).px(8).py(4).rounded(4)
      .bg(this.interval === seconds ? t.selected : t.surface).on_click((_e, cx) => {
        this.interval = seconds; this.nextRefresh = Date.now() + seconds * 1000; this.save(); cx.notify();
      }).child(`${seconds}s`));
    body.child(intervals);
    if (!this.options.snapshotFile) {
      const source = `Reading hosts from ${this.options.sshConfig || "~/.ssh/config"}`;
      body.child(div().h(18).flex_none().min_w(0).truncate().text_size(11).text_color(t.dim).tooltip(source).child(source));
      body.child(this.section("Hosts", `${this.selected.length} selected`, h_flex(), t));
      const hosts = v_flex().id("hpc-host-list").flex_1().min_h(0).min_w(0).overflow_y_scrollbar();
      for (const [i, host] of this.hosts.entries()) {
        const selected = this.selected.includes(host);
        hosts.child(h_flex().id(`host-${i}`).h(28).flex_none().min_w(0).items_center().gap(8).px(6).rounded(4)
          .hover(s => s.bg(t.hover)).on_click((_e, cx) => {
            this.selected = selected ? this.selected.filter(h => h !== host) : [...this.selected, host];
            this.clusters = this.clusters.filter(c => this.selected.includes(c.host));
            this.save(); cx.notify();
          }).child(svg(asset(selected ? "checked" : "unchecked")).size(14).text_color(selected ? t.accent : t.dim))
          .child(div().flex_1().min_w(0).truncate().tooltip(host).child(host)));
      }
      if (!this.hosts.length) hosts.child(label(this.loadingHosts ? "Reading hosts…" : "No SSH aliases found", t));
      body.child(hosts);
      if (this.hostWarning) body.child(div().truncate().tooltip(this.hostWarning).text_color(t.ansi3).child(this.hostWarning));
    } else body.child(div().flex_1());
    const actions = h_flex().id("hpc-settings-actions").h(36).flex_none().pt(8).border_t(1).border_color(t.border).items_center().justify_between();
    if (!this.options.snapshotFile) actions.child(textButton("reload-hosts", "Reload config", cx => this.loadHosts(cx), t));
    else actions.child(div().flex_1());
    actions.child(textButton("done-hosts", "Apply settings", cx => {
        this.picking = false; this.jobPage = 0; this.clusterPage = 0; this.refresh(cx); cx.notify();
      }, t));
    body.child(actions);
    return body;
  }

  isOld(cluster, section) {
    const at = Date.parse(cluster[`${section}_at`]);
    return Boolean(this.error) || !Number.isFinite(at) || Date.now() - at > this.interval * 2500;
  }

  clusterCard(cluster, i, jobCapacity, t) {
    const state = availability(cluster, this.isOld(cluster, "partitions"));
    const details = (cluster.partitions || []).map(p =>
      `${p.name}: ${p.availability} · ${p.nodes.idle}/${p.nodes.total} nodes idle · ${p.cpus.idle}/${p.cpus.total} CPUs idle${p.gres.length ? " · GRES " + p.gres.join(", ") : ""}`);
    const total = cluster.resources?.nodes;
    const tip = [cluster.host, total ? `Overall: ${total.idle}/${total.total} unique nodes idle (${Math.round(100 * total.idle / Math.max(1, total.total))}%)` : "Overall counts unavailable; update the snapshot producer",
      ...details, ...cluster.errors,
      `Resources checked ${cluster.partitions_at || "never"}`,
      "Color uses unique nodes across up partitions; shared nodes count once. Idle capacity does not guarantee scheduling; GRES is configured inventory."].join("\n");
    const tint = color(state.level, t);
    const meter = h_flex().gap(3).items_center().flex_none();
    for (let segment = 0; segment < 5; segment++) meter.child(div().w(6).h(12).rounded(2)
      .bg(state.level !== "unknown" && segment < Math.max(1, Math.ceil(state.ratio * 5)) ? tint : t.border));
    const expanded = this.expandedHost === cluster.host;
    const stale = cluster.jobs_stale || this.isOld(cluster, "jobs");
    const jobs = cluster.jobs || [];
    const running = jobs.filter(job => job.state === "RUNNING").length;
    const pending = jobs.filter(job => job.state === "PENDING").length;
    const other = jobs.length - running - pending;
    const summary = cluster.jobs === null ? "Job status unavailable"
      : `${running} running · ${pending} in queue${other ? ` · ${other} other` : ""}${stale ? " · stale" : ""}`;
    const card = v_flex().id(`cluster-card-${i}`).flex_none().min_w(0).rounded(7).bg(t.raised);
    const heading = v_flex().id(`cluster-${i}`).h(76).flex_none().min_w(0).px(10).py(8).gap(6)
      .rounded(7).hover(s => s.bg(t.hover)).on_click((_e, cx) => {
        this.expandedHost = expanded ? null : cluster.host;
        this.jobPage = 0; cx.notify();
      });
    heading.child(h_flex().h(26).flex_none().min_w(0).items_center().gap(8).tooltip(tip)
      .child(svg(asset("server")).size(14).flex_none().text_color(tint))
      .child(div().flex_1().min_w(0).truncate().font_semibold().child(cluster.host))
      .child(meter)
      .child(div().w(65).flex_none().text_size(11).text_color(tint).child(state.label))
      .child(svg(asset(expanded ? "down" : "right")).size(12).flex_none().text_color(t.muted)));
    heading.child(div().h(20).min_w(0).truncate().text_size(11).text_color(stale ? t.dim : t.muted)
      .tooltip(`${summary}\nJobs checked ${cluster.jobs_at || "never"}${stale ? "\nLast known counts; refresh unavailable or overdue" : ""}`)
      .child(summary));
    card.child(heading);
    if (expanded) {
      const allJobs = [...jobs, ...(cluster.recent_jobs || [])];
      const page = pageItems(allJobs, this.jobPage, jobCapacity);
      const details = v_flex().id("cluster-jobs").flex_none().min_w(0).px(6).pb(6);
      details.child(this.section("My jobs", "", this.pager("jobs", page, (value, cx) => {
        this.jobPage = value; cx.notify();
      }, t), t));
      if (allJobs.length) details.children(page.items.map((job, index) => this.jobRow({...job, host: cluster.host, stale}, index, t)));
      else details.child(div().h(38).px(6).text_color(t.dim).child(stale ? "Job status unavailable" : "No active jobs"));
      card.child(details);
    }
    return card;
  }

  jobRow(job, i, t) {
    const state = jobStyle(job.state);
    const stale = job.stale;
    const tip = [job.name, `${job.host} · ${job.partition} · job ${job.id}`,
      state.label, `${job.elapsed} / ${job.time_limit}`, `${job.cpus} CPUs · ${job.nodes} nodes`, job.reason,
      stale ? "Stale: status could not be refreshed" : ""].filter(Boolean).join("\n");
    return h_flex().id(`job-${i}`).h(38).flex_none().min_w(0).items_center().gap(8).px(6).rounded(5).tooltip(tip)
      .hover(s => s.bg(t.hover))
      .child(svg(asset(stale ? "alert" : state.icon)).size(13).flex_none().text_color(stale ? t.dim : color(state.level, t)))
      .child(v_flex().flex_1().min_w(0).gap(1)
        .child(div().truncate().child(job.name))
        .child(div().text_size(10).truncate().text_color(t.dim).child(`${job.host} · ${job.id}`)))
      .child(div().max_w(75).truncate().flex_none().text_size(10).text_color(t.muted)
        .child(job.state === "LEFT_QUEUE" ? "Left queue" : job.state === "PENDING" ? "Pending" : job.elapsed));
  }

  dashboard(t) {
    const clusters = this.clusters;
    // Measurements are in window pixels, whereas GPUI sizes use unzoomed pixels.
    const height = this.height / (Number(settings().zoom) || 1);
    const available = Math.max(0, height - 50); // root padding, header and gap
    const expandedIndex = clusters.findIndex(cluster => cluster.host === this.expandedHost);
    const reserve = expandedIndex >= 0 ? 72 : 0; // detail header + one job + padding
    // Reserve the cluster pager only when necessary. Cards are 76px with 8px gaps.
    let capacity = Math.max(1, Math.floor((available - reserve + 8) / 84));
    if (clusters.length > capacity) capacity = Math.max(1, Math.floor((available - reserve - 28 + 8) / 84));
    const requested = expandedIndex >= 0 ? Math.floor(expandedIndex / capacity) : this.clusterPage;
    const cp = pageItems(clusters, requested, capacity);
    const remaining = available - (cp.pages > 1 ? 28 : 0) - cp.items.length * 84 + 8;
    const jobCapacity = Math.max(1, Math.floor((remaining - 34) / 38));
    const body = v_flex().flex_1().min_h(0).min_w(0);
    if (cp.pages > 1) body.child(this.section("Clusters", "", this.pager("clusters", cp, (value, cx) => {
      this.expandedHost = null; this.clusterPage = value; cx.notify();
    }, t), t));
    body.child(v_flex().min_w(0).gap(8).children(cp.items.map((cluster, i) => this.clusterCard(cluster, i, jobCapacity, t))));
    return body;
  }

  render(cx) {
    const t = theme();
    const root = v_flex().id("hpc-root").size_full().min_w(0).min_h(0).overflow_hidden().bg(t.surface)
      .text_color(t.foreground).text_size(12).p(8).gap(4)
      .on_size_change((size, cx) => {
        if (Math.abs(this.height - size.height) > 1) { this.height = size.height; cx.notify(); }
      });
    const header = h_flex().h(30).flex_none().min_w(0).items_center().gap(2)
      .child(div().flex_1().min_w(0).font_semibold().child(this.picking ? "HPC settings" : "HPC"));
    if (this.error) header.child(div().id("refresh-error").tooltip(`Refresh failed: ${this.error}`)
      .child(svg(asset("alert")).size(14).text_color(t.ansi3)));
    header.child(iconButton("pause", this.paused ? "play" : "pause", this.paused ? "Resume refresh" : "Pause refresh", cx => {
      this.paused = !this.paused; this.save(); if (!this.paused) this.refresh(cx); cx.notify();
    }, t, this.paused));
    header.child(iconButton("refresh", "refresh", this.busy ? "Checking…" : "Refresh now", cx => this.refresh(cx), t, this.busy));
    header.child(iconButton("settings", "gear", this.picking ? "Close settings" : "Configure hosts and refresh", cx => {
      this.picking = !this.picking; cx.notify();
    }, t, this.picking));
    root.child(header);
    if (this.picking) root.child(this.settingsView(t));
    else if (!this.selected.length && !this.options.snapshotFile) root.child(label("Choose hosts in settings", t));
    else if (!this.clusters.length && this.busy) root.child(label("Checking clusters…", t));
    else root.child(this.dashboard(t));
    return root;
  }
}
