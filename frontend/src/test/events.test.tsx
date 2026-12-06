import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it } from 'vitest'
import * as fx from '../fixtures'
import { calls, mockApi, renderApp } from './helpers'

const handoff = {
  pathname: '/rules',
  state: { insight: 'Flag the three high-risk categories', contextSql: 'SELECT 1', fromQuestion: 'Which categories?', fromNumber: 4 },
}

beforeEach(() => sessionStorage.clear())

describe('usage events', () => {
  it('sends one session id (X-FSM-Session) on every request, kept for the browser session', async () => {
    mockApi({ 'POST /api/ask': { body: fx.askRate } })
    renderApp()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Question'), 'q')
    await user.click(screen.getByRole('button', { name: /^Ask/ }))
    await screen.findByText(/Three categories/)
    const ids = new Set(calls.map((c) => c.headers['X-FSM-Session']))
    expect(ids.size).toBe(1)
    const [id] = [...ids]
    expect(id).toMatch(/^[0-9a-f-]{36}$/)
    expect(sessionStorage.getItem('fsm.session.v1')).toBe(id)
  })

  it('sends the answer SQL with an edited rerun so the edit can be counted', async () => {
    mockApi({ 'POST /api/ask': { body: fx.askRate } })
    renderApp()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Question'), 'q')
    await user.click(screen.getByRole('button', { name: /^Ask/ }))
    await screen.findByText(/Three categories/)
    await user.click(screen.getByRole('button', { name: /Query details/ }))
    await user.click(screen.getByRole('button', { name: /Edit and rerun/ }))
    const box = screen.getByLabelText(/same safety check/)
    await user.clear(box)
    await user.type(box, 'SELECT 1')
    await user.click(screen.getByRole('button', { name: 'Run edited SQL' }))
    await waitFor(() => expect(calls.some((c) => c.url === '/api/query')).toBe(true))
    expect(calls.find((c) => c.url === '/api/query')?.body).toEqual({ sql: 'SELECT 1', from_sql: fx.askRate.sql })
  })

  it('posts a rule_saved event when a new rule is saved (once per rule, not for rejects)', async () => {
    mockApi({ 'POST /api/rules/propose': { body: { ...fx.proposal, evaluation: fx.ruleEvaluation } } })
    renderApp(handoff)
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Save as candidate' }))
    await waitFor(() => expect(calls.filter((c) => c.url === '/api/events')).toHaveLength(1))
    const ev = calls.find((c) => c.url === '/api/events')
    expect(ev?.body).toMatchObject({ type: 'rule_saved', status: 'Candidate', precision: 0.186869 })
    expect(ev?.headers['X-FSM-Session']).toBeTruthy()
    // Saving the same clause again (now a draft) updates the rule book but is not a new save.
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    await waitFor(() => expect(JSON.parse(localStorage.getItem('fsm.rulebook.v1')!)[0].status).toBe('Draft'))
    expect(calls.filter((c) => c.url === '/api/events')).toHaveLength(1)
  })
})
