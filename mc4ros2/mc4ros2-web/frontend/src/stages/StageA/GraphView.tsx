import { useEffect, useRef } from 'react'
import type { GraphJson } from '../../types'

// Dynamic import to avoid SSR issues
let cytoscapeLoaded = false

interface GraphViewProps {
  graph: GraphJson
}

export function GraphView({ graph }: GraphViewProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const cyRef = useRef<unknown>(null)

  useEffect(() => {
    if (!containerRef.current) return

    async function initCy() {
      const cytoscape = (await import('cytoscape')).default
      const dagre = (await import('cytoscape-dagre')).default

      if (!cytoscapeLoaded) {
        cytoscape.use(dagre)
        cytoscapeLoaded = true
      }

      // Build elements from graph
      const elements: { data: Record<string, unknown> }[] = []

      // Nodes
      for (const node of graph.nodes) {
        // Prefer executable → last segment of id → full id as label fallback
        const nodeLabel = node.executable || node.id.split('/').filter(Boolean).pop() || node.id
        elements.push({
          data: {
            id: node.id,
            label: nodeLabel,
            package: node.package,
            executor: node.executor,
            type: 'node',
          },
        })
      }

      // Topics as intermediate nodes + edges
      const topicsSeen = new Set<string>()
      for (const topic of graph.topics) {
        if (!topicsSeen.has(topic.name)) {
          topicsSeen.add(topic.name)
          elements.push({
            data: {
              id: `topic:${topic.name}`,
              label: topic.name.split('/').pop() ?? topic.name,
              fullName: topic.name,
              type: 'topic',
            },
          })
        }
        for (const pub of topic.publishers) {
          elements.push({
            data: {
              id: `e:${pub}->${topic.name}`,
              source: pub,
              target: `topic:${topic.name}`,
            },
          })
        }
        for (const sub of topic.subscribers) {
          elements.push({
            data: {
              id: `e:${topic.name}->${sub}`,
              source: `topic:${topic.name}`,
              target: sub,
            },
          })
        }
      }

      if (cyRef.current) {
        (cyRef.current as { destroy(): void }).destroy()
      }

      const cy = cytoscape({
        container: containerRef.current!,
        elements,
        style: [
          {
            selector: 'node[type="node"]',
            style: {
              'background-color': '#3b82f6',
              'label': 'data(label)',
              'color': '#fff',
              'font-size': 10,
              'text-valign': 'center',
              'text-halign': 'center',
              'width': 100,
              'height': 40,
              'shape': 'roundrectangle',
              'text-wrap': 'wrap',
              'text-max-width': '90',
            },
          },
          {
            selector: 'node[type="topic"]',
            style: {
              'background-color': '#10b981',
              'label': 'data(label)',
              'color': '#fff',
              'font-size': 9,
              'text-valign': 'center',
              'text-halign': 'center',
              'width': 80,
              'height': 28,
              'shape': 'ellipse',
            },
          },
          {
            selector: 'edge',
            style: {
              'width': 2,
              'line-color': '#94a3b8',
              'target-arrow-color': '#94a3b8',
              'target-arrow-shape': 'triangle',
              'curve-style': 'bezier',
            },
          },
          {
            selector: ':selected',
            style: {
              'background-color': '#f59e0b',
              'line-color': '#f59e0b',
              'target-arrow-color': '#f59e0b',
            },
          },
        ],
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        layout: {
          name: 'dagre',
          rankDir: 'LR',
          nodeSep: 50,
          rankSep: 80,
          padding: 20,
        } as any,
      })

      cyRef.current = cy
    }

    initCy().catch(console.error)

    return () => {
      if (cyRef.current) {
        (cyRef.current as { destroy(): void }).destroy()
        cyRef.current = null
      }
    }
  }, [graph])

  if (graph.nodes.length === 0) {
    return (
      <div className="flex items-center justify-center h-full text-gray-400 text-sm">
        그래프 데이터 없음
      </div>
    )
  }

  return (
    <div className="relative h-full">
      <div ref={containerRef} className="w-full h-full" />
      <div className="absolute bottom-2 left-2 text-xs text-gray-500 bg-white/80 px-2 py-1 rounded">
        노드 {graph.nodes.length}개 · 토픽 {graph.topics.length}개
      </div>
    </div>
  )
}
