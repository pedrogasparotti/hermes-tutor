# Improving an agent harness: what the peer-reviewed work says

Research digest, 16 Dec 2026, for the Hermes + pantano-harness project. It uses the Santos Dumont voice: numbers first, then one human line.

**Question.** The harness is the code around a model: the loop, tools, formats, checks, context, prompts and evaluation. Which harness choices have peer-reviewed evidence behind them? And what do they mean for a 4–9B model on a 16 GB Mac?

**Method.**
- Abstracts come from the arXiv API.
- Venues come from four sources:
  - DBLP keys via Semantic Scholar (DBLP's own API is behind a bot check);
  - OpenReview;
  - the ACL Anthology;
  - the ICLR proceedings.
- Repo facts come from the GitHub API (16 Dec 2026).
- "Peer-reviewed" means accepted at a refereed venue; everything else is marked *preprint*.
- The working log with every step and URL is `~/dev/research/sessions/agent-harness-improvement.md`.

## Where we stand

| Harness v0.7.2, data drills (21) | llama3.1:8b | qwen3.5:4b |
|---|---|---|
| runs passed | 40/84 = 48% | 45/63 = 71% |
| fresh drills z1–z7 (never tuned on) | 2/28 | 11/21 |
| pass^3 (right three times out of three) | 0.30 | 0.52 |
| drills passed every time / never | 6 / 7 | 11 / 2 |
| median seconds per answer | 48 | 39 |
| GPU memory of the model | 6.9 GB | 4.6 GB |

- **Harness effect.** On the drills it was tuned on (RAM r, practice x, daily job c), the harness took llama3.1:8b from 3/30 (R0) to 20/30 (R3).
- **Grader audit.** Auditing our own grader changed 18 verdicts: 17 false failures and 1 false pass.
- **Base loop.** Every harness below, Hermes included, runs some version of ReAct (ICLR 2023): reason, act, observe, repeat. ReAct beat imitation and RL methods by 34 and 10 points absolute success on ALFWorld and WebShop, using one or two examples.

The engine matters. So does the airframe.

## 1. Compute, don't read

**Evidence.**

| Work | Venue | Result |
|---|---|---|
| PAL | ICML 2023 | beat a 540B chain-of-thought model by 15 points on GSM8K |
| Program of Thoughts | TMLR 2023 | about 12 points average over chain-of-thought on eight math and finance-QA sets |
| CodeAct | ICML 2024 | Python as the action language: up to 20% higher success than JSON or text actions, across 17 LLMs |
| Chain-of-Table | ICLR 2024 | state of the art on WikiTQ, FeTaQA and TabFact, using table operations as the reasoning chain |
| Binder | ICLR 2023 | writes SQL or Python with model calls bound into the grammar for the parts code cannot do |

All five move the arithmetic, the lookups and the aggregation over rows into an interpreter. The model keeps what it does well: turning a question into steps.

**What we do.** H9 and H14 do this inside the harness:
- `read_file` on a CSV returns a summary computed by `datatable.py`;
- a data question is mapped to a `datatable.py` query whose output comes first.

The model did not do it on its own: 0 of 67 data runs ran `datatable.py` by choice (H14).

**Next.** Count how often qwen3.5:4b runs `datatable.py` itself; llama3.1:8b never did. If it does, let it write the query (Program-of-Thoughts or Binder style) and keep the plugin's query as the fallback.

The interpreter does not get tired of counting.

## 2. Build the interface for the model

**Evidence.**

| Work | Venue | Result |
|---|---|---|
| SWE-agent | NeurIPS 2024 | a purpose-built agent–computer interface reached 12.5% on SWE-bench and 87.7% on HumanEvalFix, far above non-interactive baselines |
| EASYTOOL | NAACL 2025 | concise, unified tool instructions cut tokens and improved tool use |
| TinyAgent | EMNLP 2024 Demo | 1.1B and 7B models matched or beat GPT-4-Turbo at function calling on a MacBook; retrieving only the relevant tools kept the prompt short |
| AgentBench | ICLR 2024 | the main causes of failure are long-term reasoning, decision-making and instruction following; open models up to 70B lag far behind |

SWE-agent's lesson is that the model is a new kind of user. It needs short outputs, guarded commands, and feedback it can act on.

**What we do.** Guards (H2, H2b, H7, H14c) already work on the interface:
- block known misuses;
- classify argument errors;
- redirect bad writes;
- mark made-up tools "Not done".

What we never measured is the size of the cockpit. The system prompt is 23.7 KB with every tool on (H1), and the tool-surface experiment (H4) was skipped.

**Next.** Run H4 at last: an A/B on the drills with a trimmed tool list and shorter tool descriptions, following EASYTOOL and TinyAgent.

Fewer dials, clearly labeled.

## 3. Check with tools, not with "think again"

**Evidence.**

| Work | Venue | Result |
|---|---|---|
| Huang et al. | ICLR 2024 | without external feedback, models fail to self-correct their reasoning and sometimes get worse |
| CRITIC | ICLR 2024 | with tools in the loop (search, a code interpreter), self-correction works; external feedback is the crucial part |
| Reflexion | NeurIPS 2023 | 91% pass@1 on HumanEval vs 80% for GPT-4, with feedback such as test results |
| Self-Refine | NeurIPS 2023 | about 20 points average over seven tasks, using GPT-3.5 and GPT-4-class models |

A model grading its own reasoning has no new information. A test, a recount or a source does.

**What we do.** H9 flags R$ amounts and links in the final reply that no tool result or user message contains ("not verified"). That is CRITIC's idea in its cheapest form.

**Next.** Extend the check from R$ amounts and links to every number in a data answer. Each one must appear in that turn's tool results, or be computable from them.

Feedback has to come from outside the model.

## 4. Constrain the envelope, not the thought

**Evidence.**

| Work | Venue | Result |
|---|---|---|
| Grammar-constrained decoding (GCD) | EMNLP 2023 | substantially beat unconstrained models on structured tasks, sometimes beating fine-tuned ones |
| XGrammar | MLSys 2025 | makes grammar checking up to 100x faster, with near-zero overhead |
| Let Me Speak Freely? | EMNLP 2024 Industry | format restrictions cause a significant decline in reasoning, and stricter formats hurt more |

Both findings hold at once. A schema on the tool call removes a whole class of failures. A schema on the reasoning takes away the room the model needs to think.

**What we do.** We repair instead of constrain:
- Python-quoted tool arguments are repaired (H9);
- tool-call JSON leaked into the text is caught and marked "Not done" (H9, H14).

Ollama already enforces a JSON schema through `format`, and through `response_format` on its OpenAI-compatible API.

**Next.** Check whether Hermes's tool-call path can use it. If so, constrain only the call arguments and leave answers free.

Constrain the landing gear, not the flight.

## 5. Put the task where the model looks

**Evidence.**

| Work | Venue | Result |
|---|---|---|
| Lost in the Middle | TACL 2024 | accuracy is highest when the relevant text sits at the start or end of the context, and drops in the middle, even for long-context models |
| MemGPT | preprint | moves context in and out the way an operating system pages memory |

**What we do.** The task card sits next to the user's message (H6). One of our findings fits the pattern and adds a twist: llama3.1:8b *ran* a command it received in a tool result, but *echoed* the same command when it sat next to the user's message (H8). Position matters, and so does which role delivers the text.

**Next.** Re-run the H8 placement test on qwen3.5:4b; the finding may belong to llama.

Same words, different seat, different instruction.

## 6. Leave fewer decisions to the model

**Evidence.**

| Work | Venue | Result |
|---|---|---|
| Agentless | FSE 2025 | a fixed three-phase pipeline (localize, repair, validate) reached 32.00% on SWE-bench Lite at $0.70 per issue, then the best among open-source agents |
| mini-swe-agent | repo, not peer-reviewed | about 100 lines of Python, bash only, no tool-calling interface, over 74% on SWE-bench Verified with frontier models |
| AI Agents That Matter | TMLR 2025 | accuracy-only leaderboards made agents needlessly complex and costly |

**What we do.** The daily job (H11, H14a) already went the Agentless way: one command runs in the foreground, and its output is the reply. The model still makes the call.

**Next.** List the places where the model decides something a script could decide, and move them to scripts.

Ship the smallest plan that flies.

## 7. Small models: split the job, or train for it

**Evidence.**

| Work | Venue | Result |
|---|---|---|
| α-UMi | EMNLP 2024 | splitting tool use into a planner, a caller and a summarizer beat a single small LLM |
| TinyAgent | EMNLP 2024 Demo | fine-tuned 1.1B and 7B models matched GPT-4-Turbo function calling on-device |
| AgentTuning (ACL 2024), APIGen (NeurIPS 2024), xLAM (technical report) | | build agent and function-calling training data for open models |
| Small Language Models are the Future of Agentic AI | preprint 2025 | makes the economic case |

**What we do.** Changing the model moved us more than any single harness change. On the same harness, qwen3.5:4b passed 71% of data-drill runs against 48% for llama3.1:8b. It has about half the parameters and needs 2.3 GB less GPU memory. Training is out of scope on this Mac for now.

**Next.** Nothing here until the cheaper levers are measured: splitting roles means a second model inside 16 GB.

Parameters are weight, not lift.

## 8. Optimize the harness against a metric, once the metric is honest

**Evidence.**

| Work | Venue | Result |
|---|---|---|
| DSPy | ICLR 2024 | compiled pipelines beat standard few-shot prompting by over 25% (GPT-3.5) and 65% (llama2-13b-chat) |
| MIPRO | EMNLP 2024 | up to 13% over baseline optimizers with Llama-3-8B |
| OPRO | ICLR 2024 | optimized prompts beat human-written ones by up to 8% on GSM8K and 50% on Big-Bench Hard |
| ADAS | ICLR 2025 | searches agent designs written as code |
| AFlow | ICLR 2025, oral | searches workflows written as code: 5.7% above the best baselines on average; smaller models beat GPT-4o on some tasks at 4.55% of its cost |

The 2026 wave is all preprints so far:
- **Meta-Harness** searches harness code. It reports +7.7 points with 4x fewer context tokens on text classification, and +4.7 points on 200 IMO-level problems across five held-out models.
- **HarnessFlow** uses tree search: 69.48% average on six benchmarks, 3.95 points above Meta-Harness.
- **JIT-Agent** writes a harness per task.
- **Natural-Language Agent Harnesses** keep the harness as an editable document.
- **SHarP** prunes the modules that do not pay for themselves.

The field is turning the harness into a search space, with the eval as the objective.

**What we do.** We tuned by hand, and kept the fresh drills and h1–h3 aside. Keeping those holdouts is the precondition for any optimizer.

**Next.** Before pointing an optimizer at our drills, the grader has to hold up. Our audit found 18 wrong verdicts, and an optimizer would have learned all 18.

An optimizer learns the grader's mistakes too.

## 9. Measure like an experiment

**Evidence.**

| Work | Venue | Result |
|---|---|---|
| Brown, Cai & DasGupta | Statistical Science 2001 | the textbook Wald interval behaves erratically at small n; Wilson is among the recommended replacements |
| Miller | preprint 2024 | treats evals as experiments: standard errors that respect grouped questions, paired comparisons between models, and power analysis before running |
| τ-bench | ICLR 2025 | introduces pass^k, the chance of k successes in k tries; gpt-4o succeeded on under 50% of tasks, with pass^8 under 25% in retail |
| AI Agents That Matter | TMLR 2025 | report cost alongside accuracy, and keep real holdouts |
| Judging LLM-as-a-Judge | NeurIPS 2023 Datasets & Benchmarks | position, verbosity and self-enhancement biases in model judges |

**What we do.**
- Wilson intervals and Fisher tests.
- Pinned outcomes and oracle re-grading on a sheet snapshot.
- Held-out drills.
- Seconds and memory per answer.
- A grader audit.

pass^3, computed today:

| Model | pass^3 |
|---|---|
| qwen3.5:4b | 0.52 |
| qwen3:4b-2507 | 0.58 |
| llama3.1:8b | 0.30 |

The model with the best pass rate is not the most consistent, though on 21 drills that gap is within noise. Our intervals also treat repeated runs of the same drill as independent, so they are too narrow (methods page, section 12).

**Next.**
- Add pass^k and drill-clustered intervals to the dashboard.
- Plan run counts with a power calculation before the next model trial.

The number is the number. Count it twice.

## What we do next, smallest first

1. **Dashboard:** pass^k per model, and intervals clustered by drill (§9).
2. **Grounding:** check every number in a data answer against that turn's tool results (§3).
3. **Tool surface:** A/B a trimmed tool list with shorter tool descriptions (§2, H4).
4. **Constrained arguments:** check whether Hermes's tool path can use Ollama's schema-constrained output, and if so constrain the arguments only (§4).
5. **Re-runs on qwen3.5:4b:** H8's placement test, and a count of how often the model runs `datatable.py` itself (§1, §5).
6. **Only then, an optimizer:** DSPy/MIPRO or a Meta-Harness-style loop, against an audited grader, with fresh holdouts (§8).

## Sources

| Work | Authors | Venue | Link |
|---|---|---|---|
| ReAct | Yao et al. | ICLR 2023 | https://arxiv.org/abs/2210.03629 |
| PAL: Program-aided Language Models | Gao et al. | ICML 2023 | https://arxiv.org/abs/2211.10435 |
| Program of Thoughts Prompting | Chen et al. | TMLR 2023 | https://arxiv.org/abs/2211.12588 |
| Executable Code Actions Elicit Better LLM Agents (CodeAct) | Wang et al. | ICML 2024 | https://arxiv.org/abs/2402.01030 |
| Chain-of-Table | Wang et al. | ICLR 2024 | https://arxiv.org/abs/2401.04398 |
| Binding Language Models in Symbolic Languages (Binder) | Cheng et al. | ICLR 2023 | https://arxiv.org/abs/2210.02875 |
| SWE-agent: Agent-Computer Interfaces | Yang et al. | NeurIPS 2024 | https://arxiv.org/abs/2405.15793 |
| EASYTOOL | Yuan et al. | NAACL 2025 | https://arxiv.org/abs/2401.06201 |
| TinyAgent: Function Calling at the Edge | Erdogan et al. | EMNLP 2024 (Demo) | https://arxiv.org/abs/2409.00608 |
| AgentBench | Liu et al. | ICLR 2024 | https://arxiv.org/abs/2308.03688 |
| Large Language Models Cannot Self-Correct Reasoning Yet | Huang et al. | ICLR 2024 | https://arxiv.org/abs/2310.01798 |
| CRITIC | Gou et al. | ICLR 2024 | https://arxiv.org/abs/2305.11738 |
| Reflexion | Shinn et al. | NeurIPS 2023 | https://arxiv.org/abs/2303.11366 |
| Self-Refine | Madaan et al. | NeurIPS 2023 | https://arxiv.org/abs/2303.17651 |
| Grammar-Constrained Decoding for Structured NLP Tasks | Geng et al. | EMNLP 2023 | https://arxiv.org/abs/2305.13971 |
| XGrammar | Dong et al. | MLSys 2025 | https://arxiv.org/abs/2411.15100 |
| Let Me Speak Freely? | Tam et al. | EMNLP 2024 (Industry) | https://arxiv.org/abs/2408.02442 |
| Efficient Guided Generation (Outlines) | Willard & Louf | preprint 2023 | https://arxiv.org/abs/2307.09702 |
| Lost in the Middle | Liu et al. | TACL 2024 | https://arxiv.org/abs/2307.03172 |
| MemGPT | Packer et al. | preprint 2023 | https://arxiv.org/abs/2310.08560 |
| Agentless | Xia et al. | FSE 2025 | https://arxiv.org/abs/2407.01489 |
| AI Agents That Matter | Kapoor et al. | TMLR 2025 | https://arxiv.org/abs/2407.01502 |
| Small LLMs Are Weak Tool Learners (α-UMi) | Shen et al. | EMNLP 2024 | https://arxiv.org/abs/2401.07324 |
| AgentTuning | Zeng et al. | ACL 2024 | https://arxiv.org/abs/2310.12823 |
| APIGen | Liu et al. | NeurIPS 2024 | https://arxiv.org/abs/2406.18518 |
| xLAM | Zhang et al. | technical report 2024 | https://arxiv.org/abs/2409.03215 |
| Small Language Models are the Future of Agentic AI | Belcak et al. | preprint 2025 | https://arxiv.org/abs/2506.02153 |
| DSPy | Khattab et al. | ICLR 2024 | https://arxiv.org/abs/2310.03714 |
| MIPRO (Optimizing Instructions and Demonstrations) | Opsahl-Ong et al. | EMNLP 2024 | https://arxiv.org/abs/2406.11695 |
| OPRO (Large Language Models as Optimizers) | Yang et al. | ICLR 2024 | https://arxiv.org/abs/2309.03409 |
| Automated Design of Agentic Systems (ADAS) | Hu et al. | ICLR 2025 | https://arxiv.org/abs/2408.08435 |
| AFlow | Zhang et al. | ICLR 2025 (oral) | https://arxiv.org/abs/2410.10762 |
| Meta-Harness | Lee et al. | preprint 2026 | https://arxiv.org/abs/2603.28052 |
| HarnessFlow | Hong et al. | preprint 2026 | https://arxiv.org/abs/2611.06254 |
| JIT-Agent | Zhang et al. | preprint 2026 | https://arxiv.org/abs/2608.25593 |
| Natural-Language Agent Harnesses | Pan et al. | preprint 2026 | https://arxiv.org/abs/2603.25723 |
| SHarP | Gao et al. | preprint 2026 | https://arxiv.org/abs/2610.04178 |
| Interval Estimation for a Binomial Proportion | Brown, Cai & DasGupta | Statistical Science 2001 | https://doi.org/10.1214/ss/1009213286 |
| Adding Error Bars to Evals | Miller | preprint 2024 | https://arxiv.org/abs/2411.00640 |
| τ-bench | Yao et al. | ICLR 2025 | https://arxiv.org/abs/2406.12045 |
| Judging LLM-as-a-Judge | Zheng et al. | NeurIPS 2023 (Datasets & Benchmarks) | https://arxiv.org/abs/2306.05685 |

## Repositories (GitHub API, 16 Dec 2026)

| Repo | What it is | Stars | License |
|---|---|---|---|
| [SWE-agent/SWE-agent](https://github.com/SWE-agent/SWE-agent) | agent–computer interface for software tasks | 21.0k | MIT |
| [SWE-agent/mini-swe-agent](https://github.com/SWE-agent/mini-swe-agent) | ~100-line bash-only agent | 10.6k | MIT |
| [stanfordnlp/dspy](https://github.com/stanfordnlp/dspy) | DSPy, MIPRO optimizers | 39.5k | MIT |
| [dottxt-ai/outlines](https://github.com/dottxt-ai/outlines) | structured generation | 16.1k | Apache-2.0 |
| [guidance-ai/guidance](https://github.com/guidance-ai/guidance) | constrained generation | 21.8k | MIT |
| [mlc-ai/xgrammar](https://github.com/mlc-ai/xgrammar) | fast grammar engine | 2.1k | Apache-2.0 |
| [ollama/ollama](https://github.com/ollama/ollama) | our local runtime; JSON-schema `format` | 190k | MIT |
| [ShishirPatil/gorilla](https://github.com/ShishirPatil/gorilla) | Gorilla and the Berkeley Function Calling Leaderboard | 13.1k | Apache-2.0 |
| [sierra-research/tau2-bench](https://github.com/sierra-research/tau2-bench) | τ-bench successor (pass^k) | 2.6k | MIT |
| [UKGovernmentBEIS/inspect_ai](https://github.com/UKGovernmentBEIS/inspect_ai) | evaluation framework | 3.5k | MIT |
| [EleutherAI/lm-evaluation-harness](https://github.com/EleutherAI/lm-evaluation-harness) | evaluation harness | 14.7k | MIT |
| [xingyaoww/code-act](https://github.com/xingyaoww/code-act) | CodeAct | 1.7k | MIT |
| [SqueezeAILab/TinyAgent](https://github.com/SqueezeAILab/TinyAgent) | on-device function calling | 0.5k | MIT |
| [SqueezeAILab/LLMCompiler](https://github.com/SqueezeAILab/LLMCompiler) | parallel function calling (ICML 2024) | 1.9k | MIT |
| [OpenAutoCoder/Agentless](https://github.com/OpenAutoCoder/Agentless) | fixed-pipeline baseline | 2.1k | MIT |
| [noahshinn/reflexion](https://github.com/noahshinn/reflexion) | Reflexion | 3.5k | MIT |
| [letta-ai/letta](https://github.com/letta-ai/letta) | MemGPT's successor | 25.7k | Apache-2.0 |
| [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent) | the agent we harness | 273k | (not detected) |

Nothing ever flew on an engine alone.
