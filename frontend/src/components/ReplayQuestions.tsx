import { useNavigate } from 'react-router-dom'
import { useReplayQuestions } from '../lib/replay'
import { isBusyEntry } from '../lib/investigations'
import { useSession } from '../lib/session'
import { linkBtn } from './ui'

/** Questions with a saved replay response, as clickable suggestions (replay mode); renders nothing when there are none. */
export function ReplayQuestions({ limit, className = '' }: { limit?: number; className?: string }) {
  const { ask, entries } = useSession()
  const navigate = useNavigate()
  const questions = useReplayQuestions(true).slice(0, limit)
  const busy = entries.some(isBusyEntry)
  if (questions.length === 0) return null
  return (
    <div role="group" aria-label="Questions available offline" className={`flex flex-wrap gap-x-4 gap-y-1.5 ${className}`}>
      <span>Available offline:</span>
      {questions.map((q) => (
        <button
          key={q}
          type="button"
          disabled={busy}
          className={linkBtn}
          onClick={() => {
            navigate('/')
            void ask(q)
          }}
        >
          {q}
        </button>
      ))}
    </div>
  )
}
