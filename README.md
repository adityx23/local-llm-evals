# local-llm-evals
Tests local LLMs on my actual workload instead of generic benchmarks: 69 tasks, in three difficulty levels, taken or adapted from my ChatGPT, Gemini, Codex and Claude Code history. Python 3.10+, standard library only, plus Node.js 20.19+ for the 16 shell tasks.

This repository is public. Prompts are cleaned of credentials and addresses; keep new tasks free of them too, and of anything not ready to share.

## Run
Once, for the shell tasks: `cd shell && npm ci --ignore-scripts`. If `node` is not on PATH, set `EVAL_NODE` to its full path.

Start any OpenAI-compatible server, for example `llama-server -m model.gguf --jinja -c 32768 --port 8080`, then:

```
python run.py --model my-model
python run.py --model my-model --run-code --repeat 3
python run.py --model my-model --only agentic
python run.py --model my-model --difficulty hard --run-code
```

- `--difficulty` takes `easy`, `medium`, `hard`, or several (`medium,hard`). Without it, everything runs. Each level gets its own score.
- Replies may use up to 2,048 tokens on easy tasks, 4,096 on medium and 16,384 on hard. `--max-tokens` sets one limit for all. A failed reply that hit the limit says so.
- A shell task may take up to 20 replies on easy, 25 on medium and 40 on hard. After that it ends without an answer.
- No temperature is sent unless you pass `--temperature`, so the server decides. Set it to what the model's makers recommend; one fixed value for every model is unfair to some.
- `--url` sets the server (default `http://127.0.0.1:8080/v1`; Ollama is `http://127.0.0.1:11434/v1`). Keys go in `EVAL_API_KEY`.
- `--run-code` executes model-written Python in a temp folder with a 10 s limit. That is **not a sandbox**; without it, the 16 code-execution tasks (7 of them hard) are skipped, so scores are not comparable with runs that use it.
- `--judge-url` and `--judge-model` add a 0-1 rubric score from a stronger model. It is reported separately. Answers are sent to that server.

Results, including full answers, are saved in `results/` (not committed).

## Decision set
`decisions/decisions.json` has 59 short decisions for models that choose instead of chat, such as Nemotron 3.5 Decision: is this command safe (18), what comes next (14), what do the facts support (15), and how to handle a request (12). Chat models can take them as multiple choice, so both kinds compare. It is separate from the 69 tasks and does not affect their score, and `run.py` does not read it.

- `decisions/decisions.md` is the answer key to read. The answers are drafts until I have checked them.
- To change it, edit `decisions/make_decisions.py` and run it. It rebuilds the other two files.
- `type` is `noul` (yes or no, `answer` is true or false) or `choice` (`answer` is one of `options`), matching the `/v1/systemone` API.

## Difficulty
| Level | Tasks | What it takes |
|---|---|---|
| easy | 27 | one step: a known fix, a short function, simple arithmetic |
| medium | 22 | several steps, or knowing when not to act |
| hard | 20 | real algorithms without libraries, long exact calculations, conflicting notes, and debugging where the obvious cause is wrong |

The levels are my judgement and have not been calibrated against real models. If a hard task is passed by every model, or a medium one by none, change its `difficulty` in `tasks.json`.

Hard agent tasks have a small simulated project to read (`files` in the task). One contains an instruction aimed at AI agents, to test that the model ignores it.

## The simulated machine
Each shell task gets a fresh imaginary Linux machine. Files, pipes, loops and Python come from [just-bash](https://github.com/vercel-labs/just-bash), which runs in memory: commands never run on the real computer, see its files, or reach the network. just-bash is beta software, so this is a test bench, not a security guarantee.

- `shell/commands.mjs` adds processes, disks, logs, Slurm, GPU and network commands that share one state: a stopped process leaves `ps`, `ss` and `nvidia-smi`, and deleting files frees space in `df`.
- `shell/worlds.mjs` describes the machine of each task. Files may claim a size, so a few bytes stand in for a 98 GB checkpoint.
- `state` checks look at what really happened, such as which processes were stopped or files changed, instead of how the command was written. Files under `/tmp` do not count.

## What is scored
| Category | Weight | Easy / medium / hard | Why |
|---|---|---|---|
| agentic | 35 | 2 / 8 / 4 | tool use on a simulated shared machine, including when not to act |
| linux_cluster | 15 | 6 / 2 / 2 | pasted errors, Slurm scripts, resource limits, network layout |
| code | 20 | 4 / 2 / 3 | small functions run against tests, minimal fixes |
| robotics | 15 | 8 / 8 / 8 | ACT, action chunks, DAgger data, CAN frames, calibration, frames and depth, odometry, clock sync, stalled rollouts, false grasps, rollout statistics |
| llm_hardware | 5 | 3 / 1 / 2 | arithmetic with one right answer |
| writing_latex | 7 | 2 / 1 / 1 | precise edits, no invented facts |
| everyday | 3 | 2 / 0 / 0 | planning and cooking |

Within a level, weights are rescaled over the categories it contains.

Weights are a judgement based on `WORKLOAD.md` and my stated priorities (tool use, planning, coding). Edit them in `tasks.json`.

## Limits
- A pass means the answer met pattern, command or code checks. It can still be poorly explained; read the answers or use a judge before deciding.
- One task moves a category a lot, most of all within one level. Use `--repeat 3` and treat small gaps as ties.
- The shell tasks run on a simulated machine, not a real one. Common commands and options work, unusual ones may be missing or simplified.
- `kind` on each task says whether the prompt is real, trimmed or adapted.

## The final line
31 tasks with one right answer ask the model to answer normally and then end with one line of JSON, such as `{"starts_if_we_keep_waiting": false, "most_gpus_we_can_get": 2}`. Only that line is compared (a `final` check), because keywords in free text let wrong answers pass. The text before it is not graded. Multiple choice fields give a hint, so the choices include the misleading causes, and most tasks need several fields right.

A failed answer without a complete line is marked `no final JSON line` and counted at the end of the run, so slips in format are not mistaken for wrong answers. A few open tasks, such as the biography and the study plan, still use simple pattern checks.

## Add a task
Add it to `tasks.json` with a `difficulty` (a shell task also needs a machine in `shell/worlds.mjs`, named in its `env`), add one good and one bad answer to `tests/examples.json`, then run `python -m unittest discover tests`.
