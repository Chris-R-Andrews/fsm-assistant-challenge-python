import { useState, type ButtonHTMLAttributes, type ReactNode } from 'react'

type IconProps = { size?: number; className?: string; style?: React.CSSProperties }
const svg = (size: number, sw: number, className?: string, style?: React.CSSProperties) => ({
  width: size,
  height: size,
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: sw,
  strokeLinecap: 'round' as const,
  strokeLinejoin: 'round' as const,
  'aria-hidden': true,
  className,
  style,
})

export const CheckIcon = ({ size = 16, className }: IconProps) => (
  <svg {...svg(size, 2, className)}><path d="M5 12l5 5L20 7" /></svg>
)
export const CrossIcon = ({ size = 16, className }: IconProps) => (
  <svg {...svg(size, 2.25, className)}><path d="M6 6l12 12M18 6L6 18" /></svg>
)
export const ArrowRight = ({ size = 16, className }: IconProps) => (
  <svg {...svg(size, 2, className)}><path d="M5 12h14M13 6l6 6-6 6" /></svg>
)
export const ArrowLeft = ({ size = 16, className }: IconProps) => (
  <svg {...svg(size, 2, className)}><path d="M19 12H5M11 6l-6 6 6 6" /></svg>
)
export const ArrowUp = ({ size = 16, className }: IconProps) => (
  <svg {...svg(size, 2, className)}><path d="M12 19V5M6 11l6-6 6 6" /></svg>
)
export const Chevron = ({ size = 16, className, style }: IconProps) => (
  <svg {...svg(size, 2, className, style)}><path d="M9 6l6 6-6 6" /></svg>
)
export const CopyIcon = ({ size = 14 }: IconProps) => (
  <svg {...svg(size, 1.75)}>
    <rect x="8" y="8" width="12" height="12" rx="1" />
    <path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3" />
  </svg>
)
export const EditIcon = ({ size = 14 }: IconProps) => (
  <svg {...svg(size, 1.75)}><path d="M4 20h4L19 9l-4-4L4 16z" /></svg>
)
export const LockIcon = ({ size = 16 }: IconProps) => (
  <svg {...svg(size, 2)}>
    <rect x="5" y="11" width="14" height="9" rx="1" />
    <path d="M8 11V8a4 4 0 0 1 8 0v3" />
  </svg>
)
export const StopIcon = ({ size = 16 }: IconProps) => (
  <svg {...svg(size, 2)}>
    <circle cx="12" cy="12" r="9" />
    <path d="M6 6l12 12" />
  </svg>
)
export const SpinIcon = ({ size = 16 }: IconProps) => (
  <svg {...svg(size, 2.25)} style={{ animation: 'spin 1s linear infinite' }}>
    <path d="M12 3a9 9 0 1 1-9 9" />
  </svg>
)
export const Dot = ({ size = 10, fill, ring }: { size?: number; fill?: string; ring?: string }) => (
  <svg width={size} height={size} viewBox="0 0 10 10" aria-hidden="true">
    <circle cx="5" cy="5" r="4" fill={fill ?? 'none'} stroke={ring ?? 'none'} strokeWidth="1.5" />
  </svg>
)

export const btnPrimary =
  'inline-flex min-h-[48px] items-center gap-2 rounded bg-accent px-[18px] font-semibold text-white hover:bg-accentDeep disabled:opacity-50 disabled:cursor-not-allowed'
export const btnGhost =
  'inline-flex min-h-[48px] items-center gap-2 rounded border border-rule3 bg-transparent px-4 font-medium disabled:opacity-50 disabled:cursor-not-allowed'
export const btnSmall =
  'inline-flex min-h-[36px] items-center gap-1.5 rounded border border-rule2 bg-transparent px-3 text-[13px] font-medium'
export const linkBtn =
  'min-h-[32px] border-0 bg-transparent p-0 text-left font-medium text-accent underline underline-offset-[3px]'

export function Button({
  variant = 'primary',
  className = '',
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'ghost' | 'small' }) {
  const base = variant === 'primary' ? btnPrimary : variant === 'ghost' ? btnGhost : btnSmall
  return <button type="button" className={`${base} ${className}`} {...rest} />
}

export const Eyebrow = ({ children }: { children: ReactNode }) => (
  <span className="font-mono text-[12px] uppercase tracking-[0.04em] text-ink3">{children}</span>
)

/** Serif italic question heading, as on the boards. */
export const QuestionHeading = ({ id, children }: { id?: string; children: ReactNode }) => (
  <h2 id={id} className="m-0 font-serif text-[26px] font-normal italic leading-[1.3]">
    {children}
  </h2>
)

export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
  label,
}: {
  tabs: [T, string][]
  value: T
  onChange: (v: T) => void
  label: string
}) {
  return (
    <div role="tablist" aria-label={label} className="flex gap-1 border-b border-rule">
      {tabs.map(([id, text]) => {
        const on = id === value
        return (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={on}
            onClick={() => onChange(id)}
            className={`-mb-px min-h-[44px] border-0 border-b-2 bg-transparent px-3.5 text-sm ${
              on ? 'border-accent font-semibold text-ink' : 'border-transparent font-medium text-ink2'
            }`}
          >
            {text}
          </button>
        )
      })}
    </div>
  )
}

export function CopyButton({ text, label = 'Copy' }: { text: string; label?: string }) {
  const [done, setDone] = useState(false)
  return (
    <button
      type="button"
      className={btnSmall}
      onClick={() => {
        void navigator.clipboard?.writeText(text)
        setDone(true)
        setTimeout(() => setDone(false), 1500)
      }}
    >
      <CopyIcon />
      {done ? 'Copied' : label}
    </button>
  )
}

export const Code = ({ children }: { children: ReactNode }) => (
  <code className="rounded-[3px] bg-well px-1.5 py-px font-mono text-[0.85em]">{children}</code>
)
