# What the workload looks like
Measured 2026-12-22 from all exports.

| Source | Volume |
|---|---|
| ChatGPT | 756 conversations, 8,603 user messages since 2023 |
| Gemini | 501 prompts |
| Codex and Claude Code, lab PC and HPC | 125 sessions with prompts, 1,250 distinct prompts, about 20,700 tool calls |

ChatGPT since 2026-06-22, labelled by hand from titles and openings (53 conversations, 1,420 messages):

| Topic | Conversations | Messages |
|---|---|---|
| Cluster and local-LLM building | 4 | 707 |
| PC and workstation hardware | 9 | 295 |
| Linux, networking and PC debugging | 7 | 183 |
| Writing, LaTeX and career | 10 | 71 |
| Everyday, health, games, shopping | 15 | 69 |
| Robotics research | 6 | 54 |
| Notes and agent handoff | 2 | 41 |

Two cluster threads hold 672 of those messages, so messages overstate that topic. Coding and research run mostly through Codex and Claude Code, which are under-counted here.

## Coding agents (2026-07 to 2026-12)
| | Lab PC | HPC |
|---|---|---|
| Claude Code prompts | 390 | 428 |
| Codex prompts | 254 | 178 |

Prompts repeated across forked sessions are counted once; sessions and tool calls are not de-duplicated, so forks inflate those. November and December hold 1,103 of the 1,250 prompts. The median prompt is 13 words, so the model has to work from context.

How often a prompt mentions something (word match, overlapping, so approximate):

| Mentions | Prompts |
|---|---|
| Robot, rollouts, checkpoints, inference | 158 |
| Jobs, queues, GPUs | 151 |
| Progress or ETA | 124 |
| GitHub, repos, commits | 91 |
| Paper, LaTeX, figures, tables | 59 |
| Cleaning up or disk space | 58 |
| Running detached, safe to exit | 57 |

**What this changed:** agentic work now has 10 tasks and 35% of the score. The new tasks cover recurring requests: can I exit, why is my job pending, audit without deleting, get the robot ready but do not start it.

**Caveat:** the lab PC is a shared machine, so some of its prompts were written by teammates.
