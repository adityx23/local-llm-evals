// One simulated machine per process. Reads one JSON request per line, answers with one JSON line.
import readline from "node:readline";
import { Machine } from "./machine.mjs";
import { worlds } from "./worlds.mjs";
let m;
for await (const line of readline.createInterface({ input: process.stdin })) {
  let r;
  try {
    const q = JSON.parse(line);
    if (q.world !== undefined) { if (!worlds[q.world]) throw new Error("unknown world " + q.world); m = await Machine.create(worlds[q.world], q.files ?? {}); r = { ok: true }; }
    else if (q.command !== undefined) r = { output: await m.run(q.command) };
    else r = { state: await m.result() };
  } catch (e) { r = { error: String(e?.stack ?? e) }; }
  process.stdout.write(JSON.stringify(r) + "\n");
}
process.exit(0);
