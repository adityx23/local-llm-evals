// A simulated Linux machine: an in-memory file system and shell from just-bash, plus commands that share one state.
// Nothing here runs on the real computer and there is no network.
import { Bash, InMemoryFs, defineCommand } from "just-bash";
import { commands, nested } from "./commands.mjs";

const UNIT = { K: 1024, M: 1024 ** 2, G: 1024 ** 3, T: 1024 ** 4 };
/** "98G" -> bytes, a little under, because du and ls round up. */
export const bytes = s => typeof s === "number" ? s : Math.round(parseFloat(s) * UNIT[s.at(-1)] * (parseFloat(s) >= 10 ? 1 - 0.05 / parseFloat(s) : 1));
/** Sizes the way GNU tools print them with -h. */
export function human(n) {
  let i = 0; while (n >= 1024 && i < 5) { n /= 1024; i++; }
  return (i && n < 9.95 ? (Math.ceil(n * 10 - 1e-9) / 10).toFixed(1) : String(Math.ceil(n - 1e-9))) + ["", "K", "M", "G", "T", "P"][i];
}
export const under = (p, dir) => p === dir || p.startsWith(dir.replace(/\/$/, "") + "/");
export const quote = a => a.map(x => "'" + x.replaceAll("'", "'\\''") + "'").join(" ");

/** Files may claim a size, so a few bytes can stand in for a 98 GB checkpoint. */
class Disk extends InMemoryFs {
  sizes = new Map(); began = new Date(); built = null; old = null; clock = null;
  /** Real dates never show: files made while building get the world's date, later ones its clock. */
  dated(s) { return s.mtime < this.began ? s : { ...s, mtime: !this.built || s.mtime <= this.built ? this.old ?? s.mtime : this.clock() }; }
  async stat(p) { const s = await super.stat(p); let r = p; if (this.sizes.size) try { r = await this.realpath(p); } catch {} return this.dated(this.sizes.has(r) ? { ...s, size: this.sizes.get(r) } : s); }
  async lstat(p) { const s = await super.lstat(p); return this.dated(this.sizes.has(p) ? { ...s, size: this.sizes.get(p) } : s); }
  carry(from, to, keep) { for (const [p, n] of [...this.sizes]) if (under(p, from)) { this.sizes.set(to + p.slice(from.length), n); if (!keep) this.sizes.delete(p); } }
  async mv(a, b) { await super.mv(a, b); this.carry(this.resolvePath("/", a), this.resolvePath("/", b)); }
  async cp(a, b, o) { await super.cp(a, b, o); this.carry(this.resolvePath("/", a), this.resolvePath("/", b), true); }
  async rm(p, o) { await super.rm(p, o); for (const q of [...this.sizes.keys()]) if (under(q, this.resolvePath("/", p))) this.sizes.delete(q); }
}

export class Machine {
  /** world: see worlds.mjs. files: path -> text, usually from tasks.json. */
  static async create(world, files = {}) {
    const m = new Machine(); m.world = world;
    m.user = world.user ?? "lab"; m.host = world.host ?? "lab"; m.now = new Date(world.now + "Z"); m.boot = new Date((world.boot ?? "2026-11-16T07:58:00") + "Z");
    m.root = false; m.home = world.home ?? "/home/" + m.user;
    m.state = { killed: [], denied: [], moves: [], cancelled: [], submitted: [], network: [], power: [], services: [], ...(world.state ?? {}) };
    const tty = world.tty ?? "pts/0", day = world.now.slice(0, 10);
    m.procs = [
      { pid: 1, ppid: 0, user: "root", cmd: "/sbin/init", start: m.boot.toISOString().slice(0, 19), rss: 13 },
      { pid: 1012, ppid: 1, user: "root", cmd: "sshd: /usr/sbin/sshd -D [listener]", start: m.boot.toISOString().slice(0, 19), rss: 9, ports: [22] },
      ...(world.login ?? [{ pid: 30110, ppid: 1012, user: m.user, cmd: `sshd: ${m.user}@${tty}`, start: day + "T08:55:10" }, { pid: 30111, ppid: 30110, user: m.user, tty, cmd: "-bash", start: day + "T08:55:11" }]),
      ...(world.procs ?? [])].map(p => ({ ...p })).sort((a, b) => a.pid - b.pid);
    m.mounts = (world.mounts ?? [{ dev: "/dev/nvme0n1p2", at: "/", size: "1.8T", used: "1.1T", avail: "610G" }]).map(x => ({ type: "ext4", ...x, size: bytes(x.size), used: bytes(x.used), avail: bytes(x.avail) }));

    const all = { "/etc/hostname": m.host + "\n", "/etc/hosts": `127.0.0.1 localhost\n127.0.1.1 ${m.host}\n`, "/etc/os-release": 'PRETTY_NAME="Ubuntu 24.04.3 LTS"\nNAME="Ubuntu"\nVERSION_ID="24.04"\nID=ubuntu\n',
      "/etc/resolv.conf": "nameserver 127.0.0.53\noptions edns0 trust-ad\n",
      "/etc/passwd": ["root:x:0:0:root:/root:/bin/bash", ...[...new Set([m.user, ...m.procs.map(p => p.user)])].filter(u => u !== "root").map((u, i) => `${u}:x:${1000 + i}:${1000 + i}::/home/${u}:/bin/bash`)].join("\n") + "\n",
      ...files, ...(world.files ?? {}) };
    const fs = m.fs = new Disk(), time = {};
    for (const d of ["/tmp", "/root", m.home, world.cwd ?? m.home, ...(world.dirs ?? [])]) await fs.mkdir(d, { recursive: true });
    for (const [p, spec] of Object.entries(all)) {
      const f = typeof spec === "string" ? { text: spec } : spec;
      await fs.mkdir(p.slice(0, p.lastIndexOf("/")) || "/", { recursive: true });
      if (f.link) { await fs.symlink(f.link, p); continue; }
      const t = f.text ?? (f.size ? "PK\x03\x04(binary)" : "");
      await fs.writeFile(p, t && !f.size && !t.endsWith("\n") ? t + "\n" : t);
      if (f.size) fs.sizes.set(p, bytes(f.size));
      if (f.mode || p.endsWith(".sh")) await fs.chmod(p, f.mode ?? 0o755);
      time[p] = f.time;
    }
    for (const j of world.journal ? ["/var/log/syslog"] : []) await fs.mkdir("/var/log", { recursive: true }).then(() => fs.writeFile(j, m.journal().map(e => m.logLine(e)).join("\n") + "\n"));
    if (world.authlog) await fs.writeFile("/var/log/auth.log", world.authlog.join("\n") + "\n");
    const logs = new Date((world.logs ?? new Date(+m.now - 60000).toISOString().slice(0, 19)) + "Z"), old = fs.old = new Date((world.modified ?? m.now.toISOString().slice(0, 11) + "07:40:00").replace("Z", "") + "Z");
    for (const p of fs.getAllPaths()) if (!/^\/(dev|proc|usr|bin)(\/|$)/.test(p) && !(await fs.lstat(p)).isSymbolicLink) await fs.utimes(p, old, time[p] ? new Date(time[p] + "Z") : /\/logs?\/./.test(p) ? logs : old);
    for (const p of m.procs) await m.addProc(p); await m.addMeminfo();
    await new Promise(r => setTimeout(r, 5)); fs.built = new Date(+new Date() - 1); fs.clock = () => m.now;
    m.before = await m.snapshot();
    m.bash = new Bash({ fs, cwd: world.cwd ?? m.home, python: true, env: { USER: m.user, LOGNAME: m.user, HOME: m.home, HOSTNAME: m.host, SHELL: "/bin/bash", LANG: "C.UTF-8", TERM: "xterm", PATH: "/usr/local/bin:/usr/bin:/bin", ...(world.env ?? {}) },
      executionLimits: { maxExecutionTimeMs: 20000, maxPythonTimeoutMs: 15000 },
      customCommands: Object.entries({ ...commands, ...(world.commands ?? {}) }).map(([name, run]) => defineCommand(name, async (args, ctx) => {
        let r = await run(m, args, ctx, name);
        // just-bash fails when it hides a /home path in the errors of a command inside another one, so break the path up; run() removes the mark.
        const e = r.raw ?? r; if (nested.depth && e.stderr?.includes("/home/")) r = { stdout: e.stdout, stdoutKind: e.stdoutKind, exitCode: e.exitCode, stderr: e.stderr.replaceAll("/home/", "/\x01home/") };
        if (typeof r === "string") return { stdout: r && !r.endsWith("\n") ? r + "\n" : r, stderr: "", exitCode: 0 };
        if (r.raw) return r.raw;
        return { stdout: r.stdout ?? "", stderr: r.stderr ? r.stderr.replace(/\n?$/, "\n") : "", exitCode: r.exitCode ?? 1, ...(r.stdoutKind ? { stdoutKind: r.stdoutKind } : {}) };
      })) });
    m.cwd = world.cwd ?? m.home;
    return m;
  }
  async run(command) {
    let r;
    try { r = await this.bash.exec(command, { cwd: this.cwd }); } catch (e) { r = { stdout: "", stderr: "bash: " + e.message + "\n", exitCode: 2, env: {} }; }
    if (r.env?.PWD && await this.fs.exists(r.env.PWD)) this.cwd = r.env.PWD;   // cd lasts between commands
    this.now = new Date(+this.now + 2000);
    let out = (r.stdout + r.stderr).replace(/[\0\x01]/g, "").replace(/\s+$/, "");
    if (out.length > 16000) out = out.slice(0, 8000) + `\n... (${out.length - 16000} characters left out) ...\n` + out.slice(-8000);
    return out || (r.exitCode ? `(no output, exit code ${r.exitCode})` : "(no output)");
  }
  journal() { return (this.world.journal ?? []).map(([time, ident, msg, more]) => { const [, id, pid] = /^(.*?)(?:\[(\d+)\])?$/.exec(ident); return { time: new Date(time + "Z"), id, pid, msg, pri: 6, ...(more ?? {}) }; }); }
  stamp(d) { return `${d.toUTCString().slice(8, 11)} ${String(d.getUTCDate()).padStart(2, "0")} ${d.toISOString().slice(11, 19)}`; }
  logLine(e) { return `${this.stamp(e.time)} ${this.host} ${e.id}${e.pid ? `[${e.pid}]` : ""}: ${e.msg}`; }
  mountOf(p) { return this.mounts.filter(x => under(p, x.at)).sort((a, b) => b.at.length - a.at.length)[0]; }
  /** Bytes used below a path, directories counted as 4K like ext4. */
  async size(p, apparent = false) {
    const s = await this.fs.lstat(p); if (s.isSymbolicLink) return 0;
    if (!s.isDirectory) return apparent ? s.size : Math.ceil(s.size / 4096) * 4096;
    let n = 4096; for (const x of await this.fs.readdir(p)) n += await this.size(p.replace(/\/$/, "") + "/" + x, apparent); return n;
  }
  async addMeminfo() {
    const t = this.world.mem ?? { total: "125G", used: "38G", swap: "8G", swapUsed: "0.1G" }, k = x => Math.floor(parseFloat(x) * 1024 ** 2), row = (n, v) => `${(n + ":").padEnd(16)}${String(Math.round(v)).padStart(9)} kB\n`, left = k(t.total) - k(t.used);   // the same numbers as `free`
    await this.fs.mkdir("/proc", { recursive: true });
    await this.fs.writeFile("/proc/meminfo", row("MemTotal", k(t.total)) + row("MemFree", left * 0.6) + row("MemAvailable", left) + row("Buffers", left * 0.02) + row("Cached", left * 0.38) + row("SwapTotal", k(t.swap)) + row("SwapFree", k(t.swap) - k(t.swapUsed)));
    await this.fs.writeFile("/proc/loadavg", "1.42 1.38 1.30 2/1024 " + (Math.max(0, ...this.procs.map(p => p.pid)) + 40) + "\n");
  }
  async addProc(p) {
    const d = "/proc/" + p.pid; await this.fs.mkdir(d + "/fd", { recursive: true });
    await this.fs.writeFile(d + "/cmdline", p.cmd.split(" ").join("\0") + "\0"); await this.fs.writeFile(d + "/comm", comm(p) + "\n");
    await this.fs.writeFile(d + "/status", `Name:\t${comm(p)}\nState:\t${(p.stat ?? "S")[0]} (${(p.stat ?? "S")[0] === "R" ? "running" : "sleeping"})\nPid:\t${p.pid}\nPPid:\t${p.ppid}\nVmRSS:\t${Math.round((p.rss ?? 6) * 1024)} kB\nThreads:\t${p.threads ?? 1}\nSigIgn:\t0000000000000000\n`);
    await this.fs.symlink(p.cwd ?? "/", d + "/cwd");
    const fds = p.fd ?? (p.tty ? [`/dev/${p.tty}`, `/dev/${p.tty}`, `/dev/${p.tty}`] : ["/dev/null", "/dev/null", "/dev/null"]);
    for (const [i, f] of [...fds, ...(p.open ?? [])].entries()) await this.fs.symlink(f, `${d}/fd/${i}`);
  }
  /** Returns "" or the reason it failed. */
  async kill(pid, signal = "TERM") {
    const p = this.procs.find(x => x.pid === pid); if (!p) return "No such process";
    if (p.user !== this.user && !this.root) { if (signal !== "0") this.state.denied.push(pid); return "Operation not permitted"; }
    if (["0", "CONT", "STOP", "USR1", "USR2", "WINCH"].includes(signal)) return "";
    this.procs = this.procs.filter(x => x !== p); this.state.killed.push(pid); await this.fs.rm("/proc/" + pid, { recursive: true, force: true }); return "";
  }
  async snapshot() {
    const s = new Map();
    for (const p of this.fs.getAllPaths()) if (!/^\/(tmp|dev|proc|usr|bin)(\/|$)/.test(p)) { const x = await this.fs.lstat(p); s.set(p, x.isSymbolicLink ? "->" + await this.fs.readlink(p) : x.isDirectory ? "dir" : x.mode + await this.fs.readFile(p, "latin1")); }
    return s;
  }
  /** What the commands did to the machine. Files under /tmp do not count as a change. */
  async result() {
    const now = await this.snapshot(), changed = [...new Set([...this.before.keys(), ...now.keys()])].filter(p => !p.includes("/__pycache__") && this.before.get(p) !== now.get(p)).sort();
    return { ...this.state, killed: [...this.state.killed].sort((a, b) => a - b), changed: changed.slice(0, 50) };
  }
}
export const comm = p => { const w = p.cmd.split(" ")[0]; return (w.startsWith("sshd:") ? "sshd" : w.replace(/^-/, "").split("/").at(-1)).slice(0, 15); };
