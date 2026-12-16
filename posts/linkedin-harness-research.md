# LinkedIn draft: what the research says about agent harnesses

Status: draft for Pedro to edit and post. Nothing here has been published.

Notes:
- Focus: research digest, with the project as one short example.
- Voice: Santos Dumont.
- Every number in the example comes from `research/sources-ledger.md` (sections M2–M4 and H17).
- The research itself is in `research/harness-literature.md`.

---

## English

Better engines help. Nothing ever flew on an engine alone.

Lately we have been building a harness for a small local model: the code between the model and the world. Tools, guards, prompts, checks, and the tests that tell us whether any of it works. Then we read what peer-reviewed research says about doing it well. Seven findings held up:

1. Compute, don't read. PAL (ICML 2023) and Program of Thoughts (TMLR 2023) move the arithmetic into an interpreter: +15 and about +12 points over chain-of-thought baselines.

2. Design the interface for the model. SWE-agent (NeurIPS 2024) showed that the agent–computer interface itself changes results: short outputs, guarded commands, feedback the model can act on.

3. Check with tools, not with "think again". Without external feedback, models fail to self-correct their reasoning (ICLR 2024). With tool feedback, they can (CRITIC, ICLR 2024).

4. Constrain the envelope, not the thought. Grammar-constrained decoding fixes structure (EMNLP 2023). Strict output formats hurt reasoning (EMNLP 2024 Industry).

5. Leave fewer decisions to the model. Agentless (FSE 2025): a fixed three-step pipeline solved 32% of SWE-bench Lite at $0.70 per issue.

6. Measure reliability, not luck. τ-bench (ICLR 2025) asks whether the agent is right k times out of k (pass^k). AI Agents That Matter (TMLR 2025): report cost, keep a real holdout.

7. The harness is becoming a search space. ADAS and AFlow (ICLR 2025) search agent designs written as code. 2026 preprints such as Meta-Harness search whole harnesses.

Our own small example, a 4B–8B model on a 16 GB laptop:
- On the drills we tuned on, the harness took llama3.1:8b from 3/30 to 20/30.
- On the same harness, qwen3.5:4b, with about half the parameters, passed 71% of data-drill runs against 48%. On fresh drills we never tuned on, it passed 11/21 against 2/28.
- But it was right three times out of three on only 52% of the drills (pass^3).
- And an audit of our own grader changed 18 verdicts. An optimizer pointed at that grader would have learned all 18.

The number is the number. Count it twice.

Sources in the first comment.

---

## Português (Brasil)

Motor melhor ajuda. Mas nada nunca voou só com o motor.

Nas últimas semanas construímos um harness para um modelo pequeno rodando localmente: o código entre o modelo e o mundo. Ferramentas, travas, prompts, checagens e os testes que dizem se alguma coisa disso funciona. Depois fomos ver o que a pesquisa revisada por pares diz sobre fazer isso bem. Sete achados se sustentaram:

1. Calcule, não leia. PAL (ICML 2023) e Program of Thoughts (TMLR 2023) passam a aritmética para um interpretador: +15 e cerca de +12 pontos sobre o chain-of-thought.

2. Desenhe a interface para o modelo. O SWE-agent (NeurIPS 2024) mostrou que a própria interface agente–computador muda o resultado: saídas curtas, comandos com trava, retorno que o modelo consegue usar.

3. Cheque com ferramentas, não com "pense de novo". Sem retorno externo, os modelos não conseguem corrigir o próprio raciocínio (ICLR 2024). Com retorno de ferramentas, conseguem (CRITIC, ICLR 2024).

4. Restrinja o envelope, não o pensamento. Decodificação guiada por gramática conserta a estrutura (EMNLP 2023). Formatos de saída rígidos pioram o raciocínio (EMNLP 2024 Industry).

5. Deixe menos decisões para o modelo. Agentless (FSE 2025): um pipeline fixo de três passos resolveu 32% do SWE-bench Lite a US$ 0,70 por issue.

6. Meça confiabilidade, não sorte. O τ-bench (ICLR 2025) pergunta se o agente acerta k vezes em k (pass^k). AI Agents That Matter (TMLR 2025): reporte o custo e guarde um holdout de verdade.

7. O harness está virando um espaço de busca. ADAS e AFlow (ICLR 2025) buscam desenhos de agente escritos em código. Preprints de 2026, como o Meta-Harness, buscam o harness inteiro.

Nosso exemplo, um modelo de 4B a 8B num notebook de 16 GB:
- Nos testes em que ajustamos, o harness levou o llama3.1:8b de 3/30 para 20/30.
- No mesmo harness, o qwen3.5:4b, com cerca de metade dos parâmetros, passou em 71% das execuções dos testes de dados, contra 48%. Nos testes novos, nunca ajustados, passou em 11/21 contra 2/28.
- Mas acertou três vezes em três em só 52% dos testes (pass^3).
- E uma auditoria do nosso próprio avaliador mudou 18 veredictos. Um otimizador apontado para esse avaliador teria aprendido os 18.

O número é o número. Conte duas vezes.

Fontes no primeiro comentário.

---

## First comment (sources, same for both versions)

PAL (ICML 2023) arxiv.org/abs/2211.10435
Program of Thoughts (TMLR 2023) arxiv.org/abs/2211.12588
SWE-agent (NeurIPS 2024) arxiv.org/abs/2405.15793
LLMs Cannot Self-Correct Reasoning Yet (ICLR 2024) arxiv.org/abs/2310.01798
CRITIC (ICLR 2024) arxiv.org/abs/2305.11738
Grammar-Constrained Decoding (EMNLP 2023) arxiv.org/abs/2305.13971
Let Me Speak Freely? (EMNLP 2024 Industry) arxiv.org/abs/2408.02442
Agentless (FSE 2025) arxiv.org/abs/2407.01489
τ-bench (ICLR 2025) arxiv.org/abs/2406.12045
AI Agents That Matter (TMLR 2025) arxiv.org/abs/2407.01502
ADAS (ICLR 2025) arxiv.org/abs/2408.08435
AFlow (ICLR 2025) arxiv.org/abs/2410.10762
Meta-Harness (preprint, 2026) arxiv.org/abs/2603.28052

---

## Checks before posting

- **Our numbers** (ledger M2–M4 and H17):

  | Claim | Value |
  |---|---|
  | data drills, harness v0.7.2 | llama3.1:8b 40/84 = 48%; qwen3.5:4b 45/63 = 71% |
  | fresh drills z1–z7 | qwen3.5:4b 11/21; llama3.1:8b 2/28 |
  | tuned drills r, x, c (llama3.1:8b) | R0 3/30 → R3 20/30 |
  | pass^3, qwen3.5:4b | 11 of 21 drills passed in all three runs |
  | grader audit | 17 false failures + 1 false pass |

- **Paper claims:** each comes from the paper's own abstract. The venues were checked in DBLP (via Semantic Scholar), OpenReview, the ACL Anthology and the ICLR proceedings. Meta-Harness is labeled as a preprint.
- **Privacy:** the draft contains no names, company, email or file paths. The model names are public.
- **Lengths** (16 Dec 2026): English 2,126 characters, Portuguese 2,263, first comment 692. LinkedIn allows 3,000 per post and 1,250 per comment.
