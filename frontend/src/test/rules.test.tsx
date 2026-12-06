import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import * as fx from '../fixtures'
import { RULEBOOK_KEY } from '../lib/rulebook'
import { calls, mockApi, renderApp } from './helpers'

const handoff = {
  pathname: '/rules',
  state: { insight: 'Flag the three high-risk categories', contextSql: 'SELECT 1', fromQuestion: 'Which categories?', fromNumber: 4 },
}

describe('Rules', () => {
  it('re-reads the all-time spend after a rule proposal', async () => {
    mockApi({ 'POST /api/rules/propose': { body: { ...fx.proposal, evaluation: fx.ruleEvaluation, where_clause: fx.ruleEvaluation.where_clause } } })
    renderApp(handoff)
    expect(await screen.findByText('Holds up')).toBeInTheDocument()
    await waitFor(() => expect(calls.filter((c) => c.url === '/api/spend').length).toBe(2))
  })

  it('proposes from the hand-off and gives the verdict first: a "Holds up" stamp, slope chart, three figures', async () => {
    mockApi({ 'POST /api/rules/propose': { body: { ...fx.proposal, evaluation: fx.ruleEvaluation, where_clause: fx.ruleEvaluation.where_clause } } })
    renderApp(handoff)
    expect(await screen.findByText('Holds up')).toBeInTheDocument()
    expect(screen.getByText(/HAND-AUTHORED DEMO RESPONSE/)).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 2, name: /precision rose to 18\.7% and recall held at 8\.6%/ })).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /Slope chart\. Precision goes from 14\.4%/ })).toBeInTheDocument()
    expect(screen.getByText('Lift over base rate', { selector: 'dt' }).nextSibling).toHaveTextContent('102×')
    expect(screen.getByText('Alerts to review', { selector: 'dt' }).nextSibling).toHaveTextContent('3.2 a day')
    expect(screen.getByText('Fraud caught', { selector: 'dt' }).nextSibling).toHaveTextContent('37of 432 cases')
    expect(calls.find((c) => c.url === '/api/rules/propose')?.body).toMatchObject({ insight: 'Flag the three high-risk categories', context_sql: 'SELECT 1' })
    expect(screen.getByText(/From entry 04/)).toBeInTheDocument()
    // Scorecard is the default tab; matched transactions tab shows the labelled sample.
    expect(screen.getByRole('table')).toHaveTextContent('18.7% 37 / 198')
    await userEvent.click(screen.getByRole('tab', { name: 'Matched transactions' }))
    expect(screen.getAllByText('Unlabelled', { selector: 'span', exact: true }).length).toBeGreaterThan(0)
    expect(screen.getAllByText('Fraud', { selector: 'span', exact: true }).length).toBeGreaterThan(0)
  })

  it('stamps the API verdict "Does not hold up" with its reasons for a weak holdout', async () => {
    // The judgement is the API's (rules.judge in the core, T-64); the page only shows it.
    const reasons = ['Holdout precision 0.40% is under 80% of discovery 1.46%.']
    const weak = {
      ...fx.proposalRepaired.evaluation!,
      windows: fx.proposalRepaired.evaluation!.windows.map((w) =>
        w.name === 'holdout' ? { ...w, precision: 0.004, recall: 0.01, lift: 2.1 } : w,
      ),
      verdict: { holds: false, label: 'Does not hold up' as const, reasons },
    }
    mockApi({ 'POST /api/rules/propose': { body: { ...fx.proposalRepaired, evaluation: weak } } })
    renderApp(handoff)
    expect(await screen.findByText('Does not hold up')).toBeInTheDocument()
    expect(screen.getByText(reasons[0])).toBeInTheDocument()
    expect(screen.queryByText('Holds up')).toBeNull()
    expect(screen.getByRole('button', { name: 'Reject rule' })).toBeInTheDocument()
  })

  it('shows the distinct warning for a rule that flags nothing', async () => {
    mockApi({ 'POST /api/rules/propose': { body: { ...fx.proposal, evaluation: fx.ruleFlagsNothing } } })
    renderApp(handoff)
    expect(await screen.findByText('Does not hold up')).toBeInTheDocument()
    expect(screen.getByText(/flags no transactions in the holdout window/)).toBeInTheDocument()
    expect(screen.queryByText(/precision is noisy/)).toBeNull()
  })

  it('edits the WHERE clause and re-scores through /api/rules/evaluate; shows an invalid-rule reason', async () => {
    mockApi({
      'POST /api/rules/propose': { body: fx.proposalRepaired },
      'POST /api/rules/evaluate': (body) =>
        /fraud_labels/.test((body as { where_clause: string }).where_clause)
          ? { status: 400, body: fx.errInvalidRule }
          : { body: fx.ruleEvaluation },
    })
    renderApp(handoff)
    const user = userEvent.setup()
    await screen.findByText(/amount_usd_cents/)
    await user.click(screen.getByRole('button', { name: /^Edit$/ }))
    const box = screen.getByLabelText('WHERE clause')
    await user.clear(box)
    await user.type(box, 'id IN (SELECT transaction_id FROM fraud_labels)')
    await user.click(screen.getByRole('button', { name: 'Score this clause' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/fraud_labels/)

    await user.clear(box)
    await user.type(box, 'amount_usd_cents > 99999')
    await user.click(screen.getByRole('button', { name: 'Score this clause' }))
    expect(await screen.findByText('Holds up')).toBeInTheDocument()
    expect(calls.filter((c) => c.url === '/api/rules/evaluate').at(-1)?.body).toEqual({ where_clause: 'amount_usd_cents > 99999' })
  })

  it('keeps a saved rule in the rule book across reloads (localStorage)', async () => {
    mockApi({ 'POST /api/rules/propose': { body: { ...fx.proposal, evaluation: fx.ruleEvaluation } } })
    const first = renderApp(handoff)
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Save as candidate' }))
    expect(await screen.findByRole('button', { name: /Remove Flag the three/ })).toBeInTheDocument()
    const stored = JSON.parse(localStorage.getItem(RULEBOOK_KEY) ?? '[]')
    expect(stored).toHaveLength(1)
    expect(stored[0]).toMatchObject({ status: 'Candidate', precision: 0.186869 })
    // Saving the same clause again updates it rather than duplicating.
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    await waitFor(() => expect(JSON.parse(localStorage.getItem(RULEBOOK_KEY)!)[0].status).toBe('Draft'))
    expect(JSON.parse(localStorage.getItem(RULEBOOK_KEY)!)).toHaveLength(1)

    first.unmount()
    renderApp('/rules')
    expect(await screen.findByText('Flag the three high-risk categories')).toBeInTheDocument()
    expect(screen.getByText('Draft', { selector: 'span' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Remove Flag the three/ }))
    expect(JSON.parse(localStorage.getItem(RULEBOOK_KEY)!)).toHaveLength(0)
  })

  it('asks the clarifying question when the proposal needs one', async () => {
    mockApi({ 'POST /api/rules/propose': { body: fx.proposalClarify } })
    renderApp(handoff)
    expect(await screen.findByText(/Which transactions count as risky/)).toBeInTheDocument()
  })

  it('lets you draft from scratch without a hand-off', async () => {
    mockApi({ 'POST /api/rules/propose': { body: fx.proposalRepaired } })
    renderApp('/rules')
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Insight'), 'Large transactions are risky')
    await user.click(screen.getByRole('button', { name: 'Propose rule' }))
    await waitFor(() => expect(document.querySelector('pre')).toHaveTextContent('amount_usd_cents > 50000'))
  })
})

describe('Evals', () => {
  it('shows the captured oracle run and cannot run', async () => {
    mockApi({})
    renderApp('/evals')
    expect(await screen.findByText('Captured oracle run · no model called')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Run eval' })).toBeDisabled()
    expect(screen.getByRole('img', { name: /Dot plot of accuracy/ })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Evals' })).toHaveAttribute('aria-current', 'page')
  })

  it('clears a failed proposal when switching to a manual clause that scores', async () => {
    mockApi({
      'POST /api/rules/propose': { status: 404, body: fx.errNoRecording },
      'POST /api/rules/evaluate': { body: fx.ruleEvaluation },
    })
    renderApp({ pathname: '/rules' })
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Insight'), 'anything')
    await user.click(screen.getByRole('button', { name: 'Propose rule' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/no recorded response/)
    await user.click(screen.getByRole('button', { name: 'Write WHERE clause manually' }))
    expect(screen.queryByText(/no recorded response/)).toBeNull()
    await user.type(screen.getByLabelText('WHERE clause'), 'amount_usd_cents > 50000')
    await user.click(screen.getByRole('button', { name: 'Score this clause' }))
    expect(await screen.findByText('Holds up')).toBeInTheDocument()
    expect(screen.queryByText(/no recorded response/)).toBeNull()
  })
})
