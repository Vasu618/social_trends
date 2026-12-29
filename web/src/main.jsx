import React, { useState, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity,
  ArrowUpRight,
  ChevronDown,
  Database,
  Gauge,
  Globe2,
  Hash,
  Pause,
  Play,
  UsersRound,
  X,
  Check,
  AlertTriangle,
  Radio,
  AudioWaveform,
  Clock3,
} from 'lucide-react'
import { ActivityPlot, Network, color, time, number } from './Charts'
import '@fontsource-variable/inter'
import './style.css'

const api = import.meta.env.VITE_API_URL || ''
const windows = { '1m': '1 min', '5m': '5 min', '1h': '1 hour' }
const langNames = new Intl.DisplayNames(['en'], { type: 'language' })
const eventKinds = {
  like: 'Likes',
  repost: 'Reposts',
  follow: 'Follows',
  post: 'Posts',
  reply: 'Replies',
}
function useData(path, delay, paused) {
  const [state, set] = useState({ path })
  useEffect(() => {
    if (paused) return
    let cancelled = false,
      timer
    const abort = new AbortController()
    async function poll() {
      try {
        const result = await fetch(api + '/api/' + path, {
          signal: AbortSignal.any([abort.signal, AbortSignal.timeout(35000)]),
        })
        if (!result.ok) throw Error('Service unavailable')
        const data = await result.json()
        if (!cancelled) set({ path, data, at: Date.now() })
      } catch {
        if (!cancelled) set((old) => ({ ...old, error: true }))
      } finally {
        if (!cancelled) timer = setTimeout(poll, delay)
      }
    }
    poll()
    return () => {
      cancelled = true
      abort.abort()
      clearTimeout(timer)
    }
  }, [path, paused, delay])
  return state.path === path ? state : { error: state.error }
}

function Header({ health, paused, toggle, failed }) {
  const [open, setOpen] = useState(false)
  const [tab, setTab] = useState(location.hash || '#overview')
  useEffect(() => {
    const nav = () => setTab(location.hash || '#overview')
    window.addEventListener('hashchange', nav)
    return () => window.removeEventListener('hashchange', nav)
  }, [])
  const status =
    failed || health.error
      ? 'disconnected'
      : health.data?.status || 'connecting'
  return (
    <>
      <header>
        <div className="wrap top">
          <a className="brand" href="#overview" aria-label="Current home">
            <svg viewBox="0 0 40 40" width="35" height="35" fill="none">
              <rect width="40" height="40" rx="12" fill="#305ff3" />
              {[0, 6, 12].map((y) => (
                <path
                  key={y}
                  d="M8 15 C14 15 14 9 20 12 S27 15 32 10"
                  transform={'translate(0,' + y + ')'}
                  stroke="white"
                  strokeWidth="3.1"
                  strokeLinecap="round"
                />
              ))}
            </svg>
            Current
          </a>
          <nav>
            {['Overview', 'Network', 'Signals'].map((name) => {
              const href = '#' + name.toLowerCase()
              return (
                <a
                  key={name}
                  className={tab === href ? 'selected' : ''}
                  href={href}
                >
                  {name}
                </a>
              )
            })}
          </nav>
          <div className="pipeline">
            <button
              className={'status ' + status}
              onClick={() => setOpen(!open)}
              aria-expanded={open}
            >
              <i />
              {status === 'live'
                ? 'Pipeline live'
                : status === 'warming'
                  ? 'Collecting history'
                  : status}
              <ChevronDown size={14} />
            </button>
            {open && (
              <div className="popover">
                <strong>Pipeline health</strong>
                {health.data &&
                  Object.entries(health.data.stages).map(([k, v]) => (
                    <div className="stage" key={k}>
                      {k}
                      {v ? (
                        <Check color="#009973" size={16} />
                      ) : (
                        <AlertTriangle size={16} color="#df7417" />
                      )}
                    </div>
                  ))}
                <small>
                  {health.error
                    ? 'Health check unavailable'
                    : 'Stream lag · ' + number(health.data?.lag_seconds) + ' s'}
                </small>
              </div>
            )}
          </div>
          <button
            aria-label={paused ? 'Resume updates' : 'Pause updates'}
            title={paused ? 'Resume updates' : 'Pause updates'}
            className="pause"
            onClick={toggle}
          >
            {paused ? <Play size={16} /> : <Pause size={16} />}
          </button>
        </div>
      </header>
      {status !== 'live' && status !== 'connecting' && (
        <div role="alert">
          {status === 'warming'
            ? 'Live collection · Anomaly model needs ' +
              health.data.training.need +
              ' complete intervals. ' +
              health.data.training.have +
              ' collected.'
            : status === 'stale'
              ? 'Stale data · Jetstream is catching up'
              : status === 'degraded'
                ? 'Pipeline degraded · Some analytics may be delayed'
                : 'Disconnected · Displayed data may be stale'}
        </div>
      )}
      {paused && (
        <div role="alert">
          Dashboard paused · Resume to see new observations
        </div>
      )}
    </>
  )
}

function Stat({ title, value, Icon, tone, hint }) {
  return (
    <article className="stat">
      <div className="statline">
        {title}
        <span className={'icon ' + tone}>
          <Icon size={18} />
        </span>
      </div>
      <div className="value">{number(value)}</div>
      <small>{hint}</small>
    </article>
  )
}

function Topics({ data, choose }) {
  const ready = data.topics.comparison === 'ready'
  return (
    <article className="topics">
      <div className="cardtitle">
        <h2>Trending topics</h2>
        <span className="label">
          {ready ? 'vs. prior window' : 'By mentions'}
        </span>
      </div>
      <div className="topic columns">
        <span>Keyword</span>
        <span>Mentions</span>
        <span>Change</span>
      </div>
      {data.topics.items.slice(0, 6).map((t, i) => {
        const delta = ready ? t.count - t.previous : null
        return (
          <button
            key={t.term}
            className="topic"
            onClick={() => choose(t.term)}
            data-term={t.term}
          >
            <span>
              <b>{String(i + 1).padStart(2, '0')}</b>
              <strong>{t.term}</strong>
            </span>
            <span>{number(t.count)}</span>
            <span className={delta > 0 ? 'gain' : delta < 0 ? 'loss' : ''}>
              {delta > 0 && <ArrowUpRight size={14} />}
              {ready ? number(delta) : '—'}
            </span>
          </button>
        )
      })}
      {!data.topics.items.length && (
        <p>No terms from three distinct authors yet.</p>
      )}
      {!ready && <small>Insufficient history to compare intervals</small>}
    </article>
  )
}

function GraphSection({ network }) {
  const [id, setId] = useState(null)
  const g = network.data
  const active = g?.vertices.find((n) => n.id === id)
  return (
    <section id="network">
      <article>
        <div className="cardtitle">
          <h2>Community network</h2>
          {g && (
            <span className="label">{number(g.communities)} communities</span>
          )}
        </div>
        {g ? (
          <>
            <Network graph={g} select={setId} active={id} />
            {active ? (
              <button className="selection" onClick={() => setId(null)}>
                {active.id} · Community {active.group + 1} · PageRank{' '}
                {active.score.toFixed(5)} <X size={13} />
              </button>
            ) : (
              <small>
                Top accounts and neighbors · {g.capped ? 'Latest ' : ''}
                {number(g.observations)} interactions · Color by community
              </small>
            )}
          </>
        ) : (
          <p>
            {network.error ? 'Graph unavailable' : 'Computing communities…'}
          </p>
        )}
      </article>
      <article>
        <div className="cardtitle">
          <h2>Influence ranking</h2>
          <span className="label">PageRank</span>
        </div>
        <div className="rank columns">
          <span>Account ID</span>
          <span>Inbound</span>
          <span>Score</span>
        </div>
        {g?.ranking.slice(0, 7).map((r, i) => (
          <button
            key={r.account}
            onClick={() => setId(r.account)}
            className={'rank ' + (id === r.account ? 'chosen' : '')}
          >
            <span>
              <i style={{ background: color(r.group) }} />
              {r.account}
            </span>
            <span>{number(r.inbound)}</span>
            <span>{r.score.toFixed(5)}</span>
          </button>
        ))}
        {g && !g.ranking.length && (
          <p>No influence scores in this selection.</p>
        )}
        <small>Account IDs are pseudonymous.</small>
      </article>
    </section>
  )
}

function Signals({ data: d }) {
  const pos = d.sentiment.positive || 0,
    neg = d.sentiment.negative || 0,
    total = pos + neg
  return (
    <section id="signals">
      <article>
        <div className="cardtitle">
          <h2>Sentiment</h2>
          <span className="label">{number(total)} scored</span>
        </div>
        {total ? (
          <>
            <div className="split">
              <strong>{((100 * pos) / total).toFixed(1)}% positive</strong>
              <strong>{((100 * neg) / total).toFixed(1)}% negative</strong>
            </div>
            <div className="bar">
              <span style={{ width: (pos / total) * 100 + '%' }} />
            </div>
            <div className="split">
              <small>{number(pos)} posts</small>
              <small>{number(neg)} posts</small>
            </div>
          </>
        ) : (
          <p>No English samples scored for this selection.</p>
        )}
        <small>DistilBERT · Sample of English posts and replies</small>
      </article>
      <article>
        <div className="cardtitle">
          <h2>Activity alerts</h2>
          <span className="label">All events</span>
        </div>
        {d.model ? (
          <>
            <div className="signal">
              <AudioWaveform size={22} />
              {d.alerts.length
                ? d.alerts.length +
                  (d.alerts.length === 1 ? ' recent alert' : ' recent alerts')
                : 'No alerts in this window'}
            </div>
            {d.alerts.slice(0, 3).map((a) => (
              <div className="split alertrow" key={a.at}>
                <span>{time(a.at)} UTC</span>
                <span>{number(a.volume)} events / 5s</span>
              </div>
            ))}
            <small>
              Model v{d.model.version} · Latest score {d.model.score.toFixed(3)}{' '}
              · Threshold {d.model.cutoff.toFixed(3)}
            </small>
          </>
        ) : (
          <p>Insufficient history for model scores</p>
        )}
        <small>Rolling activity baseline · {d.baseline.status}</small>
      </article>
    </section>
  )
}

function App() {
  const [windowKey, setWindow] = useState('1m'),
    [language, setLanguage] = useState(''),
    [term, setTerm] = useState('')
  const [paused, setPause] = useState(false)
  const args = new URLSearchParams({
    window: windowKey,
    ...(language && { language }),
    ...(term && { topic: term }),
  }).toString()
  const health = useData('health', 4000, false)
  const overview = useData(
    'overview?' + args,
    windowKey === '1h' ? 18000 : 5500,
    paused,
  )
  const network = useData('graph?' + args, 24000, paused)
  const d = overview.data
  const change = (fn, value) => {
    setPause(false)
    fn(value)
  }
  const covered =
    d?.history.filter((p) => p.count != null).length * d?.seconds_per_point
  const languages = [
    ...new Set([...(health.data?.languages || []), language].filter(Boolean)),
  ]
  const choose = (t) => {
    change(setTerm, t)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }
  return (
    <div id="overview">
      <Header
        health={health}
        paused={paused}
        toggle={() => setPause(!paused)}
        failed={overview.error || network.error}
      />
      <main className="wrap">
        <div className="title">
          <div>
            <h1>Network overview</h1>
            <div className="caption">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="#1685ff">
                <path d="M5 3C8 5 11 9 12 11C13 9 16 5 19 3Q24 0 23 6L22 12Q21 14 17 14C23 15 20 20 17 21Q14 23 12 16Q10 23 7 21C4 20 1 15 7 14Q3 14 2 12L1 6Q0 0 5 3" />
              </svg>
              Bluesky Jetstream<span>·</span>
              {d ? 'Updated ' + time(overview.at) + ' UTC' : 'Waiting for data'}
            </div>
          </div>
          <div className="filters">
            <div className="window">
              {Object.entries(windows).map(([k, name]) => (
                <button
                  key={k}
                  aria-pressed={k === windowKey}
                  onClick={() => change(setWindow, k)}
                >
                  {name}
                </button>
              ))}
            </div>
            <label>
              <Globe2 size={16} />
              <select
                aria-label="Language"
                value={language}
                onChange={(e) => change(setLanguage, e.target.value)}
              >
                <option value="">All languages</option>
                {languages.map((l) => (
                  <option key={l} value={l}>
                    {langNames.of(l)}
                  </option>
                ))}
              </select>
              <ChevronDown size={15} />
            </label>
          </div>
        </div>
        {(term || language) && (
          <div className="chips">
            {term && (
              <button onClick={() => choose('')}>
                <Hash size={14} />
                {term}
                <X size={14} />
              </button>
            )}
            <small>
              Matching posts and replies · Network includes interactions with
              matching records
            </small>
          </div>
        )}
        {d?.coverage === 'insufficient history' && (
          <div className="notice">
            <Clock3 size={15} />
            Insufficient history for the full window. Only observed intervals
            are shown.
          </div>
        )}
        {d ? (
          <>
            <div className="stats">
              <Stat
                title="Event volume"
                value={d.total}
                Icon={Activity}
                tone="blue"
                hint={'Selected window · ' + windows[windowKey]}
              />
              <Stat
                title="Active accounts"
                value={d.actors}
                Icon={UsersRound}
                tone="violet"
                hint="Distinct observed authors"
              />
              <Stat
                title="Events per second"
                value={
                  covered ? Math.round((d.total / covered) * 10) / 10 : null
                }
                Icon={Gauge}
                tone="mint"
                hint="Average over observed time"
              />
              <Stat
                title="Total processed"
                value={d.retained}
                Icon={Database}
                tone="amber"
                hint="All retained events"
              />
            </div>
            <section>
              <article>
                <div className="cardtitle">
                  <h2>Event activity</h2>
                  <span className="label">
                    <i />
                    Events / {d.seconds_per_point}s
                  </span>
                </div>
                <ActivityPlot data={d} />
                <div className="legend">
                  {Object.entries(eventKinds).map(([k, label], i) => (
                    <div key={k}>
                      <i style={{ background: color(i) }} />
                      {label} <b>{number(d.types[k] || 0)}</b>
                    </div>
                  ))}
                </div>
              </article>
              <Topics data={d} choose={choose} />
            </section>
            <GraphSection network={network} />
            <Signals data={d} />
          </>
        ) : (
          <div className="waiting">
            <Radio size={23} />
            {overview.error
              ? 'Could not load observations. Retrying…'
              : 'Loading observations…'}
          </div>
        )}
        <footer>
          Observed public activity only · Results do not represent the entire
          Bluesky network.
        </footer>
      </main>
    </div>
  )
}
createRoot(document.getElementById('root')).render(<App />)
