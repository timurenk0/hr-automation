# Self-hosted language model

The evaluation runs on an open-source model on our own servers, not on an outside AI service.
This is a requirement: it is what lets us say nobody outside our software reads a CV.

Status: `Planned`. The code calls OpenAI today, on `feat/ai-integration-refinement`.

## Where it fits in the code

`AIProvider` in `backend/ai/provider.py` is one method: instructions, input text and an
output structure go in; a validated object comes out. `OpenAIProvider` in
`backend/ai/adapters/` is its only implementation. A second one beside it leaves the context,
the scoring and the checks untouched.

## Why

- **Nobody else's staff can read a CV.** We promise ours cannot
  ([what-our-staff-can-see.md](../security-and-privacy/what-our-staff-can-see.md)); the
  promise is empty if the text is then sent to another company.
- **No bill per evaluation,** and no dependence on a provider's prices or terms.

## What "self-hosted" means

| Where | Runs on | For |
|---|---|---|
| Development | The developer's machine: Ollama, LM Studio or llama.cpp, each serving a model over HTTP and able to hold its output to a JSON structure | Building and trying |
| The service | A machine of ours with a GPU, in the EU | Customers |

A laptop serves one person. The service's machine is paid for every month whether or not
anyone uploads, and that cost goes into the plans
([plans-usage-and-invoicing.md](../internal-operations-console/plans-usage-and-invoicing.md)).

## What makes it hard

- **A structure fixes the shape, not the content.** An evaluation is thrown away when one
  quote is not in the source word for word
  ([scoring-and-evidence-checks.md](scoring-and-evidence-checks.md)). Smaller models
  paraphrase far more often than a large hosted one.
- **The input is long.** A CV with a LinkedIn profile and two repositories is about 50,000
  characters before the criteria and instructions. The model's context has to be set for that;
  Ollama's default is much smaller and cuts the input off without saying so.
- **Memory.** A 16 GB machine holds a model of roughly 7 to 9 billion parameters with room
  for that input. Larger models need more.
- **Time.** Tens of seconds to minutes per applicant. This is why applicants are processed in
  the background and a card shows its state.
- **Languages.** German CVs and job descriptions have to be judged as well as English ones,
  and a German quote found as exactly.

## First, a test

Before any adapter is written: one model, the real instructions, a real context from a CV we
wrote, the real structure, twenty runs. Count how many pass the checks. Then the same in
German. That number decides what comes next: the adapter, a shorter input, or looser checks.

## Rules

- **No customer content reaches an outside AI service.** Not for evaluation, not for
  drafting criteria, not for testing.
- **We test and tune on CVs we wrote.** A customer's applicants are never test data.
- **Changing the model is a new version.** Evaluations already record which model made them;
  older ones are not silently replaced.
- **The model server is reachable only from our backend.**

## Undecided

- **Which model, on what hardware,** and what that costs per applicant.
- **What a failed check does** ([scoring-and-evidence-checks.md](scoring-and-evidence-checks.md)).
- **Shortening the input:** which parts of a profile the model really needs.
- **One model for drafting criteria and for assessing,** or two.

## Not now

Training or fine-tuning a model of our own. A different model per customer. Letting a
customer choose an outside AI service instead.
