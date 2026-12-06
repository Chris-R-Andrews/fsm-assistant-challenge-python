import { describe, expect, it } from 'vitest'
import * as fx from '../fixtures'
import { planChart } from '../lib/chart'
import { fmtLift, fmtPct, fmtPerDay, fmtPoints, plural, windowLabel, windowLabelYear } from '../lib/format'
import { deriveChoices, keyPhrase, splitFinding, suggestRephrase } from '../lib/text'
import { originalQuestion, questionTitle, reaskQuestion } from '../components/Assumptions'
import { judge } from '../lib/verdict'

describe('planChart', () => {
  it('ranks a rate result as bars', () => {
    const p = planChart(fx.askRate)
    expect(p).toMatchObject({ kind: 'bars', isRate: true, percent: true })
  })
  it('plots a time column as a line', () => {
    const p = planChart({ columns: ['month', 'fraud_txns'], rows: [['2019-01', 90], ['2019-02', 120], ['2019-03', 100]] })
    expect(p.kind).toBe('line')
  })
  it('shows one row as figures and an empty result as a table', () => {
    expect(planChart({ columns: ['n'], rows: [[5]] }).kind).toBe('figures')
    expect(planChart({ columns: ['n'], rows: [] }).kind).toBe('table')
  })
  it('falls back to bars on a count for a plain breakdown', () => {
    expect(planChart(fx.askReplayedTypes)).toMatchObject({ kind: 'bars', isRate: false })
  })
})

describe('text helpers', () => {
  it('splits a finding and finds a percent clause', () => {
    const [lead, rest] = splitFinding(fx.askRate.summary!)
    expect(lead).toMatch(/^Three categories/)
    expect(rest).toMatch(/^Together/)
    expect(keyPhrase(lead)).toMatch(/12–20% fraud against a base rate of 0\.17%/)
    expect(keyPhrase('Chip is the most common.')).toBeNull()
  })
  it('derives choices only from enumerated options', () => {
    expect(deriveChoices(fx.askClarification.clarifying_question!)).toEqual([
      'Labelled as fraud',
      'High value',
      'Failed with errors such as Bad CVV',
    ])
    expect(deriveChoices('Which months?')).toEqual([])
  })
  it('rephrases a write request as a read', () => {
    expect(suggestRephrase('Delete all the refunds', 'Only SELECT')).toBe('Show all the refunds')
    expect(suggestRephrase('Which countries?', 'Unknown column country')).toMatch(/columns/)
    expect(suggestRephrase('Which countries?', null)).toBeNull()
  })
  it('labels windows', () => {
    expect(windowLabel({ start: '2019-08-01', end_exclusive: '2019-11-01' })).toBe('Aug–Oct')
    expect(windowLabel({ start: '2019-01-01', end_exclusive: '2019-08-01' })).toBe('Jan–Jul')
    expect(windowLabelYear({ start: '2019-01-01', end_exclusive: '2019-08-01' })).toBe('Jan–Jul 2019')
    expect(windowLabelYear({ start: '2019-11-01', end_exclusive: '2020-03-01' })).toBe('Nov 2019–Feb 2020')
  })
})

describe('judge', () => {
  it('takes the stamp from the API verdict and writes the headline', () => {
    expect(judge(fx.ruleEvaluation)).toMatchObject({ holds: true, label: 'Holds up' })
    const v = judge(fx.proposalRepaired.evaluation!)
    expect(v?.headline).toMatch(/precision/)
    // The page never re-judges: a verdict that says no is shown as no.
    const no = { holds: false, label: 'Does not hold up' as const, reasons: ['x'] }
    expect(judge({ ...fx.ruleEvaluation, verdict: no })).toMatchObject({ holds: false, reasons: ['x'] })
    expect(judge({ ...fx.ruleEvaluation, verdict: null })).toBeNull()
  })
  it('says "no alerts raised" for a rule that flags nothing in the holdout', () => {
    const v = judge(fx.ruleFlagsNothing)
    expect(v).toMatchObject({ holds: false, key: 'no alerts raised' })
  })
})

describe('percent formatting', () => {
  it('keeps two decimals below 1% so small fraud rates stay distinguishable', () => {
    expect(fmtPct(0.0033)).toBe('0.33%')
    expect(fmtPct(0.0019)).toBe('0.19%')
    expect(fmtPoints(0.171)).toBe('0.17%')
  })
  it('uses one decimal at 1% and above, and honours explicit digits', () => {
    expect(fmtPct(0.1869)).toBe('18.7%')
    expect(fmtPct(0)).toBe('0.0%')
    expect(fmtPct(0.0033, 1)).toBe('0.3%')
  })
})

describe('small formatters', () => {
  it('pluralises, and formats lift and alerts per day', () => {
    expect([plural(1, 'row'), plural(0, 'row'), plural(3, 'model call')]).toEqual(['1 row', '0 rows', '3 model calls'])
    expect([fmtLift(4.21), fmtLift(4.21, 1), fmtLift(null)]).toEqual(['4×', '4.2×', 'n/a'])
    expect([fmtPerDay(12.6), fmtPerDay(3.04), fmtPerDay(2.46)]).toEqual(['13', '3', '2.5'])
  })
})

describe('re-asked questions', () => {
  it('keeps a multi-paragraph question whole when an assumption changes', () => {
    const q = 'Fraud by brand\n\nOnly online, 2019'
    const re = reaskQuestion(q, 'All years.', 'Only 2019')
    expect(originalQuestion(re)).toBe(q)
    expect(questionTitle(re)).toBe('Fraud by brand Only online, 2019')
    expect(questionTitle('Compare fraud rate\nby merchant category')).toBe('Compare fraud rate by merchant category')
  })

  it('round-trips through reaskQuestion, and a second change replaces the first', () => {
    const once = reaskQuestion('Fraud rate by brand?', 'All years.', 'Only 2019')
    expect(once).toBe('Fraud rate by brand?\n\nAssumption change: instead of "All years", use "Only 2019".')
    expect(questionTitle(once)).toBe('Fraud rate by brand?')
    expect(originalQuestion(reaskQuestion(once, 'a', 'b'))).toBe('Fraud rate by brand?')
  })
})
