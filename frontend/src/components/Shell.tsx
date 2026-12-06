import { useQuery } from '@tanstack/react-query'
import { NavLink, Outlet } from 'react-router-dom'
import { api } from '../api/client'
import { fmtCost, plural } from '../lib/format'
import { useRuleBook } from '../lib/rulebook'
import { useSession } from '../lib/session'
import { ReplayQuestions } from './ReplayQuestions'
import { Dot } from './ui'

const navClass = ({ isActive }: { isActive: boolean }) =>
  `flex min-h-[44px] items-center border-b-2 px-3 no-underline hover:text-ink ${
    isActive ? 'border-accent font-semibold text-ink' : 'border-transparent font-medium text-ink2'
  }`

export function Shell() {
  const health = useQuery({ queryKey: ['health'], queryFn: api.health, retry: false })
  const { costUsd, questions } = useSession()
  // Invalidated after each answer (lib/session) and rule proposal (pages/Rules), not on a timer.
  const spend = useQuery({ queryKey: ['spend'], queryFn: api.spend, retry: false })
  const { rules } = useRuleBook()
  const mode = health.data?.llm_mode
  const replay = mode === 'replay'

  return (
    <div className="flex min-h-screen flex-col bg-paper text-ink">
      <header className="flex flex-wrap items-center gap-x-8 gap-y-2 border-b border-rule px-8 min-h-16">
        <div className="flex items-center gap-2.5">
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#0A6652" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M4 4h11a3 3 0 0 1 3 3v13H7a3 3 0 0 1-3-3z" />
            <path d="M4 17a3 3 0 0 1 3-3h11" />
            <path d="M8 8h6" />
          </svg>
          <span className="font-serif text-[21px] font-semibold tracking-[-0.01em]">FSM Assistant</span>
        </div>
        <nav aria-label="Main" className="flex gap-1 self-stretch">
          <NavLink to="/" end className={navClass}>Explore</NavLink>
          <NavLink to="/rules" className={navClass}>Rules</NavLink>
          <NavLink to="/evals" className={navClass}>Evals</NavLink>
        </nav>
        <div className="ml-auto flex flex-wrap items-center gap-5 text-[13px] text-ink2">
          {health.isError ? (
            <span className="inline-flex items-center gap-1.5 text-plum">
              <Dot ring="#8C2B4A" />
              API offline
            </span>
          ) : mode ? (
            <span className="inline-flex items-center gap-1.5">
              {replay ? <Dot ring="#8C2B4A" /> : <Dot fill="#0A6652" />}
              {replay ? 'Replay' : mode === 'record' ? 'Recording' : 'Live'}
            </span>
          ) : null}
          <span>
            This investigation {fmtCost(costUsd)} · {plural(questions, 'question')}
            {rules.length > 0 && `, ${plural(rules.length, 'rule')}`}
          </span>
          {spend.data && (
            <span
              title={`Live answers and rules (${spend.data.app_calls}) ${fmtCost(spend.data.app_usd)} + live eval runs (${spend.data.eval_runs}) ${fmtCost(spend.data.evals_usd)}, on this machine. Not counted: demo recordings and scripts. The API does not report the account balance.`}
            >
              All time {fmtCost(spend.data.total_usd)}
            </span>
          )}
        </div>
      </header>

      {replay && (
        <div role="status" className="bg-ink text-paper">
          <p className="m-0 mx-auto flex max-w-col flex-wrap items-baseline gap-x-4 gap-y-1 px-6 py-3 text-sm">
            <span>
              <strong className="font-semibold">Replay mode.</strong> No API key set: answers are
              saved responses replayed, not a live model. SQL runs live against the database.
            </span>
            <a href="#key" className="font-semibold !text-hl">Add an API key</a>
          </p>
          <ReplayQuestions limit={4} className="mx-auto max-w-col px-6 pb-3 text-[13px] [&_button]:!text-hl" />
        </div>
      )}
      {health.data && !health.data.db_ok && (
        <div role="alert" className="bg-plum text-white">
          <p className="m-0 mx-auto max-w-col px-6 py-3 text-sm">
            Database unavailable: {health.data.db_error ?? 'unknown error'}. Run{' '}
            <code className="font-mono">make setup</code> and restart the API.
          </p>
        </div>
      )}

      <Outlet />
    </div>
  )
}
