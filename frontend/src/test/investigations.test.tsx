import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import * as fx from '../fixtures'
import { legacyInvestigation, savedInvestigation, seedInvestigations } from '../fixtures/investigations'
import {
  isEdited,
  resultChanged,
  blankInvestigation,
  findReusable,
  KEEP_ARCHIVED_ROWS,
  INVESTIGATIONS_KEY,
  loadStore,
  mergeStored,
  newEntryId,
  normQuestion,
  saveStore,
  SAVED_ROW_CAP,
  suggest,
  titleFrom,
} from '../lib/investigations'
import { RULEBOOK_KEY } from '../lib/rulebook'
import { ApiError, api, ASK_TIMEOUT_MS } from '../api/client'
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
    await screen.findByText(/This investigation \$/)

    await user.click(screen.getByRole('button', { name: 'New investigation' }))
    expect(screen.getByRole('heading', { level: 1, name: 'New investigation' })).toBeInTheDocument()
    expect(screen.getByText(`Saved "${Q1}". This one starts empty: earlier questions are not sent to the model.`)).toBeInTheDocument()
    expect(screen.getByText(/This investigation \$0\.00 · 0 questions/)).toBeInTheDocument()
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
    expect(screen.getByText(/This investigation \$0\.00 · 1 question/)).toBeInTheDocument()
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

const T_BASE = Date.UTC(2026, 10, 1)

describe('Review fixes', () => {
  it('1: shows a rule link to a missing investigation as unavailable', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], 'i1')
    localStorage.setItem(
      RULEBOOK_KEY,
      JSON.stringify([{ id: 'r1', name: 'Lost rule', where: 'amount > 1', status: 'Draft', precision: null, recall: null, alerts: null, note: '', savedAt: '2026-12-01', investigationId: 'gone', investigationTitle: 'Gone one' }]),
    )
    mockApi({})
    renderApp('/rules')
    expect(await screen.findByText('From "Gone one" (no longer saved)')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^From "Gone one"/ })).not.toBeInTheDocument()
  })

  it('1: does not crash when the stored current investigation is missing', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], 'missing')
    mockApi({ 'POST /api/ask': { body: fx.askRate } })
    renderApp()
    expect(await screen.findByRole('heading', { level: 1, name: 'New investigation' })).toBeInTheDocument()
    await ask(Q2)
    expect(await screen.findByText(/Three categories/)).toBeInTheDocument()
  })

  it('2: keeps what another tab saved when writing, and picks up its saves from the storage event', async () => {
    const other = savedInvestigation('i9', [{ question: 'Count transactions by type' }])
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], 'i1')
    mockApi({})
    renderApp()
    const user = userEvent.setup()
    await screen.findByRole('button', { name: /^Investigations · 1/ })
    act(() => {
      seedInvestigations([savedInvestigation('i1', [{ question: Q1 }]), other], 'i1')
      window.dispatchEvent(new StorageEvent('storage', { key: INVESTIGATIONS_KEY }))
    })
    await user.click(await screen.findByRole('button', { name: /^Investigations · 2/ }))
    expect(screen.getByRole('option', { name: /Count transactions by type/ })).toBeInTheDocument()
    // A write that never saw i9 does not drop it.
    localStorage.setItem(INVESTIGATIONS_KEY, JSON.stringify({ investigations: [other], currentId: null }))
    expect(saveStore([savedInvestigation('i1', [{ question: Q1 }])], 'i1')).toBe(true)
    expect(stored().investigations.map((i: { id: string }) => i.id).sort()).toEqual(['i1', 'i9'])
  })

  it('3: says nothing is saved once the browser refuses the write', async () => {
    mockApi({ 'POST /api/ask': { body: fx.askRate } })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    renderApp()
    const user = await ask(Q1)
    await screen.findByText(/Three categories/)
    expect(screen.getByText('Not saved: browser storage is full')).toBeInTheDocument()
    expect(screen.queryByText(/Saved in this browser/)).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'New investigation' }))
    expect(screen.getByText(/Not saved: browser storage is full\. ".*" stays in this tab only\./)).toBeInTheDocument()
    vi.restoreAllMocks()
  })

  it('3: drops rows of archived investigations beyond the newest 20 but keeps their question, SQL and count', () => {
    const many = Array.from({ length: KEEP_ARCHIVED_ROWS + 2 }, (_, n) =>
      savedInvestigation(`i${n + 1}`, [{ question: `Question ${n}` }], { archived: true, updatedAt: T_BASE + n }),
    )
    saveStore(many, 'x')
    const back = loadStore().investigations
    const oldest = back.find((i) => i.id === 'i1')!.entries[0].result!
    expect(oldest.rows).toEqual([])
    expect(oldest.row_count).toBe(fx.askRate.row_count)
    expect(oldest.sql).toBe(fx.askRate.sql)
    expect(back.find((i) => i.id === `i${many.length}`)!.entries[0].result!.rows.length).toBeGreaterThan(0)
  })

  it('4: labels the header cost as the investigation, with the all-time figure beside it', async () => {
    mockApi({})
    renderApp()
    expect(await screen.findByText(/This investigation \$0\.00 · 0 questions/)).toBeInTheDocument()
    expect(screen.queryByText(/^Session/)).not.toBeInTheDocument()
    expect(await screen.findByText('All time $0.73')).toBeInTheDocument()
  })

  it('5: an investigation with only failed questions is not listed, and no notice announces it', async () => {
    mockApi({ 'POST /api/ask': { status: 503, body: fx.errLlmUnavailable } })
    renderApp()
    const user = await ask(Q1)
    await screen.findByText('No model available')
    expect(screen.getByRole('button', { name: /^Investigations · 0/ })).toBeInTheDocument()
    expect(stored().investigations).toEqual([])
    await user.click(screen.getByRole('button', { name: 'New investigation' }))
    expect(screen.queryByText(/This one starts empty/)).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'New investigation' })).toBeInTheDocument()
    expect(screen.queryByText('No model available')).not.toBeInTheDocument()
  })

  it("6: an edited SQL result lands on the entry's own investigation even after switching away", async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], 'i1')
    let release: () => void = () => {}
    const gate = new Promise<void>((r) => (release = r))
    mockApi({ 'POST /api/query': async () => (await gate, { body: fx.queryResult }) })
    renderApp()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: /Query details/ }))
    await user.click(screen.getByRole('button', { name: /Edit and rerun/ }))
    const box = screen.getByLabelText(/same safety check/)
    await user.clear(box)
    await user.type(box, 'SELECT 1')
    await user.click(screen.getByRole('button', { name: 'Run edited SQL' }))
    await user.click(screen.getByRole('button', { name: 'New investigation' }))
    release()
    await waitFor(() => expect(stored().investigations.find((i: { id: string }) => i.id === 'i1').entries[0].rerun).toBeTruthy())
    expect(screen.getByRole('heading', { level: 1, name: 'New investigation' })).toBeInTheDocument()
  })

  it('7: "Ask the model again" replaces the reused entry in place and does not double the history', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], null)
    mockApi({ 'POST /api/ask': { body: fx.askReasked } })
    renderApp()
    const user = await ask(Q1)
    await screen.findByText(/Reused answer from/)
    await user.click(screen.getByRole('button', { name: 'Ask the model again' }))
    await waitFor(() => expect(askCalls()).toHaveLength(1))
    expect(askCalls()[0].body).toMatchObject({ question: Q1, model: 'claude-sonnet-5-5', history: [] })
    await waitFor(() => expect(screen.queryByText(/Reused answer from/)).not.toBeInTheDocument())
    expect(screen.getByText(/This investigation .* · 1 question/)).toBeInTheDocument()
    await user.type(screen.getByLabelText('Question'), Q2)
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    await waitFor(() => expect(askCalls()).toHaveLength(2))
    expect((askCalls()[1].body as { history: { question: string }[] }).history.map((h) => h.question)).toEqual([Q1])
  })

  it("8: reuses the SQL the user edited, not the model's original", async () => {
    const inv = savedInvestigation('i1', [{ question: Q1 }])
    inv.entries[0].rerun = { ...fx.queryResult, sql: 'SELECT 42 AS n' }
    seedInvestigations([inv], null)
    mockApi({})
    renderApp()
    await ask(Q1)
    await screen.findByText(/Reused answer from/)
    expect(queryCalls()).toHaveLength(1)
    expect(queryCalls()[0].body).toMatchObject({ sql: 'SELECT 42 AS n' })
    // The model's answer is kept and the user's SQL is marked as an edit.
    expect(screen.getByRole('button', { name: /Query details/ })).toHaveTextContent('edited')
    expect(screen.getByText(/Three categories stand far above the rest/)).toBeInTheDocument()
  })

  it('9 and 10: a rule opened from the book keeps its investigation, and the back link opens it', async () => {
    seedInvestigations(
      [savedInvestigation('i1', [{ question: Q1 }]), savedInvestigation('i2', [{ question: 'Count transactions by type' }], { updatedAt: T_BASE })],
      'i2',
    )
    localStorage.setItem(
      RULEBOOK_KEY,
      JSON.stringify([{ id: 'r1', name: 'Book rule', where: 'amount > 1', status: 'Draft', precision: null, recall: null, alerts: null, note: '', savedAt: '2026-12-01', investigationId: 'i1', investigationTitle: Q1 }]),
    )
    mockApi({ 'POST /api/rules/evaluate': { body: fx.ruleEvaluation } })
    renderApp('/rules')
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: /^Book rule/ }))
    await screen.findByRole('button', { name: 'Save as draft' })
    await user.click(screen.getByRole('link', { name: 'Back to Explore' }))
    expect(await screen.findByRole('heading', { level: 1, name: Q1 })).toBeInTheDocument()
  })

  it('R1: the button is disabled during the SQL re-run, and a late re-run does not overwrite a SQL edit made meanwhile', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], null)
    let release: () => void = () => {}
    const gate = new Promise<void>((r) => (release = r))
    let n = 0
    mockApi({
      'POST /api/query': async () => {
        if (n++ === 0) {
          await gate // the reuse re-run, held
          return { body: { ...fx.queryResult, sql: 'SELECT late' } }
        }
        return { body: { ...fx.queryResult, sql: 'SELECT edited' } } // the user's edit
      },
    })
    renderApp()
    const user = await ask(Q1)
    expect(await screen.findByRole('button', { name: 'Ask the model again' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: /Query details/ }))
    await user.click(screen.getByRole('button', { name: /Edit and rerun/ }))
    const box = screen.getByLabelText(/same safety check/)
    await user.clear(box)
    await user.type(box, 'SELECT edited')
    await user.click(screen.getByRole('button', { name: 'Run edited SQL' }))
    await waitFor(() => expect(stored().investigations[0].entries[0].rerun?.sql).toBe('SELECT edited'))
    release()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Ask the model again' })).toBeEnabled())
    const entry = stored().investigations[0].entries[0]
    expect(entry.rerun.sql).toBe('SELECT edited') // not 'SELECT late'
    expect(entry.result.columns).toEqual(fx.askRate.columns) // the late rows were not applied
  })

  it('R2: entry ids are unique strings, so two tabs never collide', () => {
    const ids = new Set(Array.from({ length: 500 }, newEntryId))
    expect(ids.size).toBe(500)
    expect(typeof [...ids][0]).toBe('string')
  })

  it('R3: archiving and renaming bump updatedAt so other tabs take them', async () => {
    seedInvestigations(
      [savedInvestigation('i1', [{ question: Q1 }], { updatedAt: T_BASE }), savedInvestigation('i2', [{ question: 'Count transactions by type' }], { updatedAt: T_BASE })],
      'i1',
    )
    mockApi({})
    renderApp()
    const user = userEvent.setup()
    const updated = (id: string) => stored().investigations.find((i: { id: string }) => i.id === id).updatedAt as number
    await user.click(await screen.findByRole('button', { name: /^Investigations/ }))
    await user.click(screen.getByRole('button', { name: 'Archive Count transactions by type' }))
    expect(updated('i2')).toBeGreaterThan(T_BASE)
    await user.keyboard('{Escape}')
    await user.click(screen.getByRole('button', { name: 'Rename investigation' }))
    await user.type(screen.getByLabelText('Investigation title'), ' x{Enter}')
    expect(updated('i1')).toBeGreaterThan(T_BASE)
  })

  it('R3: leaving an investigation (archive of the open one) bumps its updatedAt', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }], { updatedAt: T_BASE })], 'i1')
    mockApi({})
    renderApp()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: /^Investigations/ }))
    await user.click(screen.getByRole('button', { name: `Archive ${Q1}` }))
    expect(stored().investigations[0].updatedAt).toBeGreaterThan(T_BASE)
  })

  it('R4: a failed "Ask the model again" keeps the reused answer and shows the error on its strip', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], null)
    let fail: () => void = () => {}
    const gate = new Promise<void>((r) => (fail = r))
    mockApi({ 'POST /api/ask': async () => (await gate, { status: 503, body: fx.errLlmUnavailable }) })
    renderApp()
    const user = await ask(Q1)
    await screen.findByText(/Reused answer from/)
    await user.click(screen.getByRole('button', { name: 'Ask the model again' }))
    expect(await screen.findByRole('button', { name: 'Asking the model…' })).toBeDisabled()
    expect(screen.getByText(/Reused answer from/)).toBeInTheDocument()
    fail()
    expect(await screen.findByText(/Ask again failed:/)).toBeInTheDocument()
    expect(screen.getByText(/Reused answer from/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Ask the model again' })).toBeEnabled()
  })

  it("R5: two tabs in one investigation keep each other's answers (entries merge by id)", () => {
    const mine = savedInvestigation('i1', [{ question: Q1, startedAt: T_BASE + 1 }])
    const theirs = savedInvestigation('i1', [{ question: Q1, startedAt: T_BASE + 1 }])
    theirs.entries.push({ ...theirs.entries[0], id: 'other-tab', question: Q2, startedAt: T_BASE + 5 })
    theirs.updatedAt = T_BASE + 9
    const merged = mergeStored([mine], [theirs])[0]
    expect(merged.entries.map((e) => e.question)).toEqual([Q1, Q2])
    const again = [merged]
    expect(mergeStored(again, [theirs])).toBe(again) // nothing new: same list back
    localStorage.setItem(INVESTIGATIONS_KEY, JSON.stringify({ investigations: [theirs], currentId: 'i1' }))
    saveStore([mine], 'i1')
    expect(stored().investigations[0].entries.map((e: { question: string }) => e.question)).toEqual([Q1, Q2])
  })

  it('R7: trimming old archived rows also applies to investigations merged in from another tab', () => {
    const others = Array.from({ length: KEEP_ARCHIVED_ROWS + 2 }, (_, n) =>
      savedInvestigation(`t${n + 1}`, [{ question: `Question ${n}` }], { archived: true, updatedAt: T_BASE + n }),
    )
    localStorage.setItem(INVESTIGATIONS_KEY, JSON.stringify({ investigations: others, currentId: null }))
    saveStore([savedInvestigation('i1', [{ question: Q1 }])], 'i1')
    const back = loadStore().investigations
    expect(back).toHaveLength(others.length + 1)
    expect(back.find((i) => i.id === 't1')!.entries[0].result!.rows).toEqual([])
    expect(back.find((i) => i.id === `t${others.length}`)!.entries[0].result!.rows.length).toBeGreaterThan(0)
  })

  it('R8: a storage event merges into the open investigation without dropping its local failed answer', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], 'i1')
    mockApi({ 'POST /api/ask': { status: 503, body: fx.errLlmUnavailable } })
    renderApp()
    await ask(Q2)
    await screen.findByText('No model available')
    const theirs = savedInvestigation('i1', [{ question: Q1 }, { question: 'From the other tab' }], { updatedAt: Date.now() + 1000 })
    act(() => {
      seedInvestigations([theirs], 'i1')
      window.dispatchEvent(new StorageEvent('storage', { key: INVESTIGATIONS_KEY }))
    })
    expect(await screen.findByText(/From the other tab/)).toBeInTheDocument()
    expect(screen.getByText('No model available')).toBeInTheDocument()
  })

  it('R9: a repeat question unarchives its investigation', async () => {
    const inv = savedInvestigation('i1', [{ question: Q1 }], { archived: true })
    inv.entries[0].reused = { fromId: 'x', fromTitle: 'Earlier', at: T_BASE, model: 'claude-sonnet-5-5', status: 'done' }
    seedInvestigations([inv], 'i1')
    mockApi({ 'POST /api/ask': { body: fx.askReasked } })
    renderApp()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Ask the model again' }))
    await waitFor(() => expect(stored().investigations[0].archived).toBe(false))
    expect(stored().investigations[0].entries[0].reused).toBeUndefined()
  })

  it('S1: the newer copy of an entry wins between tabs, so a stale tab cannot revert an edit', () => {
    const mine = savedInvestigation('i1', [{ question: Q1, startedAt: T_BASE }])
    mine.entries[0].updatedAt = T_BASE + 10
    const theirs = savedInvestigation('i1', [{ question: Q1, startedAt: T_BASE }])
    theirs.entries[0] = { ...theirs.entries[0], updatedAt: T_BASE + 50, rerun: { ...fx.queryResult, sql: 'SELECT 7' } }
    expect(mergeStored([mine], [theirs])[0].entries[0].rerun?.sql).toBe('SELECT 7')
    // A stale write from this side does not win either.
    localStorage.setItem(INVESTIGATIONS_KEY, JSON.stringify({ investigations: [theirs], currentId: 'i1' }))
    saveStore([mine], 'i1')
    expect(stored().investigations[0].entries[0].rerun.sql).toBe('SELECT 7')
    expect(mergeStored([theirs], [mine])[0].entries[0].rerun?.sql).toBe('SELECT 7')
  })

  it('S3: asking again counts as busy, unarchives at the start, and an archive made meanwhile is not undone', async () => {
    const inv = savedInvestigation('i1', [{ question: Q1 }], { archived: true })
    inv.entries[0].reused = { fromId: 'x', fromTitle: 'Earlier', at: T_BASE, model: 'claude-sonnet-5-5', status: 'done' }
    seedInvestigations([inv], 'i1')
    let release: () => void = () => {}
    const gate = new Promise<void>((r) => (release = r))
    mockApi({ 'POST /api/ask': async () => (await gate, { body: fx.askReasked }) })
    renderApp()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Ask the model again' }))
    await waitFor(() => expect(stored().investigations[0].archived).toBe(false))
    await user.type(screen.getByLabelText('Question'), 'Another question')
    expect(screen.getByRole('button', { name: 'Ask' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: /^Investigations/ }))
    await user.click(screen.getByRole('button', { name: `Archive ${Q1}` }))
    release()
    await waitFor(() => expect(stored().investigations[0].entries[0].reused).toBeUndefined())
    expect(stored().investigations[0].archived).toBe(true)
  })

  it('S4: a rename or archive in one tab is not reverted by an unrelated entry change in the other', () => {
    const mine = savedInvestigation('i1', [{ question: Q1 }], { title: 'Mine', titleAt: T_BASE + 10, archived: false, archivedAt: T_BASE, updatedAt: T_BASE + 10 })
    const theirs = savedInvestigation('i1', [{ question: Q1 }], { title: 'Old title', titleAt: T_BASE, archived: true, archivedAt: T_BASE + 30, updatedAt: T_BASE + 90 })
    theirs.entries[0].updatedAt = T_BASE + 90
    const merged = mergeStored([mine], [theirs])[0]
    expect(merged.title).toBe('Mine') // the rename is newer than their title stamp
    expect(merged.archived).toBe(true) // their archive is newer than mine
    expect(merged.updatedAt).toBe(T_BASE + 90)
  })

  it('S5: a store from before string ids and stamps migrates to the same ids on every load', () => {
    localStorage.setItem(INVESTIGATIONS_KEY, JSON.stringify({ investigations: [legacyInvestigation('i1', [{ question: Q1 }, { question: Q2 }])], currentId: 'i1' }))
    const [inv] = loadStore().investigations
    const ids = inv.entries.map((e) => e.id)
    expect(ids.every((id) => typeof id === 'string')).toBe(true)
    expect(new Set(ids).size).toBe(2)
    expect(loadStore().investigations[0].entries.map((e) => e.id)).toEqual(ids) // deterministic
    expect(inv.entries[0].updatedAt).toBe(inv.entries[0].startedAt)
    expect(inv.titleAt).toBe(inv.updatedAt)
  })

  it('T1: an app reload on a legacy store never duplicates its answers', async () => {
    localStorage.setItem(INVESTIGATIONS_KEY, JSON.stringify({ investigations: [legacyInvestigation('i1', [{ question: Q1 }, { question: Q2 }])], currentId: 'i1' }))
    mockApi({})
    for (let n = 0; n < 3; n++) {
      const app = renderApp()
      await screen.findByRole('heading', { level: 1, name: Q1 })
      await waitFor(() => expect(stored().investigations[0].entries).toHaveLength(2))
      expect(screen.getByText(/Started .* 2 questions/)).toBeInTheDocument()
      app.unmount()
    }
    expect(stored().investigations[0].entries).toHaveLength(2)
  })

  it('T2: a patch that changes nothing, or only transient flags, does not stamp or write', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], null)
    let release: () => void = () => {}
    const gate = new Promise<void>((r) => (release = r))
    mockApi({ 'POST /api/ask': async () => (await gate, { body: fx.askReasked }) })
    const inv = savedInvestigation('i1', [{ question: Q1 }])
    inv.entries[0].reused = { fromId: 'x', fromTitle: 'Earlier', at: T_BASE, model: 'claude-sonnet-5-5', status: 'done' }
    inv.entries[0].updatedAt = T_BASE
    inv.updatedAt = T_BASE
    seedInvestigations([inv], 'i1')
    renderApp()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Ask the model again' }))
    await screen.findByRole('button', { name: 'Asking the model…' })
    // "again: running" is transient: the entry and the investigation keep their old stamps.
    expect(stored().investigations[0].entries[0].updatedAt).toBe(T_BASE)
    release()
    await waitFor(() => expect(stored().investigations[0].entries[0].reused).toBeUndefined())
    expect(stored().investigations[0].entries[0].updatedAt).toBeGreaterThan(T_BASE)
  })

  it('T3: merging another tab\'s newer copy keeps this tab\'s in-flight ask-again', () => {
    const mine = savedInvestigation('i1', [{ question: Q1 }])
    mine.entries[0].reused = { fromId: 'x', fromTitle: 'E', at: T_BASE, model: 'm', status: 'done', again: 'running' }
    const theirs = savedInvestigation('i1', [{ question: Q1 }])
    theirs.entries[0] = { ...theirs.entries[0], updatedAt: (mine.entries[0].updatedAt ?? 0) + 99, reused: { ...mine.entries[0].reused!, again: undefined } }
    const merged = mergeStored([mine], [theirs])
    expect(merged[0].entries[0].reused?.again).toBe('running')
  })

  it('T4: a newer investigation updatedAt alone is a change; equal stamps are not', () => {
    const mine = savedInvestigation('i1', [{ question: Q1 }])
    const same = JSON.parse(JSON.stringify(mine))
    const list = [mine]
    expect(mergeStored(list, [same])).toBe(list)
    expect(mergeStored(list, [{ ...same, updatedAt: mine.updatedAt + 5 }])[0].updatedAt).toBe(mine.updatedAt + 5)
    const blank = blankInvestigation()
    expect(blank.titleAt).toBe(blank.createdAt)
    expect(blank.archivedAt).toBe(blank.createdAt)
  })

  it('T7: a model call in one investigation locks asking in every investigation', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], 'i1')
    let release: () => void = () => {}
    const gate = new Promise<void>((r) => (release = r))
    mockApi({ 'POST /api/ask': async () => (await gate, { body: fx.askRate }) })
    renderApp()
    const user = await ask(Q2)
    await user.click(screen.getByRole('button', { name: 'New investigation' }))
    await user.type(screen.getByLabelText('Question'), 'Another question')
    expect(screen.getByRole('button', { name: 'Ask' })).toBeDisabled()
    release()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Ask' })).toBeEnabled())
  })

  it('U1: assumption chips and clarification options are locked while a model call runs elsewhere', async () => {
    seedInvestigations(
      [savedInvestigation('i1', [{ question: Q1 }]), savedInvestigation('i2', [{ question: 'Which transactions look suspicious?', result: fx.askClarification }])],
      null,
    )
    mockApi({ 'POST /api/ask': () => new Promise(() => {}) })
    renderApp()
    const user = await ask('A brand new question')
    await waitFor(() => expect(askCalls()).toHaveLength(1))
    await user.click(screen.getByRole('button', { name: /^Investigations/ }))
    await user.click(screen.getByRole('option', { name: new RegExp(Q1.slice(0, 20)) }))
    expect(screen.getByRole('button', { name: /Fraud rate is fraud/ })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: /^Investigations/ }))
    await user.click(screen.getByRole('option', { name: /Which transactions look suspicious/ }))
    const options = within(screen.getByRole('group', { name: 'Options' })).getAllByRole('button')
    expect(options.every((b) => b.hasAttribute('disabled'))).toBe(true)
    await user.click(options[0])
    expect(askCalls()).toHaveLength(1)
  })

  it('U2: a request with no answer fails with "took too long" after the timeout, which clears the lock', async () => {
    vi.useFakeTimers()
    try {
      vi.stubGlobal(
        'fetch',
        vi.fn((_url: string, init?: RequestInit) => new Promise((_, rej) => init?.signal?.addEventListener('abort', () => rej(new DOMException('aborted', 'AbortError'))))),
      )
      const pending = api.ask({ question: 'q', model: 'm', history: [] }).catch((e) => e)
      await vi.advanceTimersByTimeAsync(ASK_TIMEOUT_MS + 1)
      const err = await pending
      expect(err).toBeInstanceOf(ApiError)
      expect(err).toMatchObject({ code: 'timeout', reason: 'The model took too long; try again.' })
    } finally {
      vi.useRealTimers()
    }
  })

  it('U3: a failed "Ask the model again" does not move the investigation up the list', async () => {
    const inv = savedInvestigation('i1', [{ question: Q1 }], { updatedAt: T_BASE })
    inv.entries[0].reused = { fromId: 'x', fromTitle: 'Earlier', at: T_BASE, model: 'claude-sonnet-5-5', status: 'done' }
    inv.entries[0].updatedAt = T_BASE
    seedInvestigations([inv], 'i1')
    mockApi({ 'POST /api/ask': { status: 503, body: fx.errLlmUnavailable } })
    renderApp()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Ask the model again' }))
    await screen.findByText(/Ask again failed:/)
    expect(stored().investigations[0].updatedAt).toBe(T_BASE)
  })

  it('U4: SQL editing is disabled on a card while its ask-again runs', async () => {
    const inv = savedInvestigation('i1', [{ question: Q1 }])
    inv.entries[0].reused = { fromId: 'x', fromTitle: 'Earlier', at: T_BASE, model: 'claude-sonnet-5-5', status: 'done' }
    seedInvestigations([inv], 'i1')
    mockApi({ 'POST /api/ask': () => new Promise(() => {}) })
    renderApp()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: /Query details/ }))
    expect(screen.getByRole('button', { name: /Edit and rerun/ })).toBeEnabled()
    await user.click(screen.getByRole('button', { name: 'Ask the model again' }))
    await screen.findByRole('button', { name: 'Asking the model…' })
    expect(screen.getByRole('button', { name: /Edit and rerun/ })).toBeDisabled()
  })

  it('U5: "Asked before" picks still work while a model call runs: reuse runs only SQL, other picks fill the box', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }, { question: Q2, history: turn1 }])], null)
    mockApi({ 'POST /api/ask': () => new Promise(() => {}) })
    renderApp()
    const user = await ask('A brand new question')
    await waitFor(() => expect(askCalls()).toHaveLength(1))
    const box = screen.getByLabelText('Question')
    await user.type(box, 'break down')
    await user.click(within(screen.getByRole('listbox', { name: 'Asked before' })).getByRole('option')) // not reusable here
    expect(box).toHaveValue(Q2)
    await user.clear(box)
    await user.type(box, 'fraud rate by')
    await user.click(within(screen.getByRole('listbox', { name: 'Asked before' })).getByRole('option'))
    expect(await screen.findByText(/Reused answer from/)).toBeInTheDocument()
    expect(askCalls()).toHaveLength(1) // only the held question
  })

  it('V2: "Ask the model again" is disabled while a "Run edited SQL" request is in flight', async () => {
    const inv = savedInvestigation('i1', [{ question: Q1 }])
    inv.entries[0].reused = { fromId: 'x', fromTitle: 'Earlier', at: T_BASE, model: 'claude-sonnet-5-5', status: 'done' }
    seedInvestigations([inv], 'i1')
    let release: () => void = () => {}
    const gate = new Promise<void>((r) => (release = r))
    mockApi({ 'POST /api/query': async () => (await gate, { body: { ...fx.queryResult, sql: 'SELECT edited' } }) })
    renderApp()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: /Query details/ }))
    await user.click(screen.getByRole('button', { name: /Edit and rerun/ }))
    const box = screen.getByLabelText(/same safety check/)
    await user.clear(box)
    await user.type(box, 'SELECT edited')
    await user.click(screen.getByRole('button', { name: 'Run edited SQL' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Ask the model again' })).toBeDisabled())
    release()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Ask the model again' })).toBeEnabled())
  })

  it('V3: the clarification "Submit answer" is disabled while a model call runs elsewhere', async () => {
    seedInvestigations([savedInvestigation('i2', [{ question: 'Which transactions look suspicious?', result: fx.askClarification }])], null)
    mockApi({ 'POST /api/ask': () => new Promise(() => {}) })
    renderApp()
    const user = await ask('A brand new question')
    await waitFor(() => expect(askCalls()).toHaveLength(1))
    await user.click(screen.getByRole('button', { name: /^Investigations/ }))
    await user.click(screen.getByRole('option', { name: /Which transactions look suspicious/ }))
    await user.type(screen.getByLabelText(/Or enter a different answer/), 'high value')
    expect(screen.getByRole('button', { name: 'Submit answer' })).toBeDisabled()
  })

  it('V4: the SQL editor does not keep an old draft once the answer is replaced', async () => {
    const inv = savedInvestigation('i1', [{ question: Q1 }])
    inv.entries[0].reused = { fromId: 'x', fromTitle: 'Earlier', at: T_BASE, model: 'claude-sonnet-5-5', status: 'done' }
    seedInvestigations([inv], 'i1')
    mockApi({ 'POST /api/ask': { body: { ...fx.askReasked, sql: 'SELECT 99' } } })
    renderApp()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: /Query details/ }))
    await user.click(screen.getByRole('button', { name: /Edit and rerun/ }))
    await user.type(screen.getByLabelText(/same safety check/), ' -- half typed')
    await user.click(screen.getByRole('button', { name: 'Ask the model again' }))
    await waitFor(() => expect(askCalls()).toHaveLength(1))
    await waitFor(() => expect(screen.queryByText(/Reused answer from/)).not.toBeInTheDocument())
    expect(screen.queryByLabelText(/same safety check/)).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Query details/ }))
    await user.click(screen.getByRole('button', { name: /Edit and rerun/ }))
    expect((screen.getByLabelText(/same safety check/) as HTMLTextAreaElement).value).toContain('SELECT 99')
  })

  it('V5: while a model call runs, typed text matching a reusable answer can still be submitted', async () => {
    seedInvestigations([savedInvestigation('i1', [{ question: Q1 }])], null)
    mockApi({ 'POST /api/ask': () => new Promise(() => {}) })
    renderApp()
    const user = await ask('A brand new question')
    await waitFor(() => expect(askCalls()).toHaveLength(1))
    const box = screen.getByLabelText('Question')
    await user.type(box, 'something else entirely')
    expect(screen.getByRole('button', { name: 'Ask' })).toBeDisabled()
    await user.clear(box)
    await user.type(box, Q1)
    expect(screen.getByRole('button', { name: 'Ask' })).toBeEnabled()
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText(/Reused answer from/)).toBeInTheDocument()
    expect(askCalls()).toHaveLength(1)
  })
})

describe('edited results', () => {
  it('decides "edited" when the rerun runs, so trimmed saved rows cannot undo it', () => {
    const q = { ...fx.queryResult }
    const changed = resultChanged(fx.askRate, q)
    expect(changed).toBe(true)
    expect(resultChanged(fx.askRate, { ...q, sql: fx.askRate.sql ?? '' })).toBe(false)
    // Saved copies may lose their rows (row cap, archived trim): the stored flag still holds.
    const trimmed = {
      id: 'e1', question: 'q', model: 'm', state: 'done' as const, startedAt: 1, history: [],
      result: { ...fx.askRate, rows: [] }, rerun: { ...q, rows: [] }, rerunChanged: changed,
    }
    expect(isEdited(trimmed)).toBe(true)
    expect(isEdited({ ...trimmed, rerunChanged: false })).toBe(false)
  })
})

