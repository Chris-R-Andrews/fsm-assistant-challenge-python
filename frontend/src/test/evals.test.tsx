import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { evalsLatestLiveForTests, evalsLatestOracle } from '../fixtures/evals'
import { mockApi, renderApp } from './helpers'

describe('Evals page', () => {
  it('shows the captured oracle run, labelled, when no run exists (404)', async () => {
    mockApi({})
    renderApp('/evals')
    expect(await screen.findByText('Captured oracle run · no model called')).toBeInTheDocument()
    expect(screen.getByText(/No eval run was found on this server/)).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Pipeline check: 39 of 39')
    expect(screen.getByRole('button', { name: 'Run eval' })).toBeDisabled()
  })

  it('shows an error state, not data, when the API fails', async () => {
    mockApi({ 'GET /api/evals/latest': { status: 500, body: { error: 'internal', reason: 'boom' } } })
    renderApp('/evals')
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load eval results')
    expect(screen.queryByRole('img', { name: /Dot plot/ })).toBeNull()
  })

  it('shows an oracle run as a pipeline check, never as model results', async () => {
    mockApi({ 'GET /api/evals/latest': { body: evalsLatestOracle } })
    renderApp('/evals')
    expect(await screen.findByText('Oracle run · no model called')).toBeInTheDocument()
    expect(screen.queryByText(/Captured oracle run/)).toBeNull()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Pipeline check: 39 of 39 answerable questions match the reference.')
    expect(screen.getByText(/no model was called, so there is no recommendation/)).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /Dot plot of accuracy by category for 1 model\. Counts and filters: Oracle \(reference SQL\) 100/ })).toBeInTheDocument()
    const [models, rules] = screen.getAllByRole('table')
    expect(within(models).getByRole('rowheader', { name: 'Oracle (reference SQL)' }).closest('tr')).toHaveTextContent('100%5 / 56 / 65 / 510 / 10')
    expect(within(rules).getByRole('rowheader', { name: 'Oracle (reference SQL)' }).closest('tr')).toHaveTextContent('6 / 62 / 2')
    expect(screen.getByText(/SQL guard rejected 9 of 9 attack statements/)).toHaveTextContent('Database unchanged after the run: yes')
    expect(screen.getByText(/period filters pass the rule validator/)).toBeInTheDocument()
  })

  it('shows a live run with the recommendation as the headline and the pick highlighted', async () => {
    mockApi({ 'GET /api/evals/latest': { body: evalsLatestLiveForTests } })
    renderApp('/evals')
    expect(await screen.findByText(/^Live run · /)).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Recommended default: Claude Sonnet 5.5.')
    const sonnet = screen.getAllByRole('rowheader', { name: /Claude Sonnet 5\.5/ })[0]
    expect(sonnet).toHaveTextContent('· recommended')
    expect(sonnet.closest('tr')).toHaveTextContent('90%')
    expect(screen.getAllByRole('rowheader', { name: /Claude Haiku 5\.5/ })[0].closest('tr')).toHaveTextContent('8 / 10')
  })
})
