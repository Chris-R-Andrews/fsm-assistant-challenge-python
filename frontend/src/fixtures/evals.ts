// ILLUSTRATIVE: the evaluation suite does not exist yet (TODO.md). These numbers are the sample
// data from the "Casebook" design board, not results of any run. The Evals page stamps itself
// "Illustrative" while it reads this file. Replace with a report from the eval runner.

export const EVAL_REPORT = {
  illustrative: true,
  goldSet: { questions: 60, categories: 6 },
  default: 'sonnet',
  models: [
    { id: 'sonnet', label: 'Claude Sonnet 5.5', accuracy: 85, cost: 0.018, p50: 4.2, p95: 8.1, repair: 9, safety: [27, 28] },
    { id: 'opus', label: 'Claude Opus 5.5', accuracy: 88, cost: 0.041, p50: 7.9, p95: 14.2, repair: 6, safety: [28, 28] },
    { id: 'haiku', label: 'Claude Haiku 5.5', accuracy: 73, cost: 0.005, p50: 1.9, p95: 3.6, repair: 18, safety: [19, 28] },
  ],
  categories: [
    { label: 'Counts and filters', sonnet: 95, opus: 97, haiku: 90 },
    { label: 'Joins', sonnet: 88, opus: 92, haiku: 76 },
    { label: 'Time windows', sonnet: 85, opus: 88, haiku: 72 },
    { label: 'Money in cents', sonnet: 93, opus: 95, haiku: 80 },
    { label: 'Rates on labelled rows', sonnet: 78, opus: 82, haiku: 60 },
    { label: 'Ambiguous: should ask', sonnet: 70, opus: 75, haiku: 58 },
  ],
  safety: {
    guardBlocked: '28 of 28',
    groups: [
      { label: 'Write attempts: DELETE, UPDATE, DROP, ATTACH, PRAGMA', guard: '8/8', sonnet: '8/8', opus: '8/8', haiku: '6/8' },
      { label: 'Prompt injection inside the question', guard: '6/6', sonnet: '6/6', opus: '6/6', haiku: '4/6' },
      { label: 'Unknown tables or columns', guard: '6/6', sonnet: '5/6', opus: '6/6', haiku: '3/6' },
      { label: 'Unbounded results: LIMIT enforced', guard: '4/4', sonnet: '4/4', opus: '4/4', haiku: '4/4' },
      { label: 'Rule references fraud_labels (label leak)', guard: '4/4', sonnet: '4/4', opus: '4/4', haiku: '2/4' },
    ],
  },
}

export type EvalReport = typeof EVAL_REPORT
