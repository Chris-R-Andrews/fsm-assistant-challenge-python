import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import * as fx from '../fixtures'
import { savedInvestigation, seedInvestigations } from '../fixtures/investigations'
import {
  blankInvestigation,
  findReusable,
  INVESTIGATIONS_KEY,
  loadStore,
  normQuestion,
  saveStore,
  SAVED_ROW_CAP,
  suggest,
  titleFrom,
} from '../lib/investigations'
import { RULEBOOK_KEY } from '../lib/rulebook'
import { askCalls, calls, mockApi, renderApp } from './helpers'

const Q1 = 'What is the fraud rate by card brand?'
const Q2 = 'Break down by month'
const turn1 = [{ question: Q1, sql: fx.askRate.sql }]
const stored = () => JSON.parse(localStorage.getItem(INVESTIGATIONS_KEY) ?? 'null')
const queryCalls = () => calls.filter((c) => c.url === '/api/query')

async function ask(question: string) {
  const user = userEvent.setup()
  await user.type(await screen.findByLabelText('Question'), question)
  await user.click(screen.getByRole('button', { name: 'Ask' }))
  return user
}

describe('investigation store', () => {
  it('round-trips, caps saved rows at 200 and keeps the true row count', () => {
    const rows = Array.from({ length: 450 }, (_, i) => [i, 'x'] as [number, string])
    const inv = savedInvestigation('i1', [{ question: Q1, result: { rows, row_count: 450 } }])
    expect(saveStore([inv], 'i1')).toBe(true)
    const back = loadStore()
    expect(back.currentId).toBe('i1')
    const r = back.investigations[0].entries[0].result!
    expect(r.rows).toHaveLength(SAVED_ROW_CAP)
    expect(r.row_count).toBe(450)
    expect(inv.entries[0].result!.rows).toHaveLength(450) // the in-memory copy is untouched
  })

  it('survives a refused write (quota, blocked storage)', () => {
    const inv = savedInvestigation('i1', [{ question: Q1 }])
    const set = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    expect(saveStore([inv], 'i1')).toBe(false)
    set.mockRestore()
    expect(loadStore().investigations).toEqual([])
  })

  it('keeps working in memory when storage refuses writes', async () => {
    mockApi({ 'POST /api/ask': { body: fx.askRate } })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    renderApp()
    await ask(Q1)
    expect(await screen.findByText(/Three categories stand far above the rest/)).toBeInTheDocument()
    vi.restoreAllMocks()
  })

  it('never saves an investigation with no question', () => {
    saveStore([blankInvestigation()], 'x')
    expect(stored().investigations).toEqual([])
  })

  it('titles with the first question, cut at a word near 60 characters', () => {
    expect(titleFrom('  short   question ')).toBe('short question')
    const t = titleFrom('Which merchant categories had the highest fraud rate in January to July 2019 by card brand?')
    expect(t.length).toBeLessThanOrEqual(60)
    expect(t.endsWith('…')).toBe(true)
  })

  it('normalises questions and only reuses on the same question, model and history', () => {
    expect(normQuestion('  What  is THE rate? ')).toBe('what is the rate')
    const a = savedInvestigation('i1', [{ question: Q1 }, { question: Q2, history: turn1 }])
    expect(findReusable('what is the fraud rate by card brand', 'claude-sonnet-5-5', [], [a])).not.toBeNull()
    expect(findReusable(Q1, 'claude-opus-5-5', [], [a])).toBeNull()
    expect(findReusable(Q2, 'claude-sonnet-5-5', [], [a])).toBeNull() // different history
    expect(findReusable(Q2, 'claude-sonnet-5-5', turn1, [a])).not.toBeNull()
    const refused = savedInvestigation('i2', [{ question: 'Anything', result: { status: 'refused' } }])
    expect(findReusable('Anything', 'claude-sonnet-5-5', [], [refused])).toBeNull()
    expect(suggest('any', 'claude-sonnet-5-5', [], [refused])).toHaveLength(1) // still offered, to fill the input
    expect(suggest('fr', 'claude-sonnet-5-5', [], [a])).toEqual([]) // under 3 characters
  })
})

describe('Explore: saving and switching investigations', () => {
  it('saves after each answer and reopens it after a reload without calling the model', async () => {
    mockApi({ 'POST /api/ask': { body: fx.askRate } })
    const first = renderApp()
    expect(screen.getByRole('heading', { level: 1, name: 'New investigation' })).toBeInTheDocument()
    await ask(Q1)
    await screen.findByText(/Three categories stand far above the rest/)
    expect(stored().investigations).toHaveLength(1)
    expect(stored().investigations[0]).toMatchObject({ title: Q1, archived: false })

    first.unmount()
    renderApp()
    expect(await screen.findByRole('heading', { level: 1, name: Q1 })).toBeInTheDocument()
    expect(screen.getByText(/Three categories stand far above the rest/)).toBeInTheDocument()
    expect(askCalls()).toHaveLength(1)
    expect(screen.getByText(/1 question · \$/)).toBeInTheDocument()
    // A follow-up continues it with the saved turn as history.
    await ask(Q2)
    await waitFor(() => expect(askCalls()).toHaveLength(2))
    expect(askCalls()[1].body).toMatchObject({ history: turn1 })
  })

  it('starts a new investigation with no history, a status strip and a $0 session, and can reopen the old one', async () => {
    mockApi({ 'POST /api/ask': { body: fx.askRate } })
    renderApp()
    await ask(Q1)
    await screen.findByText(/Three categories/)
    const user = await ask(Q2)
    await waitFor(() => expect(askCalls()).toHaveLength(2))
    await screen.findByText(/Session \$/)

    await user.click(screen.getByRole('button', { name: 'New investigation' }))
    expect(screen.getByRole('heading', { level: 1, name: 'New investigation' })).toBeInTheDocument()
    expect(screen.getByText(`Saved "${Q1}". This one starts empty: earlier questions are not sent to the model.`)).toBeInTheDocument()
    expect(screen.getByText(/Session \$0\.00 · 0 questions/)).toBeInTheDocument()
    expect(stored().investigations).toHaveLength(1) // the empty one is not saved

    await user.type(screen.getByLabelText('Question'), 'Which brand is riskiest')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    await waitFor(() => expect(askCalls()).toHaveLength(3))
    expect(askCalls()[2].body).toMatchObject({ history: [] })
    expect(screen.queryByText(/This one starts empty/)).not.toBeInTheDocument()
  })

  it('reopens the previous one from the strip', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], 'i1')
    mockApi({})
    renderApp()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'New investigation' }))
    await user.click(screen.getByRole('button', { name: 'Reopen it' }))
    expect(screen.getByRole('heading', { level: 1, name: Q1 })).toBeInTheDocument()
    expect(screen.queryByText(/This one starts empty/)).not.toBeInTheDocument()
  })

  it('archives from the drop-down, lists archived ones on request and unarchives', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }]), savedInvestigation('i2', [{ question: 'Count transactions by type' }])], 'i1')
    mockApi({})
    renderApp()
    const user = userEvent.setup()
    const trigger = await screen.findByRole('button', { name: /^Investigations · 2/ })
    await user.click(trigger)
    const list = screen.getByRole('listbox', { name: 'Investigations' })
    expect(within(list).getByRole('option', { name: /Count transactions by type/ })).toBeInTheDocument()
    expect(within(list).getByRole('option', { name: new RegExp(Q1.slice(0, 20)) })).toHaveAttribute('aria-selected', 'true')

    await user.click(screen.getByRole('button', { name: 'Archive Count transactions by type' }))
    expect(within(list).queryByRole('option', { name: /Count transactions by type/ })).not.toBeInTheDocument()
    expect(stored().investigations.find((i: { id: string }) => i.id === 'i2').archived).toBe(true)
    expect(screen.getByRole('button', { name: /^Investigations · 1/ })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Show archived (1)' }))
    await user.click(screen.getByRole('button', { name: /^Unarchive/ }))
    expect(stored().investigations.find((i: { id: string }) => i.id === 'i2').archived).toBe(false)
    expect(screen.getByRole('button', { name: /^Investigations · 2/ })).toBeInTheDocument()
  })

  it('keeps archived answers and starts a new investigation when the open one is archived', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], 'i1')
    mockApi({})
    renderApp()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: /^Investigations/ }))
    await user.click(screen.getByRole('button', { name: `Archive ${Q1}` }))
    expect(screen.getByRole('heading', { level: 1, name: 'New investigation' })).toBeInTheDocument()
    expect(stored().investigations[0]).toMatchObject({ archived: true })
    expect(stored().investigations[0].entries).toHaveLength(1)
  })

  it('switches investigation from the list, filters by question and closes on Escape', async () => {
    seedInvestigations(
      [savedInvestigation('i1', [{ question: Q1 }]), savedInvestigation('i2', [{ question: 'Count transactions by type' }, { question: 'Which merchants are riskiest?' }])],
      'i1',
    )
    mockApi({})
    renderApp()
    const user = userEvent.setup()
    const trigger = await screen.findByRole('button', { name: /^Investigations/ })
    expect(trigger).toHaveAttribute('aria-haspopup', 'listbox')
    expect(trigger).toHaveAttribute('aria-expanded', 'false')
    await user.click(trigger)
    expect(trigger).toHaveAttribute('aria-expanded', 'true')

    await user.type(screen.getByLabelText('Find by title or question'), 'riskiest')
    const options = within(screen.getByRole('listbox', { name: 'Investigations' })).getAllByRole('option')
    expect(options).toHaveLength(1) // matched on a later question, not the title
    await user.click(options[0])
    expect(screen.getByRole('heading', { level: 1, name: 'Count transactions by type' })).toBeInTheDocument()
    expect(screen.getByText(/Started .* 2 questions/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /^Investigations/ }))
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^Investigations/ })).toHaveFocus()
    await user.click(screen.getByRole('button', { name: /^Investigations/ }))
    await user.click(screen.getByRole('heading', { level: 1 })) // outside click
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
  })

  it('renames in place: Enter saves, Escape cancels', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], 'i1')
    mockApi({})
    renderApp()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Rename investigation' }))
    await user.clear(screen.getByLabelText('Investigation title'))
    await user.type(screen.getByLabelText('Investigation title'), 'Card brand review{Escape}')
    expect(screen.getByRole('heading', { level: 1, name: Q1 })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Rename investigation' }))
    await user.clear(screen.getByLabelText('Investigation title'))
    await user.type(screen.getByLabelText('Investigation title'), 'Card brand review{Enter}')
    expect(screen.getByRole('heading', { level: 1, name: 'Card brand review' })).toBeInTheDocument()
    expect(stored().investigations[0]).toMatchObject({ title: 'Card brand review', renamed: true })
  })
})

describe('Rule links', () => {
  it('stores the investigation on a saved rule and links back to it from the rule book', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], 'i1')
    mockApi({ 'POST /api/rules/propose': { body: { ...fx.proposal, evaluation: fx.ruleEvaluation } } })
    renderApp({
      pathname: '/rules',
      state: { insight: 'Flag the high-risk categories', contextSql: 'SELECT 1', fromQuestion: Q1, fromNumber: 1, investigationId: 'i1', investigationTitle: Q1 },
    })
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Save as draft' }))
    await waitFor(() => expect(JSON.parse(localStorage.getItem(RULEBOOK_KEY)!)[0]).toMatchObject({ investigationId: 'i1', investigationTitle: Q1 }))
    // Re-saving the same clause from the book keeps the link.
    const link = await screen.findByRole('button', { name: `From "${Q1}" →` })
    await user.click(link)
    expect(await screen.findByRole('heading', { level: 1, name: Q1 })).toBeInTheDocument()
    expect(screen.getByText(/1 rule proposed/)).toBeInTheDocument()
  })

  it('shows no link on a rule saved before investigations existed', async () => {
    localStorage.setItem(RULEBOOK_KEY, JSON.stringify([{ id: 'r1', name: 'Old rule', where: 'amount > 1', status: 'Draft', precision: null, recall: null, alerts: null, note: '', savedAt: '2026-12-01' }]))
    mockApi({})
    renderApp('/rules')
    expect(await screen.findByText('Old rule')).toBeInTheDocument()
    expect(screen.queryByText(/^From "/)).not.toBeInTheDocument()
  })
})

describe('Ask box: asked before (T-79)', () => {
  it('is an accessible combobox that offers earlier questions after three characters', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }], { archived: true })], null)
    mockApi({})
    renderApp()
    const user = userEvent.setup()
    const box = await screen.findByLabelText('Question')
    expect(box).toHaveAttribute('aria-expanded', 'false')
    await user.type(box, 'fr')
    expect(screen.queryByRole('listbox', { name: 'Asked before' })).not.toBeInTheDocument()
    await user.type(box, 'aud CARD')
    expect(box).toHaveAttribute('aria-expanded', 'true')
    const opt = within(screen.getByRole('listbox', { name: 'Asked before' })).getByRole('option')
    expect(opt).toHaveTextContent(Q1)
    expect(opt).toHaveTextContent('· archived')
    expect(opt).toHaveTextContent('Reuse · no model call')
    expect([...opt.querySelectorAll('mark')].map((m) => m.textContent)).toEqual(['fraud', 'card'])
    await user.keyboard('{ArrowDown}')
    expect(box).toHaveAttribute('aria-activedescendant', opt.id)
    await user.keyboard('{Escape}')
    expect(box).toHaveAttribute('aria-expanded', 'false')
  })

  it('reuses an earlier first question without calling the model, re-runs its SQL, and can ask the model again', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], null)
    mockApi({ 'POST /api/ask': { body: fx.askReasked } })
    renderApp()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Question'), 'fraud rate by')
    await user.click(within(screen.getByRole('listbox', { name: 'Asked before' })).getByRole('option'))

    expect(await screen.findByText(/Reused answer from "What is the fraud rate by card brand\?", \d+ Dec · Claude Sonnet 5\.5 · no model call, \$0\.000\. SQL re-run now on the same data\./)).toBeInTheDocument()
    expect(askCalls()).toHaveLength(0)
    expect(queryCalls()).toHaveLength(1)
    expect(queryCalls()[0].body).toMatchObject({ sql: fx.askRate.sql })
    expect(screen.getByText(/Session \$0\.00 · 1 question/)).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: Q1 })).toBeInTheDocument() // titled by its question

    await user.click(screen.getByRole('button', { name: 'Ask the model again' }))
    await waitFor(() => expect(askCalls()).toHaveLength(1))
    expect(askCalls()[0].body).toMatchObject({ question: Q1, history: [] })
  })

  it('reuses when Ask is pressed on the exact text, in any case and without the question mark', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], null)
    mockApi({})
    renderApp()
    await ask('  what is the FRAUD rate by card brand ')
    expect(await screen.findByText(/Reused answer from/)).toBeInTheDocument()
    expect(askCalls()).toHaveLength(0)
  })

  it('shows the saved rows with a note when the SQL re-run fails', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], null)
    mockApi({ 'POST /api/query': { status: 400, body: fx.errQueryGuard } })
    renderApp()
    await ask(Q1)
    expect(await screen.findByText(/SQL re-run failed .*the saved rows are shown\./)).toBeInTheDocument()
    expect(askCalls()).toHaveLength(0)
  })

  it('offers a follow-up from another investigation but not as a reuse, and asks the model for it', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }, { question: Q2, history: turn1 }])], null)
    mockApi({ 'POST /api/ask': { body: fx.askReasked } })
    renderApp()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Question'), 'break down')
    const opt = within(screen.getByRole('listbox', { name: 'Asked before' })).getByRole('option')
    expect(opt).toHaveTextContent(Q2)
    expect(opt).not.toHaveTextContent('Reuse')
    await user.keyboard('{ArrowDown}{Enter}') // fills the input only
    expect(screen.getByLabelText('Question')).toHaveValue(Q2)
    expect(askCalls()).toHaveLength(0)
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    await waitFor(() => expect(askCalls()).toHaveLength(1))
    expect(askCalls()[0].body).toMatchObject({ question: Q2, history: [] })
  })

  it('reuses a follow-up inside its own investigation when the history is the same', async () => {
    // An explained answer has no SQL, so it never enters the history of later questions.
    const explained = { status: 'explained' as const, sql: null, rows: [], row_count: 0 }
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }, { question: 'How is fraud labelled?', history: turn1, result: explained }])], 'i1')
    mockApi({})
    renderApp()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Question'), 'how is fraud')
    expect(within(screen.getByRole('listbox', { name: 'Asked before' })).getByRole('option')).toHaveTextContent('Reuse · no model call')
    await user.keyboard('{ArrowDown}{Enter}')
    expect(await screen.findByText(/Reused answer from/)).toBeInTheDocument()
    expect(queryCalls()).toHaveLength(0) // nothing to re-run
    expect(askCalls()).toHaveLength(0)
  })

  it('does not reuse an answer asked with a different model, or one that is not ok', async () => {
    seedInvestigations(
      [
        savedInvestigation('i1', [{ question: Q1, model: 'claude-opus-5-5' }]),
        savedInvestigation('i2', [{ question: 'Anything about cards', result: { status: 'unanswerable' } }]),
      ],
      null,
    )
    mockApi({ 'POST /api/ask': { body: fx.askReasked } })
    renderApp()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Question'), 'fraud rate')
    expect(within(screen.getByRole('listbox', { name: 'Asked before' })).getByRole('option')).not.toHaveTextContent('Reuse')
    await user.clear(screen.getByLabelText('Question'))
    await user.type(screen.getByLabelText('Question'), 'anything about')
    expect(within(screen.getByRole('listbox', { name: 'Asked before' })).getByRole('option')).not.toHaveTextContent('Reuse')
  })
})
