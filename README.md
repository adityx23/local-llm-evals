# local-llm-evals
Tests local LLMs on my actual workload instead of generic benchmarks: 40 tasks taken or adapted from my ChatGPT, Gemini, Codex and Claude Code history. Python 3.10+, standard library only.

**Keep this repository private.** Prompts are cleaned of credentials and addresses, but they reflect unpublished research directions.

## Run
Start any OpenAI-compatible server, for example `llama-server -m model.gguf --jinja -c 16384 --port 8080`, then:

```
python run.py --model my-model
python run.py --model my-model --run-code --repeat 3
python run.py --model my-model --only agentic
```

- `--url` sets the server (default `http://127.0.0.1:8080/v1`; Ollama is `http://127.0.0.1:11434/v1`). Keys go in `EVAL_API_KEY`.
- `--run-code` executes model-written Python in a temp folder with a 10 s limit. That is **not a sandbox**; without it, the five code-execution tasks are skipped, so scores are not comparable with runs that use it.
- `--judge-url` and `--judge-model` add a 0-1 rubric score from a stronger model. It is reported separately. Answers are sent to that server.

Results, including full answers, are saved in `results/` (not committed).

## What is scored
| Category | Weight | Tasks | Why |
|---|---|---|---|
| agentic | 35 | 10 | tool use on a simulated shared machine, including when not to act |
| linux_cluster | 15 | 8 | pasted errors, Slurm scripts, resource limits, network layout |
| code | 20 | 6 | small functions run against tests, minimal fixes |
| robotics | 15 | 7 | ACT, LeRobot, pose formats, rollout statistics, test-time training |
| llm_hardware | 5 | 4 | arithmetic with one right answer |
| writing_latex | 7 | 3 | precise edits, no invented facts |
| everyday | 3 | 2 | planning and cooking |

Weights are a judgement based on `WORKLOAD.md` and my stated priorities (tool use, planning, coding). Edit them in `tasks.json`.

## Limits
- A pass means the answer met pattern, command or code checks. It can still be poorly explained; read the answers or use a judge before deciding.
- With 40 tasks, one task moves a category a lot. Use `--repeat 3` and treat small gaps as ties.
- Agent tasks use canned command output. An unusual but valid command may get no output.
- `kind` on each task says whether the prompt is real, trimmed or adapted.

## Add a task
Add it to `tasks.json`, add one good and one bad answer to `tests/examples.json`, then run `python -m unittest discover tests`.
