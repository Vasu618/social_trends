import React, { useEffect, useRef, useState } from 'react'
import * as d3 from 'd3'
import { Maximize, Minus, Plus } from 'lucide-react'

export const number = (n) => (n == null ? '—' : n.toLocaleString('en-US'))
export const time = (t) => new Date(t).toISOString().slice(11, 19)
const palette = [
  '#3767ef',
  '#0aa990',
  '#9261ed',
  '#ee9956',
  '#e25d92',
  '#159ccc',
  '#7667c7',
]
export const color = (group) => palette[group % palette.length]

export function ActivityPlot({ data }) {
  const ref = useRef(null)
  const [width, setWidth] = useState(640)
  const [focus, setFocus] = useState(null)
  useEffect(() => {
    const observer = new ResizeObserver(([e]) => setWidth(e.contentRect.width))
    observer.observe(ref.current)
    return () => observer.disconnect()
  }, [])
  const values = data.history
  const height = 206,
    bottom = 178,
    right = width - 12
  const x = d3.scaleLinear().domain([0, 59]).range([39, right])
  const high = d3.max(values, (v) => v.count) || 1
  const y = d3
    .scaleLinear()
    .domain([0, high * 1.08])
    .nice(4)
    .range([bottom, 10])
  const curve = (gen) =>
    gen
      .defined((v) => v.count != null)
      .curve(d3.curveMonotoneX)
      .x((v, i) => x(i))
  const line = curve(d3.line()).y((v) => y(v.count))(values)
  const area = curve(d3.area())
    .y0(bottom)
    .y1((v) => y(v.count))(values)
  const point = focus == null ? null : values[focus]
  const ticks = width < 490 ? [0, 20, 40, 59] : [0, 10, 20, 30, 40, 50, 59]
  const end = values.at(-1)
  return (
    <div className="plot" ref={ref}>
      <svg
        width="100%"
        height={height}
        role="img"
        aria-label="Event volumes by interval"
        onPointerMove={(e) =>
          setFocus(
            Math.min(
              59,
              Math.max(
                0,
                Math.round(
                  x.invert(
                    e.clientX - ref.current.getBoundingClientRect().left,
                  ),
                ),
              ),
            ),
          )
        }
        onPointerLeave={() => setFocus(null)}
      >
        <defs>
          <linearGradient id="blue" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor="#4776ff" stopOpacity=".26" />
            <stop offset="100%" stopColor="#4776ff" stopOpacity=".025" />
          </linearGradient>
        </defs>
        {y.ticks(4).map((n) => (
          <g key={n}>
            <line
              x1={39}
              x2={right}
              y1={y(n)}
              y2={y(n)}
              stroke="#e6eaf1"
              strokeDasharray="4 4"
            />
            <text x={31} textAnchor="end" y={y(n) + 4}>
              {d3.format('~s')(n)}
            </text>
          </g>
        ))}
        <path d={area || ''} fill="url(#blue)" />
        <path
          d={line || ''}
          fill="none"
          stroke="#3365f6"
          strokeWidth="2.4"
          strokeLinejoin="round"
        />
        {values.map((v, i) =>
          v.count != null &&
          values[i - 1]?.count == null &&
          values[i + 1]?.count == null ? (
            <circle key={i} cx={x(i)} cy={y(v.count)} r={3} fill="#3365f6" />
          ) : null,
        )}
        {end.count != null && (
          <g>
            <circle
              cx={right}
              cy={y(end.count)}
              r={8}
              fill="#3464f6"
              opacity=".14"
            />
            <circle cx={right} cy={y(end.count)} r={4} fill="#3464f6" />
          </g>
        )}
        {ticks.map((i) => (
          <text
            key={i}
            x={x(i)}
            y="201"
            textAnchor={i === 59 ? 'end' : i === 0 ? 'start' : 'middle'}
          >
            {time(values[i].at).slice(0, data.seconds_per_point === 1 ? 8 : 5)}
          </text>
        ))}
        {point && (
          <g>
            <line
              x1={x(focus)}
              x2={x(focus)}
              y1="6"
              y2={bottom}
              stroke="#93abd9"
            />
            {point.count != null && (
              <circle
                cx={x(focus)}
                cy={y(point.count)}
                r="5"
                fill="#3264f6"
                stroke="white"
                strokeWidth="2"
              />
            )}
          </g>
        )}
      </svg>
      {point && (
        <div
          className="tip"
          style={{ left: Math.min(width - 150, Math.max(0, x(focus) - 65)) }}
        >
          {time(point.at)} UTC
          <br />
          {point.count == null
            ? 'No observations'
            : number(point.count) + ' events'}
        </div>
      )}
    </div>
  )
}

export function Network({ graph, select, active }) {
  const ref = useRef(null),
    controls = useRef(null)
  useEffect(() => {
    const svg = d3.select(ref.current)
    svg.selectAll('*').remove()
    if (!graph?.vertices.length) return
    const nodes = graph.vertices.map((n) => ({ ...n })),
      links = graph.links.map((l) => ({ ...l }))
    const r = d3
      .scaleSqrt()
      .domain([0, d3.max(nodes, (n) => n.score)])
      .range([3, 17])
    const group = svg.append('g')
    const zoom = d3
      .zoom()
      .scaleExtent([0.35, 6])
      .on('zoom', (e) => group.attr('transform', e.transform))
    svg.call(zoom).call(zoom.transform, d3.zoomIdentity)
    const simulation = d3
      .forceSimulation(nodes)
      .force(
        'edges',
        d3
          .forceLink(links)
          .id((n) => n.id)
          .distance(37)
          .strength(0.87),
      )
      .force('charge', d3.forceManyBody().strength(-37))
      .force('x', d3.forceX(320).strength(0.055))
      .force('y', d3.forceY(145).strength(0.21))
      .force(
        'avoid',
        d3.forceCollide((n) => r(n.score) + 3),
      )
      .stop()
    simulation.tick(220)
    const edges = group
      .selectAll('line')
      .data(links)
      .join('line')
      .attr('stroke', '#acbedc')
      .attr('stroke-width', (l) => Math.min(3, 0.9 + Math.log(l.weight)))
      .attr('opacity', 0.8)
    const points = group
      .selectAll('circle')
      .data(nodes)
      .join('circle')
      .attr('r', (n) => r(n.score))
      .attr('fill', (n) => color(n.group))
      .attr('stroke', '#fff')
      .attr('stroke-width', 1.5)
      .attr('tabindex', 0)
      .attr('aria-label', (n) => 'Account ' + n.id)
      .on('click', (e, n) => select(n.id))
      .on('keydown', (e, n) => {
        if (e.key === 'Enter') select(n.id)
      })
    points
      .append('title')
      .text((n) => n.id + ' · PageRank ' + n.score.toFixed(5))
    function draw() {
      edges
        .attr('x1', (d) => d.source.x)
        .attr('y1', (d) => d.source.y)
        .attr('x2', (d) => d.target.x)
        .attr('y2', (d) => d.target.y)
      points.attr('cx', (n) => n.x).attr('cy', (n) => n.y)
    }
    draw()
    points.call(
      d3.drag().on('drag', (event, n) => {
        n.x = event.x
        n.y = event.y
        draw()
      }),
    )
    function fit() {
      const box = group.node().getBBox()
      const k = Math.min(588 / (box.width || 1), 254 / (box.height || 1), 1.7)
      svg.call(
        zoom.transform,
        d3.zoomIdentity
          .translate(320, 145)
          .scale(k)
          .translate(-box.x - box.width / 2, -box.y - box.height / 2),
      )
    }
    fit()
    controls.current = (factor) =>
      factor ? svg.transition().duration(180).call(zoom.scaleBy, factor) : fit()
    return () => {
      svg.on('.zoom', null)
      simulation.stop()
    }
  }, [graph])
  useEffect(() => {
    d3.select(ref.current)
      .selectAll('circle')
      .attr('stroke', (n) => (active === n.id ? '#172344' : 'white'))
      .attr('stroke-width', (n) => (active === n.id ? 4 : 1.5))
  }, [active, graph])
  return (
    <div className="network">
      <svg
        ref={ref}
        viewBox="0 0 640 290"
        aria-label="Observed interaction network"
      />
      {graph && !graph.vertices.length && (
        <div className="empty">No connected accounts in this selection</div>
      )}
      <div className="zoom">
        {[
          [Plus, 1.4, 'Zoom in'],
          [Minus, 0.72, 'Zoom out'],
          [Maximize, 0, 'Fit graph'],
        ].map(([Icon, f, label]) => (
          <button
            aria-label={label}
            title={label}
            key={label}
            onClick={() => controls.current?.(f)}
          >
            <Icon size={15} />
          </button>
        ))}
      </div>
    </div>
  )
}
