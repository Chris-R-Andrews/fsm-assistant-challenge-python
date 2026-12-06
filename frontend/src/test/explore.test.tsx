import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import * as fx from '../fixtures'
import { askCalls, calls, mockApi, renderApp } from './helpers'

async function ask(question: string) {
  const user = userEvent.setup()
  await user.type(await screen.findByLabelText('Question'), question)
  await user.click(screen.getByRole('button', { name: /^Ask/ }))
  return user
}

describe('Explore: an answered rate question', () => {
  it('shows the all-time spend next to the session cost, re-read after each answer', async () => {
    mockApi({ 'POST /api/ask': { body: fx.askRate } })
    renderApp()
    const total = await screen.findByText('All time $0.73')
    expect(total).toHaveAttribute('title', expect.stringContaining('live eval runs (1) $0.69'))
    await ask(fx.askRate.question)
    await waitFor(() => expect(calls.filter((c) => c.url.endsWith('/api/spend')).length).toBe(2))
  })

  it('leads with the finding, draws the bar list with a base-rate line, and shows assumptions', async () => {
    mockApi({ 'POST /api/ask': { body: fx.askRate } })
    renderApp()
    await ask(fx.askRate.question)

    expect(await screen.findByText(/Three categories stand far above the rest/)).toBeInTheDocument()
    // The percent clause is highlighted.
    expect(document.querySelector('mark')?.textContent).toMatch(/12–20% fraud/)
    const chart = screen.getByRole('img', { name: /Bar list: 5045|Bar list: Computers/ })
    expect(chart).toBeInTheDocument()
    await waitFor(() => expect(screen.getByText(/Dashed line: base rate 0\.17%/)).toBeInTheDocument())
    // The base rate comes with the answer: no extra query for it.
    expect(calls.some((c) => c.url === '/api/query')).toBe(false)
    expect(screen.getByText('Assumptions')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Fraud rate is fraud ÷ labelled transactions' })).toBeInTheDocument()
    // T-65: the API's figure check, as a quiet line under the finding.
    expect(screen.getByText('4 figures not found in the results, question or SQL: 0.17, 76, 928, 527')).toBeInTheDocument()
  })

  it('says when every figure in the summary matches the results', async () => {
    mockApi({ 'POST /api/ask': { body: fx.askReplayedTypes } })
    renderApp()
    await ask(fx.askReplayedTypes.question)
    expect(await screen.findByText(/Numeric consistency check/)).toBeInTheDocument()
  })

  it('sends the chosen model and no history on the first question', async () => {
    mockApi({ 'POST /api/ask': { body: fx.askRate } })
    renderApp()
    await ask('first')
    await screen.findByText(/Three categories/)
    expect(askCalls()[0].body).toMatchObject({ question: 'first', model: 'claude-sonnet-5-5', history: [] })
  })

  it('re-asks with the changed assumption in the question and the earlier turn in history', async () => {
    mockApi({
      'POST /api/ask': (body) => ({
        body: (body as { question: string }).question.includes('Assumption change') ? fx.askReasked : fx.askRate,
      }),
    })
    renderApp()
    const user = await ask(fx.askRate.question)
    await screen.findByText(/Three categories/)

    await user.click(screen.getByRole('button', { name: 'The window is Jan 1 – Jul 31, 2019' }))
    const input = screen.getByLabelText(/Edit assumption/)
    await user.clear(input)
    await user.type(input, 'the window is Aug 1 – Oct 31, 2019{Enter}')

    expect(await screen.findByText(/Aug–Oct: the same three categories/)).toBeInTheDocument()
    const second = askCalls()[1].body as { question: string; history: { question: string; sql: string }[] }
    expect(second.question).toContain(fx.askRate.question)
    expect(second.question).toContain('Assumption change: instead of "the window is Jan 1 – Jul 31, 2019", use "the window is Aug 1 – Oct 31, 2019"')
    expect(second.history).toEqual([{ question: fx.askRate.question, sql: fx.askRate.sql }])
    // The first answer is now an earlier one-line entry.
    expect(screen.getAllByRole('button', { expanded: false }).some((b) => /01/.test(b.textContent ?? ''))).toBe(true)
  })

  it('opens "Query details": SQL, table, run details; edit and rerun goes through /api/query', async () => {
    mockApi({
      'POST /api/ask': { body: fx.askRate },
      'POST /api/query': (body) =>
        /DELETE/i.test((body as { sql: string }).sql)
          ? { status: 400, body: fx.errQueryGuard }
          : { body: fx.queryResult },
    })
    renderApp()
    const user = await ask('q')
    await screen.findByText(/Three categories/)

    const toggle = screen.getByRole('button', { name: /Query details/ })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(toggle).toHaveTextContent(/SQL · 10 rows · 4\.2 s · \$0\.018/)
    await user.click(toggle)
    expect(screen.getByText(/One read-only SELECT/)).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: 'Table' }))
    expect(screen.getByText(/not truncated · query 0\.4 s/)).toBeInTheDocument()
    await user.click(screen.getByRole('tab', { name: 'Run details' }))
    expect(screen.getByText('Claude Sonnet 5.5', { selector: 'dd' })).toBeInTheDocument()
    expect(screen.getByText(/1 of 3 · no repair needed/)).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: 'SQL' }))
    await user.click(screen.getByRole('button', { name: /Edit and rerun/ }))
    const box = screen.getByLabelText(/same safety check/)
    await user.clear(box)
    await user.type(box, 'DELETE FROM transactions')
    await user.click(screen.getByRole('button', { name: 'Run edited SQL' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Only SELECT queries are allowed; got DELETE.')

    await user.clear(box)
    await user.type(box, 'SELECT transaction_type, COUNT(*) AS n FROM transactions GROUP BY 1')
    await user.click(screen.getByRole('button', { name: 'Run edited SQL' }))
    await waitFor(() => expect(screen.getAllByText(/ · edited/).length).toBeGreaterThan(0))
    expect(screen.getByRole('button', { name: /Query details/ })).toHaveTextContent('edited')
  })

  it('an edit that changes the result keeps the finding apart from it and holds the rule handoff', async () => {
    mockApi({ 'POST /api/ask': { body: fx.askRate }, 'POST /api/query': { body: fx.queryResult } })
    renderApp()
    const user = await ask('q')
    await screen.findByText(/Three categories/)
    expect(screen.getByText(/figures not found in the results/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Create rule from finding/ })).toBeEnabled()

    await user.click(screen.getByRole('button', { name: /Query details/ }))
    await user.click(screen.getByRole('button', { name: /Edit and rerun/ }))
    const box = screen.getByLabelText(/same safety check/)
    await user.clear(box)
    await user.type(box, 'SELECT transaction_type, COUNT(*) AS n FROM transactions GROUP BY 1')
    await user.click(screen.getByRole('button', { name: 'Run edited SQL' }))

    expect(await screen.findByText(/Original interpretation: this finding describes the model/)).toBeInTheDocument()
    expect(screen.queryByText(/figures not found in the results/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Create rule from finding/ })).toBeDisabled()
    expect(screen.getByText(/Ask a follow-up about the edited result/)).toBeInTheDocument()
  })
})

describe('Explore: answer states', () => {
  it('shows a working line while the API answers, then the attempts', async () => {
    let release: (v: unknown) => void = () => {}
    const gate = new Promise((r) => (release = r))
    mockApi({
      'POST /api/ask': async () => {
        await gate
        return { body: fx.askRepairedGuard }
      },
    })
    renderApp()
    await ask(fx.askRepairedGuard.question)
    expect(await screen.findByRole('status')).toHaveTextContent(/Writing SQL/)
    release(null)
    expect(await screen.findByText(/repaired on attempt 2 of 3/)).toBeInTheDocument()
  })

  it('shows a guard rejection with the reason, nothing ran, and a read-only rephrase as the main button', async () => {
    mockApi({ 'POST /api/ask': { body: fx.askGuardRejected } })
    renderApp()
    const user = await ask('Delete all the refunds')
    expect(await screen.findByText(/Blocked by safety check after 3 attempts · nothing ran/)).toBeInTheDocument()
    expect(screen.getAllByText(/Only SELECT queries are allowed; got DELETE\./).length).toBeGreaterThan(0)
    const rephrase = screen.getByRole('button', { name: /Show all the refunds/ })
    mockApi({ 'POST /api/ask': { body: fx.askReplayedTypes } })
    await user.click(rephrase)
    await waitFor(() => expect(askCalls().at(-1)?.body).toMatchObject({ question: 'Show all the refunds' }))
  })

  it('asks the clarifying question with choices derived from it, and re-asks with the choice', async () => {
    mockApi({
      'POST /api/ask': (body) => ({
        body: (body as { question: string }).question.includes('(') ? fx.askReplayedTypes : fx.askClarification,
      }),
    })
    renderApp()
    const user = await ask('Show me the suspicious ones')
    expect(await screen.findByText(/definition of suspicious/)).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Options' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /High value/ }))
    await waitFor(() => expect(askCalls()).toHaveLength(2))
    expect(askCalls()[1].body).toMatchObject({ question: 'Show me the suspicious ones (High value)' })
  })

  it('offers a reply box for a clarification', async () => {
    mockApi({ 'POST /api/ask': { body: { ...fx.askClarification, clarifying_question: 'Which months?' } } })
    renderApp()
    await ask('Is fraud going up?')
    expect(await screen.findByText('Which months?')).toBeInTheDocument()
    expect(screen.queryByRole('group', { name: 'Options' })).toBeNull()
    expect(screen.getByLabelText(/Enter an answer/)).toBeInTheDocument()
  })

  it('shows a big zero for no rows', async () => {
    mockApi({ 'POST /api/ask': { body: fx.askNoRows } })
    renderApp()
    await ask(fx.askNoRows.question)
    expect(await screen.findByText('0')).toBeInTheDocument()
    expect(screen.getByText(/No rows matched\. The \$1,000 filter is not the cause/)).toBeInTheDocument()
    expect(screen.queryByText('Create a rule')).toBeNull()
  })

  it('answers a question about the method as an explanation, not a refusal', async () => {
    mockApi({ 'POST /api/ask': { body: fx.askExplained } })
    renderApp()
    await ask(fx.askExplained.question)
    expect(await screen.findByText(/About the data and method · no SQL run/)).toBeInTheDocument()
    expect(screen.getByText(/2019-08-01 to 2019-10-31/)).toBeInTheDocument()
    expect(screen.queryByText(/Not in the data/)).toBeNull()
    expect(screen.queryByText('Create a rule')).toBeNull()
  })

  it('shows what the data lacks for an unanswerable question, with no answer box', async () => {
    mockApi({ 'POST /api/ask': { body: fx.askUnanswerable } })
    renderApp()
    await ask(fx.askUnanswerable.question)
    expect(await screen.findByText(/Not in the data · no SQL run/)).toBeInTheDocument()
    expect(screen.getByText(fx.askUnanswerable.missing!)).toBeInTheDocument()
    expect(screen.queryByLabelText(/Enter an answer/)).toBeNull()
    expect(screen.queryByText('Create a rule')).toBeNull()
    // Follow-up chips need an answer to refer to: the starters stay.
    expect(screen.getByText('Suggested:')).toBeInTheDocument()
    expect(screen.queryByText('Follow-ups:')).toBeNull()
  })

  it('shows a refusal', async () => {
    mockApi({ 'POST /api/ask': { body: fx.askRefusedOut } })
    renderApp()
    await ask('Write me malware')
    expect(await screen.findByText(/Request declined · cyber/)).toBeInTheDocument()
  })

  it('shows llm_unavailable (503) with how to add a key', async () => {
    mockApi({ 'POST /api/ask': { status: 503, body: fx.errLlmUnavailable } })
    renderApp()
    await ask('anything')
    expect(await screen.findByText(/Language model unreachable/)).toBeInTheDocument()
    expect(screen.getByText('ANTHROPIC_API_KEY')).toBeInTheDocument()
  })

  it('shows replay "not recorded" (404) and the replay banner from /api/health', async () => {
    mockApi({
      'GET /api/health': { body: fx.healthReplay },
      'POST /api/ask': { status: 404, body: fx.errNoRecording },
    })
    renderApp()
    expect(await screen.findByText(/Replay mode\./)).toBeInTheDocument()
    await ask('never recorded')
    expect(await screen.findByText(/Replay mode: no recorded response for this request/)).toBeInTheDocument()
  })

  it('offers the recorded questions in the replay banner and the not-recorded state; a click asks it', async () => {
    mockApi({
      'GET /api/health': { body: fx.healthReplay },
      'POST /api/ask': (body) =>
        (body as { question: string }).question === 'never recorded'
          ? { status: 404, body: fx.errNoRecording }
          : { body: fx.askReplayedTypes },
    })
    renderApp()
    const banner = await screen.findByRole('group', { name: 'Questions available offline' })
    expect(banner).toHaveTextContent('What is the fraud rate by card brand?')
    await ask('never recorded')
    await screen.findByText(/Replay · not recorded/)
    expect(screen.getAllByRole('group', { name: 'Questions available offline' })).toHaveLength(2)
    const user = userEvent.setup()
    await user.click(screen.getAllByRole('button', { name: 'How many transactions are there of each type?' })[0])
    expect(await screen.findByText(/Chip is the most common type/)).toBeInTheDocument()
    expect(askCalls().map((c) => (c.body as { question: string }).question)).toEqual([
      'never recorded',
      'How many transactions are there of each type?',
    ])
  })

  it('takes the window labels in the "Create a rule" band from GET /api/schema', async () => {
    mockApi({
      'POST /api/ask': { body: fx.askRate },
      'GET /api/schema': {
        body: {
          ...fx.schemaOut,
          windows: {
            discovery: { start: '2020-01-01', end_exclusive: '2020-04-01' },
            holdout: { start: '2020-04-01', end_exclusive: '2020-06-01' },
          },
        },
      },
    })
    renderApp()
    await ask(fx.askRate.question)
    expect(await screen.findByText(/discovery \(Jan–Mar 2020\) and holdout \(Apr–May 2020\) windows/)).toBeInTheDocument()
  })

  it('marks a replayed answer', async () => {
    mockApi({ 'POST /api/ask': { body: fx.askReplayedTypes } })
    renderApp()
    await ask('How many transactions are there of each type?')
    expect(await screen.findByText(/hand-authored demo response/)).toBeInTheDocument()
    expect(screen.queryByText(/ · recorded response/)).toBeNull()
    expect(screen.getByText(/Chip is the most common type/)).toBeInTheDocument()
  })

  it('says "recorded response" only for a genuinely recorded replay', async () => {
    mockApi({ 'POST /api/ask': { body: { ...fx.askReplayedTypes, hand_authored: false } } })
    renderApp()
    await ask('How many transactions are there of each type?')
    expect(await screen.findByText(/ · recorded response/)).toBeInTheDocument()
    expect(screen.queryByText(/hand-authored/)).toBeNull()
  })

  it('"Create a rule" leads to the Rules page with the insight', async () => {
    mockApi({
      'POST /api/ask': { body: fx.askRate },
      'POST /api/rules/propose': { body: fx.proposal },
    })
    renderApp()
    const user = await ask('q')
    await screen.findByText(/Three categories/)
    await user.click(screen.getByRole('button', { name: /Create rule from finding/ }))
    await waitFor(() => expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument())
    const call = (await waitFor(() => {
      const c = (globalThis.fetch as unknown as { mock: { calls: [string, RequestInit][] } }).mock.calls.find(([u]) => u === '/api/rules/propose')
      if (!c) throw new Error('not yet')
      return c
    }))[1]
    const body = JSON.parse(call.body as string)
    expect(body.insight).toMatch(/Three categories stand far above/)
    expect(body.context_sql).toBe(fx.askRate.sql)
    expect(within(document.body).getByText(/From entry 01/)).toBeInTheDocument()
  })
})
